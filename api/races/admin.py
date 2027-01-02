import json
import os
import uuid
from collections.abc import Iterator
from typing import Any, cast

from django.conf import settings
from django.contrib import admin, messages
from django.contrib.admin.views.main import ChangeList
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.core.files.uploadedfile import UploadedFile
from django.core.serializers.json import DjangoJSONEncoder
from django.db import DEFAULT_DB_ALIAS, connections, transaction
from django.forms import BaseForm, Form
from django.db.models import Model, IntegerField, OuterRef, Q, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.utils.html import format_html, format_html_join
from django.utils.safestring import mark_safe
from unfold.admin import ModelAdmin

from accounts.race_changes import reviewed_race_edit, set_reviewed_status

from . import instagram_review_admin  # noqa: F401
from . import timeline_admin  # noqa: F401
from . import verification_admin  # noqa: F401
from .forms import SOURCE_CHOICES, RaceAdminForm
from .listing_cache import batch_listing_changes
from .pending_comparison import comparison_table
from .services.field_sources import remember
from .services.merge_races import RELATION_MODELS, MergeConflict, merge_races
from .models import (
    DeviceToken,
    Race,
    RaceFavorite,
    RaceParticipation,
    RacePendingChange,
    RaceQuerySet,
    Review,
    ReviewLike,
)


def _save_upload(f: UploadedFile, subdir: str = 'races') -> str:
    """Save an uploaded file and return the relative path."""
    ext = os.path.splitext(cast(str, f.name))[1].lower()
    filename = f'{uuid.uuid4().hex}{ext}'
    rel_path = f'{subdir}/{filename}'
    abs_path = os.path.join(settings.MEDIA_ROOT, rel_path)
    os.makedirs(os.path.dirname(abs_path), exist_ok=True)
    with open(abs_path, 'wb+') as dest:
        for chunk in f.chunks():
            dest.write(chunk)
    return rel_path


SORTABLE_SCRIPT = mark_safe('''<script>
(function() {
    function initGalleries() {
        document.querySelectorAll(".sortable-gallery:not([data-init])").forEach(function(el) {
            new Sortable(el, {animation: 150, ghostClass: "sortable-ghost"});
            el.dataset.init = "1";
        });
    }
    if (typeof Sortable !== "undefined") {
        initGalleries();
    } else if (!window._sortableLoading) {
        window._sortableLoading = true;
        var s = document.createElement("script");
        s.src = "https://cdn.jsdelivr.net/npm/sortablejs@1.15.6/Sortable.min.js";
        s.onload = initGalleries;
        document.head.appendChild(s);
    } else {
        var t = setInterval(function() {
            if (typeof Sortable !== "undefined") { clearInterval(t); initGalleries(); }
        }, 50);
    }
})();
</script>
<style>.sortable-ghost { opacity: 0.4; }</style>
''')


FILE_PREVIEW_SCRIPT = mark_safe('''<script>
document.addEventListener("DOMContentLoaded", function() {
    function setupPreview(inputId, galleryId) {
        var input = document.getElementById(inputId);
        if (!input) return;
        input.addEventListener("change", function() {
            // Remove old previews from this input
            var old = document.querySelectorAll(".file-preview-" + inputId);
            old.forEach(function(el) { el.remove(); });
            // Find gallery or create preview container
            var gallery = galleryId ? document.getElementById(galleryId) : null;
            Array.from(this.files).forEach(function(file, idx) {
                if (!file.type.startsWith("image/")) return;
                var reader = new FileReader();
                reader.onload = function(e) {
                    var div = document.createElement("div");
                    div.className = "file-preview-" + inputId;
                    div.dataset.fileIdx = idx;
                    div.style.cssText = "text-align:center; padding:8px; border:2px solid #22c55e; border-radius:8px; background:white; position:relative;";
                    var removeBtn = document.createElement("button");
                    removeBtn.type = "button";
                    removeBtn.textContent = "\\u00d7";
                    removeBtn.style.cssText = "position:absolute; top:2px; right:2px; width:22px; height:22px; border-radius:50%; border:none; background:#ef4444; color:white; font-size:14px; cursor:pointer; line-height:1;";
                    removeBtn.onclick = function() {
                        div.remove();
                        var dt = new DataTransfer();
                        var kept = document.querySelectorAll(".file-preview-" + inputId);
                        var keptIdx = new Set();
                        kept.forEach(function(p) { keptIdx.add(parseInt(p.dataset.fileIdx)); });
                        Array.from(input.files).forEach(function(f, i) {
                            if (keptIdx.has(i)) dt.items.add(f);
                        });
                        input.files = dt.files;
                        document.querySelectorAll(".file-preview-" + inputId).forEach(function(p, ni) { p.dataset.fileIdx = ni; });
                    };
                    var img = document.createElement("img");
                    img.src = e.target.result;
                    img.style.cssText = "max-height:150px; border-radius:4px;";
                    var label = document.createElement("span");
                    label.style.cssText = "display:block; font-size:11px; color:#22c55e; margin-top:4px;";
                    label.textContent = "\\uc0c8 \\ud30c\\uc77c";
                    div.appendChild(removeBtn);
                    div.appendChild(img);
                    div.appendChild(label);
                    if (gallery) {
                        gallery.appendChild(div);
                    } else {
                        var container = document.getElementById("preview-" + inputId);
                        if (!container) {
                            container = document.createElement("div");
                            container.id = "preview-" + inputId;
                            container.style.cssText = "display:flex; flex-wrap:wrap; gap:8px; margin-top:8px;";
                            var parent = input.closest(".flex-col, .form-row, div");
                            if (parent) parent.appendChild(container);
                        }
                        container.appendChild(div);
                    }
                };
                reader.readAsDataURL(file);
            });
        });
    }
    setupPreview("id_image_file", null);
    setupPreview("id_course_image_files", "gallery-course");
    setupPreview("id_giveaway_image_files", "gallery-giveaway");

    // --- Clipboard paste support ---
    var pasteTargets = [
        {inputId: "id_image_file", galleryId: null},
        {inputId: "id_course_image_files", galleryId: "gallery-course"},
        {inputId: "id_giveaway_image_files", galleryId: "gallery-giveaway"},
    ];
    var hoveredFieldset = null;

    // Track which fieldset (image section) the mouse is over
    pasteTargets.forEach(function(t) {
        var input = document.getElementById(t.inputId);
        if (!input) return;
        var fieldset = input.closest("fieldset, .module, div.form-row")?.closest("fieldset") || input.closest("fieldset, .module");
        if (!fieldset) return;
        t.fieldset = fieldset;
        fieldset.addEventListener("mouseenter", function() {
            hoveredFieldset = t;
            fieldset.style.outline = "2px dashed #f59e0b";
            fieldset.style.outlineOffset = "-2px";
        });
        fieldset.addEventListener("mouseleave", function() {
            fieldset.style.outline = "";
            fieldset.style.outlineOffset = "";
            if (hoveredFieldset === t) hoveredFieldset = null;
        });
    });

    document.addEventListener("paste", function(e) {
        var items = e.clipboardData && e.clipboardData.items;
        if (!items) return;

        var imageFile = null;
        for (var i = 0; i < items.length; i++) {
            if (items[i].type.indexOf("image") !== -1) {
                imageFile = items[i].getAsFile();
                break;
            }
        }
        if (!imageFile) return;

        // Determine target: hovered fieldset, or fall back to main image
        var target = hoveredFieldset || pasteTargets[0];
        var input = document.getElementById(target.inputId);
        if (!input) return;

        e.preventDefault();
        e.stopImmediatePropagation();

        // Give pasted file a proper name with timestamp
        var ext = imageFile.type.split("/")[1] || "png";
        var name = "pasted-" + Date.now() + "." + ext;
        var namedFile = new File([imageFile], name, {type: imageFile.type});

        // Merge with existing files
        var dt = new DataTransfer();
        if (input.files) {
            Array.from(input.files).forEach(function(f) { dt.items.add(f); });
        }
        dt.items.add(namedFile);
        input.files = dt.files;

        // Trigger change event to show preview
        input.dispatchEvent(new Event("change", {bubbles: true}));
    }, true);
});
</script>''')


# ---------------------------------------------------------------------------
# Custom list filters
# ---------------------------------------------------------------------------

class StatusFilter(admin.SimpleListFilter):
    """Filter races by computed status (handles both DB status and date-based auto-calculation)."""
    title = '상태'
    parameter_name = 'computed_status'

    def lookups(self, request: HttpRequest, model_admin: admin.ModelAdmin) -> list[tuple[str, str]]:
        return [
            ('upcoming', '예정'),
            ('registration_open', '접수중'),
            ('registration_closed', '접수마감'),
            ('finished', '종료'),
            ('cancelled', '대회 취소'),
        ]

    def queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> QuerySet[Any]:
        value = self.value()
        if value:
            race_qs = cast("RaceQuerySet", queryset)
            result: QuerySet[Any] = race_qs.by_status(value)
            return result
        return queryset


class PendingStatusDefaultFilter(admin.SimpleListFilter):
    """Status filter for RacePendingChange that defaults to 'pending'."""
    title = '상태'
    parameter_name = 'status'

    def lookups(self, request: HttpRequest, model_admin: admin.ModelAdmin) -> list[tuple[str, str]]:
        return [
            ('all', '전체'),
            ('pending', '대기중'),
            ('approved', '승인됨'),
            ('rejected', '거부됨'),
            ('superseded', '자동 종료'),
        ]

    def choices(self, changelist: ChangeList) -> Iterator[Any]:
        """Override to set default selection to 'pending' instead of 'All'."""
        for lookup, title in self.lookup_choices:
            yield {
                'selected': self.value() == str(lookup) or (self.value() is None and str(lookup) == 'pending'),
                'query_string': changelist.get_query_string({self.parameter_name: lookup}),
                'display': title,
            }

    def queryset(self, request: HttpRequest, queryset: QuerySet[Any]) -> QuerySet[Any]:
        value = self.value()
        if value == 'all':
            return queryset
        if value is None:
            # Default to pending
            return queryset.filter(status='pending')
        return queryset.filter(status=value)


# ---------------------------------------------------------------------------
# RaceAdmin
# ---------------------------------------------------------------------------

@admin.register(Race)
class RaceAdmin(ModelAdmin):
    form = RaceAdminForm
    list_display_links = ['race_date', 'title_short']

    list_display = [
        'race_date', 'title_short', 'sport_badge', 'region',
        'status_badge', 'view_count', 'source_badge', 'verified_icon',
        'pending_changes_badge',
    ]
    list_filter = ['sport', 'region', StatusFilter, 'schedule_under_review', 'source']
    search_fields = ['title', 'region']
    ordering = ['-created_at']
    readonly_fields = [
        'view_count', 'verified_at', 'verified_by', 'created_at', 'updated_at',
        'image_preview', 'course_images_preview', 'giveaway_images_preview',
        'pending_changes_link', 'collection_details', 'source_details', 'registration_status_checked_at',
    ]

    fieldsets = (
        ('공식 자료 수집', {'fields': ('collection_details', 'source_details', 'registration_status_checked_at')}),
        ('기본 정보', {
            'fields': ('title', 'edition', 'slug', 'sport', 'description'),
        }),
        ('일정', {
            'fields': (
                'race_date', 'race_end_date', 'gathering_time', 'start_time',
                'registration_start', 'registration_end', 'registration_end_time', 'registration_phases',
            ),
        }),
        ('장소', {
            'fields': ('location', 'region', 'address', 'latitude', 'longitude'),
        }),
        ('종목/거리/참가비', {
            'fields': ('distances',),
        }),
        ('주최 정보', {
            'fields': ('organizer', 'organizer_contact', 'organizer_email'),
        }),
        ('대회 정보 (러닝/트레일 한정)', {
            'fields': ('course_surface', 'course_difficulty', 'aid_stations', 'timing_method', 'parking'),
            'description': '러닝·트레일러닝 대회 상세 페이지의 요약 카드에 표시됩니다.',
        }),
        ('대표 이미지', {
            'fields': ('image_preview', 'image_file', 'image_path', 'image_url'),
        }),
        ('코스 이미지', {
            'fields': ('course_images_preview', 'course_image_files'),
        }),
        ('사은품', {
            'fields': ('giveaways', 'giveaway_images_preview', 'giveaway_image_files'),
        }),
        ('AI 한줄평', {
            'fields': ('ai_summary',),
            'description': '마감된 대회에 대한 AI 한줄 평가 (Perplexity 등으로 작성)',
        }),
        ('상태 관리', {
            'fields': ('status', 'schedule_under_review'),
            'description': '비워두면 날짜 기반으로 자동 계산됩니다.',
        }),
        ('링크', {
            'fields': ('official_url', 'recap_url', 'source', 'source_url', 'external_id'),
        }),
        ('크롤러 보호 설정', {
            'fields': (
                'auto_update_enabled', 'verified_at', 'verified_by', 'locked_fields',
                'pending_changes_link',
            ),
            'description': (
                '검증된 정보가 크롤러에 의해 덮어쓰기 되는 것을 방지합니다. '
                '관리자가 직접 편집한 항목은 자동으로 잠깁니다. 보호를 해제하려면 잠금 필드에서 '
                '해당 항목의 체크를 해제하세요.'
            ),
        }),
        ('메타 정보', {
            'fields': ('view_count', 'created_at', 'updated_at'),
        }),
    )

    def get_queryset(self, request: HttpRequest) -> QuerySet[Race]:
        from django.db.models import Count as DjangoCount
        pending_count = Coalesce(
            Subquery(
                RacePendingChange.objects.filter(
                    race_id=OuterRef('pk'),
                    status='pending',
                )
                .order_by()
                .values('race_id')
                .annotate(c=DjangoCount('id'))
                .values('c'),
                output_field=IntegerField(),
            ),
            Value(0),
        )
        qs: QuerySet[Race] = super().get_queryset(request)
        return qs.annotate(
            _pending_changes_count=pending_count,
        )

    # --- Image previews ---

    @admin.display(description='현재 이미지')
    def image_preview(self, obj: Race) -> str:
        if not obj.pk:
            return format_html('이미지 없음{}', FILE_PREVIEW_SCRIPT)
        src = obj.image_src
        if src:
            return format_html(
                '<div>'
                '<img src="{}" style="max-height:200px; border-radius:8px;" />'
                '<label style="display:block; margin-top:8px; cursor:pointer;">'
                '<input type="checkbox" name="_delete_image" value="1" /> 이미지 삭제'
                '</label>'
                '</div>{}',
                src, FILE_PREVIEW_SCRIPT,
            )
        return format_html('이미지 없음{}', FILE_PREVIEW_SCRIPT)

    @admin.display(description='코스 이미지 미리보기')
    def course_images_preview(self, obj: Race) -> str:
        return self._image_gallery(obj, 'course')

    @admin.display(description='기념품 이미지 미리보기')
    def giveaway_images_preview(self, obj: Race) -> str:
        return self._image_gallery(obj, 'giveaway')

    def _image_gallery(self, obj: Race, kind: str) -> str:
        if not obj.pk:
            return '-'

        if kind == 'course':
            external = list(obj.course_images or [])
            uploads = list(obj.course_image_uploads or [])
        else:
            external = list(obj.giveaway_images or [])
            uploads = list(obj.giveaway_image_uploads or [])

        if not external and not uploads:
            return '이미지 없음'

        gallery_id = f'gallery-{kind}'
        order_name = f'_{kind}_order'
        delete_name = f'_delete_{kind}_image'

        items = []
        # External images (from scraper etc.)
        for path in external:
            src = path if path.startswith(('http://', 'https://')) else f'{settings.STORAGE_URL}{path}'
            items.append(format_html(
                '<div style="cursor:grab; text-align:center; padding:8px; '
                'border:1px solid #e5e7eb; border-radius:8px; background:white;">'
                '<input type="hidden" name="{}" value="ext:{}">'
                '<img src="{}" style="max-height:150px; border-radius:4px;" />'
                '<br>'
                '<label style="font-size:12px; cursor:pointer; color:#ef4444;">'
                '<input type="checkbox" name="{}" value="ext:{}"> 삭제'
                '</label>'
                '</div>',
                order_name, path, src, delete_name, path,
            ))
        # Uploaded images (local paths)
        for path in uploads:
            src = f'{settings.STORAGE_URL}{path}'
            items.append(format_html(
                '<div style="cursor:grab; text-align:center; padding:8px; '
                'border:1px solid #e5e7eb; border-radius:8px; background:white;">'
                '<input type="hidden" name="{}" value="up:{}">'
                '<img src="{}" style="max-height:150px; border-radius:4px;" />'
                '<br>'
                '<label style="font-size:12px; cursor:pointer; color:#ef4444;">'
                '<input type="checkbox" name="{}" value="up:{}"> 삭제'
                '</label>'
                '</div>',
                order_name, path, src, delete_name, path,
            ))

        return format_html(
            '<div id="{}" class="sortable-gallery" '
            'style="display:flex; flex-wrap:wrap; gap:12px;">'
            '{}</div>'
            '<p style="font-size:12px; color:#6b7280; margin-top:8px;">'
            'drag &amp; drop으로 순서를 변경할 수 있습니다</p>'
            '{}',
            gallery_id,
            mark_safe(''.join(items)),
            SORTABLE_SCRIPT,
        )

    # --- Pending changes link (readonly field in form) ---

    @admin.display(description='대기 중인 변경')
    def pending_changes_link(self, obj: Race) -> str:
        if not obj.pk:
            return '-'
        count = getattr(obj, '_pending_changes_count', None)
        if count is None:
            count = RacePendingChange.objects.filter(race_id=obj.pk, status='pending').count()
        if not count:
            return '없음'
        url = reverse('admin:races_racependingchange_changelist')
        return format_html(
            '<a href="{}?race__id__exact={}&status=pending" '
            'style="color:#2563eb; text-decoration:underline;">'
            '{}건의 변경이 대기 중입니다</a>',
            url, obj.pk, count,
        )

    def response_change(self, request: HttpRequest, obj: Race) -> HttpResponse:
        if '_continue' not in request.POST and '_addanother' not in request.POST:
            return HttpResponseRedirect(request.path)
        response: HttpResponse = super().response_change(request, obj)
        return response

    # --- File upload / delete / reorder handling ---

    def save_model(self, request: HttpRequest, obj: Model, form: BaseForm, change: bool) -> None:
        obj = cast(Race, obj)
        # Main image: delete / upload
        if request.POST.get('_delete_image'):
            obj.image_path = None
        image_file = form.cleaned_data.get('image_file')
        if image_file:
            obj.image_path = _save_upload(image_file, 'races')

        # Course & giveaway images: reorder / delete / upload
        for kind in ('course', 'giveaway'):
            order = request.POST.getlist(f'_{kind}_order')
            deletes = set(request.POST.getlist(f'_delete_{kind}_image'))

            if order:
                # Gallery was rendered -> use submitted order
                ordered = [p for p in order if p not in deletes]
            else:
                # No gallery (new race or no images) -> keep existing
                ext = [f'ext:{p}' for p in (getattr(obj, f'{kind}_images') or [])]
                up = [f'up:{p}' for p in (getattr(obj, f'{kind}_image_uploads') or [])]
                ordered = [p for p in (ext + up) if p not in deletes]

            # Split back by source prefix
            new_ext = [p[4:] for p in ordered if p.startswith('ext:')]
            new_up = [p[3:] for p in ordered if p.startswith('up:')]

            # Append newly uploaded files
            new_files = request.FILES.getlist(f'{kind}_image_files')
            for f in new_files:
                new_up.append(_save_upload(f, f'races/{kind}'))

            setattr(obj, f'{kind}_images', new_ext or None)
            setattr(obj, f'{kind}_image_uploads', new_up or None)

        self._auto_lock_edited_fields(request, obj, form, change)

        with reviewed_race_edit(obj, form.changed_data if change else ()):
            # Unfold annotates the hook as Form even for Django ModelForm instances.
            super().save_model(request, obj, cast(Form, form), change)
        remember(obj, form.changed_data, 'admin')

    def _auto_lock_edited_fields(self, request: HttpRequest, obj: Race, form: BaseForm, change: bool) -> None:
        """편집된 크롤러 추적 필드를 locked_fields 에 자동 추가.

        - 신규 생성(change=False)에는 적용하지 않는다 (어차피 처음 만드는 값).
        - 사용자가 locked_fields 자체를 직접 편집한 경우는 의도를 존중하여 건너뛴다.
        """
        if not change or not form.changed_data:
            return
        if 'locked_fields' in form.changed_data:
            return

        newly_locked = obj.lock_fields_for_edit(form.changed_data)
        if not newly_locked:
            return

        labels = ', '.join(
            RacePendingChange.FIELD_LABELS.get(f, f) for f in newly_locked
        )
        messages.info(
            request,
            f'편집한 필드를 크롤러 자동 갱신에서 보호 처리했습니다: {labels}',
        )

    # --- List display ---

    @admin.display(description='대회명')
    def title_short(self, obj: Race) -> str:
        return obj.title[:30] + ('...' if len(obj.title) > 30 else '')

    @admin.display(description='종목')
    def sport_badge(self, obj: Race) -> str:
        colors = {
            'running': '#087856',
            'swimming': '#1d4ed8',
            'cycling': '#92400e',
            'triathlon': '#b91c1c',
            'trail_running': '#6d28d9',
        }
        color = colors.get(obj.sport, '#6b7280')
        return format_html(
            '<span style="background:{}; color:white; padding:2px 8px; '
            'border-radius:4px; font-size:12px;">{}</span>',
            color, obj.sport_label,
        )

    @admin.display(description='상태')
    def status_badge(self, obj: Race) -> str:
        status = obj.computed_status
        colors = {
            'upcoming': '#6b7280',
            'registration_open': '#087856',
            'registration_closed': '#92400e',
            'finished': '#475569',
            'cancelled': '#b91c1c',
        }
        color = colors.get(status, '#6b7280')
        return format_html(
            '<span style="background:{}; color:white; padding:2px 8px; '
            'border-radius:4px; font-size:12px;">{}</span>',
            color, obj.status_label,
        )

    @admin.display(description='출처')
    def source_badge(self, obj: Race) -> str:
        label = dict(SOURCE_CHOICES).get(obj.source, obj.source or '미확인')
        return format_html(
            '<span style="padding:2px 6px; border-radius:4px; '
            'font-size:11px; border:1px solid #d1d5db;">{}</span>',
            label,
        )

    @admin.display(description='검증', boolean=True)
    def verified_icon(self, obj: Race) -> bool:
        return obj.is_verified

    @admin.display(description='대기')
    def pending_changes_badge(self, obj: Race) -> str:
        count = getattr(obj, '_pending_changes_count', 0)
        if not count:
            return '-'
        return format_html(
            '<span style="background:#f59e0b; color:white; padding:2px 8px; '
            'border-radius:10px; font-size:12px;">{}</span>',
            count,
        )

    @admin.action(description='선택된 대회 일정 확인 중으로 표시', permissions=['change'])
    def review_schedules(self, request: HttpRequest, queryset: QuerySet[Race]) -> None:
        queryset.update(schedule_under_review=True)

    @admin.action(description='선택된 대회 검증 완료 처리', permissions=['change'])
    def verify_races(self, request: HttpRequest, queryset: QuerySet[Race]) -> None:
        now = timezone.now()
        if request.user.is_authenticated:
            user = request.user.get_username() or 'admin'
        else:
            user = 'admin'
        queryset.filter(Q(verified_at__isnull=True) | Q(schedule_under_review=True)).update(
            schedule_under_review=False,
            verified_at=now,
            verified_by=user,
        )

    @admin.action(description='선택된 대회 접수마감 처리', permissions=['change'])
    def close_registration(self, request: HttpRequest, queryset: QuerySet[Race]) -> None:
        set_reviewed_status(queryset, 'registration_closed')

    @admin.action(description='선택된 대회 취소 처리', permissions=['change'])
    def cancel_races(self, request: HttpRequest, queryset: QuerySet[Race]) -> None:
        set_reviewed_status(queryset, 'cancelled')

    @admin.display(description='항목별 출처와 충돌 이력')
    def source_details(self, obj: Race) -> str:
        if not obj.pk:
            return '수집 기록 없음'
        labels = {'roadrun': 'Roadrun', 'official': '공식 요강', 'official_notice': '공식 공지', 'admin': '관리자'}
        fields = RacePendingChange.FIELD_LABELS

        def link(url: str | None) -> str:
            if not url or not url.startswith(('https://', 'http://')):
                return ''
            return format_html('<a href="{}" target="_blank" rel="noopener noreferrer">근거 보기</a>', url)

        from .services.enrichment import venue_map

        warning = ''
        if current := venue_map(obj):
            change = obj.pending_changes.filter(
                field_name='location', source='organizer', status='approved', reviewed_by='system',
            ).order_by('-reviewed_at', '-pk').first()
            if change and change.new_value == obj.location:
                previous = (change.organizer_data or {}).get('previous_map', {})
                kept = [f'{name} {value}' for name, value in current.items() if previous.get(name) == value]
                if kept:
                    warning = format_html(
                        '<div class="messagelist"><p class="warning"><strong>지도 정보 확인</strong> '
                        '공식 장소 변경 · {} → {}. 기존 {} 정보는 계속 공개됩니다.</p></div>',
                        change.old_value, change.new_value, ' · '.join(kept),
                    )

        sources = format_html_join(
            '', '<tr><th>{}</th><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>',
            ((fields.get(name, name), labels.get(data['source'], data['source']), data.get('verified_at') or '기록 없음',
              data.get('last_matched_at') or '—', link(data.get('url')))
             for name, data in sorted((obj.field_sources or {}).items())),
        )
        rows = format_html_join(
            '', '<tr><th>{}</th><td>{} ({})</td><td>{} ({}) {}</td><td>{}회</td><td>{}</td></tr>',
            ((fields.get(row.field_name, row.field_name), row.kept_value, labels.get(row.kept_source, '미확인'),
              row.incoming_value, labels.get(row.source, row.source), link(row.source_url), row.count,
              timezone.localtime(row.last_seen).strftime('%Y-%m-%d %H:%M'))
             for row in obj.source_conflicts.order_by('-last_seen')[:30]),
        )
        return format_html(
            '{}<table><tr><th>항목</th><th>출처</th><th>확인 시각</th><th>다른 출처 일치</th><th>근거</th></tr>{}</table>'
            '<h4>최근 충돌 30건</h4><table><tr><th>항목</th><th>유지한 값</th><th>수집한 값</th>'
            '<th>누적</th><th>마지막 확인</th></tr>{}</table>', warning, sources, rows,
        )

    @admin.display(description='마지막 수집 결과')
    def collection_details(self, obj: Race) -> str:
        report = obj.collection_report or {}
        if not report:
            return '수집 기록 없음'
        links = format_html_join('', '<div><a target="_blank" rel="noopener noreferrer" href="{}">{}</a></div>',
                                 ((u, u) for u in report.get('sources') or [report['url']]
                                  if u.startswith(('https://', 'http://'))))
        reasons = {
            'VENUE_MISSING': '장소 근거 부족', 'VENUE_MISMATCH': '장소 불일치', 'TITLE_MISMATCH': '대회명 불일치',
            'PREVIOUS_EDITION': '이전 연도 요강', 'DATE_AMBIGUOUS': '날짜 여러 개', 'DATE_MISSING': '개최일 근거 부족',
            'DATE_MISMATCH': '개최일 불일치', 'EDITION_MISMATCH': '회차 불일치', 'CANCELLATION_REVIEW': '개최 취소 검토',
            'RACE_DAY_UNCONFIRMED': '기간 중 출발일 미확인', 'MENU_DISCOVERY_FAILED': '상세 탐색 실패',
            'PAGE_EMPTY': '빈 페이지', 'PAGE_LOAD_FAILED': '접근 실패', 'OUT_OF_SCOPE': '다른 사이트 또는 회차',
            'IMAGE_READ_FAILED': '이미지 판독 실패', 'MATCHED': '동일 대회 확인',
            'IMAGE_DOWNLOAD_FAILED': '이미지 다운로드 실패', 'IMAGE_DECODE_FAILED': '이미지 파일 해석 실패',
            'IMAGE_MODEL_FAILED': 'AI 이미지 판독 오류', 'IMAGE_REJECTED': '관련 없는 이미지',
            'COLLECTED': '이미지 확인', 'SEASON_MISMATCH': '다른 시즌 요강',
            'VENUE_CONFLICT': '공식 자료 간 장소 충돌', 'OPTION_CONFLICT': '참가비 조건 불명확',
            'START_CONFLICT': '출발 시각 충돌', 'REFUND_DEADLINE': '마감 근거 검토',
            'STALE_REGISTRATION': '이전 회차 접수 기간', 'KIT_SCOPE': '지급 대상 확인 필요',
            'EDITION_MISSING': '회차 근거 부족', 'POSTER_UNCONFIRMED': '포스터 근거 부족',
            'FEE_CONFLICT': '공식 자료 간 참가비 충돌', 'DATE_CONFLICT': '공식 자료 간 개최일 충돌',
            'VIRTUAL_PERIOD': '비대면 누적형', 'PROVISIONAL_DATE': '개최일 예정', 'NAVIGATION_LIMIT': '탐색 한도 도달',
            'SAVED': '저장 완료', 'PENDING_REVIEW': '검토 대기', 'LOCKED': '관리자 잠금',
            'NO_CANDIDATE': '수집 근거 없음', 'NOT_ANNOUNCED': '공개 전', 'UNCHANGED': '변경 없음',
            'IDENTITY_MISMATCH': '대회 불일치', 'IDENTITY_INSUFFICIENT': '동일 대회 근거 부족',
        }
        labels = {**RacePendingChange.FIELD_LABELS, 'schedule': '일정', 'error': '수집 오류',
                  'giveaways': '기념품', 'giveaway_images': '기념품 사진', 'course_images': '코스 이미지',
                  'artwork': '요강 이미지'}
        fields = format_html_join(
            '', '<tr><th>{}</th><td>{}</td></tr>',
            ((labels.get(name, name), reasons.get(value, value)) for name, value in sorted(report.get('fields', {}).items())),
        )
        attempts = format_html_join(
            '', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}자</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>',
            ((row['url'], row.get('status', '-'), reasons.get(row['reason'], row['reason']), row['length'],
              row.get('frames', '-'), row.get('links', '-'), row.get('posters', '-'), row.get('evidence', ''))
             for row in report.get('trace', [])),
        )
        trace = format_html(
            '<h4>공식 페이지 탐색 기록</h4><table><tr><th>주소</th><th>HTTP</th><th>판정</th><th>본문</th>'
            '<th>프레임</th><th>후보 링크</th><th>판독 시도</th><th>근거</th></tr>{}</table>', attempts,
        ) if attempts else ''
        stages = {'download': '다운로드', 'decode': '파일 해석', 'model': 'AI 판독',
                  'cache': '기존 판정 재사용', 'text': '안내 문구'}
        media = format_html_join(
            '', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>',
            ((labels.get(m['field'], m['field']), stages.get(m['stage'], m['stage']),
              reasons.get(m['result'], m['result']), m['url']) for m in report.get('media', [])),
        )
        pictures = format_html('<h4>이미지별 확인 결과</h4><table>{}</table>', media) if media else ''
        # A verified race can have useful evidence even when an automated proposal is disallowed.
        observations = format_html_join(
            '', '<li><strong>{}</strong> {} {}</li>',
            ((reasons.get(check['code'], check['code']), check['summary'],
              format_html_join(' ', '<a href="{}" target="_blank" rel="noopener noreferrer">근거 {}</a>',
                               ((url, i) for i, url in enumerate(check['sources'], 1)
                                if url.startswith(('https://', 'http://')))))
             for check in report.get('checks', [])),
        )
        checks = format_html('<h4>추가 확인 근거</h4><ul>{}</ul>', observations) if observations else ''
        return format_html('<p>{}</p><table>{}</table><p>{}</p><p>{}</p>{}{}{}{}',
                           report['checked'], fields, report.get('notice') or '',
                           ' / '.join(report.get('review', [])), checks, links, trace, pictures)

    @admin.action(description='선택한 대회 공식 정보 재수집', permissions=['change'])
    def retry_enrichment(self, request: HttpRequest, queryset: QuerySet[Race]) -> None:
        from celery import current_app
        ids = list(queryset.filter(auto_update_enabled=True).values_list('pk',flat=True))
        for start in range(0, len(ids), 100):
            current_app.send_task('crawler.enrich', kwargs={'race_ids':ids[start:start+100]}, queue='crawler')
        self.message_user(request, f'{len(ids)}건 재수집을 요청했습니다.')

    def has_merge_permission(self, request: HttpRequest) -> bool:
        return bool(request.user.is_superuser and self.has_change_permission(request)
                    and self.has_delete_permission(request))

    @admin.action(description='중복 대회 병합 미리보기', permissions=['merge'])
    def merge_duplicates(self, request: HttpRequest, queryset: QuerySet[Race]) -> HttpResponse | None:
        if not self.has_merge_permission(request) or request.method != 'POST':
            raise PermissionDenied
        races = list(queryset.order_by('pk')[:3])
        if len(races) != 2 or request.POST.get('select_across') == '1':
            self.message_user(request, '병합할 대회 두 건만 선택하세요.', messages.ERROR)
            return None
        context = {
            **self.admin_site.each_context(request), 'opts': self.model._meta,
            'title': '중복 대회 병합', 'races': races,
        }
        template = 'admin/races/race/merge.html'
        if 'target' not in request.POST:
            context['race_choices'] = [(race, self.source_badge(race)) for race in races]
            return TemplateResponse(request, template, context)
        source, target = races
        if str(source.pk) == request.POST['target']:
            source, target = target, source
        if str(target.pk) != request.POST['target']:
            raise PermissionDenied
        try:
            # Retain the preview's row locks through the final validation and write.
            with transaction.atomic():
                preview = merge_races(source.pk, target.pk)
                payload = json.dumps([request.user.pk, preview], cls=DjangoJSONEncoder, sort_keys=True)
                token = signing.Signer(salt='races.admin.merge').signature(payload)
                if 'confirmation' in request.POST:
                    if not constant_time_compare(request.POST['confirmation'], token):
                        raise MergeConflict('미리보기와 현재 정보가 다릅니다. 다시 확인하세요.')
                    result = merge_races(source.pk, target.pk, apply=True)
                    note = f"#{source.pk} 기록을 #{target.pk}로 병합했습니다. 병합 로그 #{result['merge_log_id']}"
                    self.log_change(request, target, note)
                    self.message_user(request, note)
                    return HttpResponseRedirect(request.get_full_path())
        except MergeConflict as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return None
        return TemplateResponse(request, template, {
            **context, 'preview': preview, 'confirmation': token,
            'relations': [(m._meta.verbose_name, preview['relations'][m._meta.label_lower])
                          for m in RELATION_MODELS],
        })

    actions = ['retry_enrichment', 'review_schedules', 'verify_races', 'close_registration', 'cancel_races',
               'merge_duplicates']


# ---------------------------------------------------------------------------
# RacePendingChangeAdmin
# ---------------------------------------------------------------------------

@admin.register(RacePendingChange)
class RacePendingChangeAdmin(ModelAdmin):
    list_display = [
        'race_link', 'field_label_display', 'value_comparison',
        'status_badge', 'source', 'registered_at',
    ]
    list_display_links = ['field_label_display']
    list_select_related = ['race']
    list_filter = [PendingStatusDefaultFilter, 'field_name']
    search_fields = ['race__title']
    ordering = ['-created_at']
    readonly_fields = [
        'race', 'field_name', 'old_value', 'new_value',
        'source', 'status', 'reviewed_by', 'reviewed_at',
        'value_comparison_detail', 'official_evidence', 'organizer_data',
    ]

    fieldsets = (
        ('변경 정보', {
            'fields': ('race', 'field_name', 'source', 'status'),
        }),
        ('값 비교', {
            'fields': ('value_comparison_detail', 'official_evidence', 'organizer_data'),
        }),
        ('검토 정보', {
            'fields': ('reviewed_by', 'reviewed_at'),
        }),
    )

    def get_model_count(self, request: HttpRequest) -> int | None:
        """Show pending count as navigation badge (unfold feature)."""
        return RacePendingChange.objects.filter(status='pending').count() or None

    @admin.display(description='대회명')
    def race_link(self, obj: RacePendingChange) -> str:
        if obj.race:
            url = reverse('admin:races_race_change', args=[obj.race_id])
            return format_html(
                '<a href="{}">{}</a>',
                url, obj.race.title,
            )
        return '-'

    @admin.display(description='등록일시', ordering='created_at')
    def registered_at(self, obj: RacePendingChange) -> str:
        created = obj.created_at
        if timezone.is_naive(created):
            # Legacy PostgreSQL timestamps use the database connection's wall time.
            created = timezone.make_aware(created, connections[obj._state.db or DEFAULT_DB_ALIAS].timezone)
        return timezone.localtime(created).strftime('%Y-%m-%d %H:%M')

    @admin.display(description='필드')
    def field_label_display(self, obj: RacePendingChange) -> str:
        if (obj.organizer_data or {}).get('urgent') and obj.new_value == 'cancelled':
            return '긴급 검토 · 대회 개최 취소'
        return obj.field_label

    @admin.display(description='공식 원문 근거')
    def official_evidence(self, obj: RacePendingChange) -> str:
        if check := (obj.organizer_data or {}).get('check'):
            links = format_html_join('', '<p><a href="{}" target="_blank" rel="noopener noreferrer">{}</a></p>',
                                     ((url, url) for url in check['sources'] if url.startswith(('http://', 'https://'))))
            return format_html('<p>{}</p>{}', check['summary'], links)
        return format_html_join(
            '', '<p><a href="{}" target="_blank" rel="noopener noreferrer">{}</a><br>{}</p>',
            ((row.source, row.source, row.evidence) for row in
             obj.observations.order_by('-run__checked_at')[:5]),
        ) or '—'

    @admin.display(description='변경 내용')
    def value_comparison(self, obj: RacePendingChange) -> str:
        if (obj.organizer_data or {}).get('check') and obj.new_value == obj.old_value:
            return format_html('<p>{}</p><p>기존 값 유지 확인 · 변경이 필요하면 대회 정보에서 수정해 주세요.</p>',
                               self.official_evidence(obj))
        if obj.field_name == 'period_race' and (obj.organizer_data or {}).get('snapshot'):
            import json

            before = (obj.organizer_data or {})['snapshot']
            entry = json.loads(obj.new_value or '{}')
            rows = format_html_join('', '<li>{} ({} ~ {}) 1인 {}원</li>', (
                (p['name'], p['start'], p['end'], f"{p['per_person']:,}") for p in entry['phases']
            ))
            links = format_html_join(' ', '<a href="{}" target="_blank" rel="noopener noreferrer">공식 자료 {}</a>',
                                     ((url, i) for i, url in enumerate(entry['sources'], 1)
                                      if url.startswith(('https://', 'http://'))))
            return format_html(
                '<p>기존 {} {} 출발, 개인 종목 {}</p>'
                '<p>기존 접수 {}부터 등록된 마감일 {}까지. 기존 상태 {} 유지</p>'
                '<p>승인하면 개인 종목과 첫날 출발 시각을 지우고 {} ~ {} 팀전으로 변경합니다.</p>'
                '<p>팀당 {}명, 피날레 {} {}</p><p>{}</p>'
                '<ul>{}</ul><p>접수 기간은 첫 모집일부터 마지막 모집일까지 적용합니다. 명단 마감은 {}입니다.</p>{}',
                before['race_date'], before['start_time'] or '미정',
                ', '.join(Race.distance_names(before['distances'])) or '없음',
                before['registration_start'] or '미정', before['registration_end'] or '미정', before['status'] or '날짜 기준',
                entry['start_date'], entry['end_date'], entry['team_size'], entry['finale']['day'],
                entry['finale']['time'], entry['verification'], rows, entry['roster_deadline'], links,
            )
        if table := comparison_table(obj):
            return table
        return format_html(
            '<div class="pending-text"><del>{}</del><span aria-hidden="true">→</span><ins>{}</ins></div>',
            obj.old_value or '없음', obj.new_value or '없음',
        )

    @admin.display(description='값 비교 (상세)')
    def value_comparison_detail(self, obj: RacePendingChange) -> str:
        return self.value_comparison(obj)

    @admin.display(description='상태')
    def status_badge(self, obj: RacePendingChange) -> str:
        return format_html(
            '<span class="review-status" data-status="{}">{}</span>', obj.status, obj.status_display,
        )

    @admin.action(description='선택된 변경사항 일괄 승인', permissions=['change'])
    @batch_listing_changes()
    def bulk_approve(self, request: HttpRequest, queryset: QuerySet[RacePendingChange]) -> None:
        if request.user.is_authenticated:
            user = request.user.get_username() or 'admin'
        else:
            user = 'admin'
        count = skipped = 0
        for change in queryset.filter(status='pending'):
            if change.approve(reviewed_by=user):
                count += 1
            else:
                skipped += 1
        self.message_user(request, f'{count}건의 변경이 승인되었습니다.')
        if skipped:
            self.message_user(
                request, f'{skipped}건은 반영하지 않았습니다. 잠금 항목은 대회 편집 화면에서 직접 수정해 주세요.',
                level=messages.WARNING,
            )
        if queryset.filter(status='pending').exists():
            self.message_user(request, '남은 요청의 접수 기간과 최신 대회 정보를 확인하세요.', level=messages.WARNING)

    @admin.action(description='선택된 변경사항 일괄 거부', permissions=['change'])
    def bulk_reject(self, request: HttpRequest, queryset: QuerySet[RacePendingChange]) -> None:
        if request.user.is_authenticated:
            user = request.user.get_username() or 'admin'
        else:
            user = 'admin'
        count = 0
        for change in queryset.filter(status='pending'):
            if change.reject(reviewed_by=user):
                count += 1
        self.message_user(request, f'{count}건의 변경이 거부되었습니다.')

    actions = ['bulk_approve', 'bulk_reject']


# ---------------------------------------------------------------------------
# ReviewAdmin
# ---------------------------------------------------------------------------

@admin.register(Review)
class ReviewAdmin(ModelAdmin):
    list_display = ['race_link', 'display_nickname_col', 'member_email', 'rating_stars', 'comment_short', 'like_count_col', 'created_at']
    list_filter = ['rating']
    search_fields = ['race__title', 'nickname', 'user__email', 'comment']
    ordering = ['-created_at']
    readonly_fields = ['race', 'user', 'nickname', 'rating', 'ip_hash', 'created_at']

    fieldsets = (
        ('리뷰 정보', {
            'fields': ('race', 'user', 'nickname', 'rating', 'comment'),
        }),
        ('상세 정보', {
            'fields': ('completion_time', 'course_difficulty', 'operation_satisfaction', 'recommendation_tags'),
        }),
    )

    @admin.display(description='대회명')
    def race_link(self, obj: Review) -> str:
        if obj.race:
            url = reverse('admin:races_race_change', args=[obj.race_id])
            return format_html(
                '<a href="{}">{}</a>',
                url, obj.race.title[:30],
            )
        return '-'

    @admin.display(description='닉네임')
    def display_nickname_col(self, obj: Review) -> str:
        return obj.display_nickname

    @admin.display(description='회원 이메일')
    def member_email(self, obj: Review) -> str:
        user = obj.user
        return user.email if user is not None else '(기존 익명 리뷰)'

    @admin.display(description='공감')
    def like_count_col(self, obj: Review) -> int:
        return obj.like_count

    @admin.display(description='평점')
    def rating_stars(self, obj: Review) -> str:
        stars = '\u2605' * obj.rating + '\u2606' * (5 - obj.rating)
        if obj.rating >= 4:
            color = '#22c55e'
        elif obj.rating >= 3:
            color = '#f59e0b'
        else:
            color = '#ef4444'
        return format_html(
            '<span style="color:{};">{}</span>',
            color, stars,
        )

    @admin.display(description='내용')
    def comment_short(self, obj: Review) -> str:
        return obj.comment[:40] + ('...' if len(obj.comment) > 40 else '')


# ---------------------------------------------------------------------------
# DeviceTokenAdmin
# ---------------------------------------------------------------------------

@admin.register(DeviceToken)
class DeviceTokenAdmin(ModelAdmin):
    list_display = ['token_short', 'platform', 'subscribed_sports', 'subscribed_regions', 'created_at']
    list_filter = ['platform']
    search_fields = ['token']
    ordering = ['-created_at']

    @admin.display(description='토큰')
    def token_short(self, obj: DeviceToken) -> str:
        return obj.token[:20] + '...'


# ---------------------------------------------------------------------------
# RaceFavoriteAdmin (관심대회 - 단순 북마크)
# ---------------------------------------------------------------------------

@admin.register(RaceFavorite)
class RaceFavoriteAdmin(ModelAdmin):
    list_display = ['user', 'race_link', 'created_at']
    search_fields = ['user__email', 'race__title']
    ordering = ['-created_at']
    readonly_fields = ['created_at']
    autocomplete_fields = ['race']

    @admin.display(description='대회명')
    def race_link(self, obj: RaceFavorite) -> str:
        if obj.race:
            url = reverse('admin:races_race_change', args=[obj.race_id])
            return format_html('<a href="{}">{}</a>', url, obj.race.title[:30])
        return '-'


# ---------------------------------------------------------------------------
# RaceParticipationAdmin (관심대회 - 참가 계획 "내 시즌")
# ---------------------------------------------------------------------------

@admin.register(RaceParticipation)
class RaceParticipationAdmin(ModelAdmin):
    list_display = [
        'user', 'race_link', 'status_badge', 'planned_codes',
        'main_goal', 'updated_at',
    ]
    list_filter = ['status', 'main_goal', 'updated_at']
    search_fields = ['user__email', 'race__title', 'note']
    ordering = ['-updated_at']
    readonly_fields = ['created_at', 'updated_at']
    autocomplete_fields = ['race']

    @admin.display(description='대회명')
    def race_link(self, obj: RaceParticipation) -> str:
        if obj.race:
            url = reverse('admin:races_race_change', args=[obj.race_id])
            return format_html('<a href="{}">{}</a>', url, obj.race.title[:30])
        return '-'

    @admin.display(description='상태')
    def status_badge(self, obj: RaceParticipation) -> str:
        colors = {
            RaceParticipation.STATUS_MAYBE: '#6b7280',
            RaceParticipation.STATUS_GOING: '#22c55e',
        }
        color = colors.get(obj.status, '#6b7280')
        return format_html(
            '<span style="background:{}; color:white; padding:2px 8px; '
            'border-radius:4px; font-size:12px;">{}</span>',
            color, obj.get_status_display(),
        )


# ---------------------------------------------------------------------------
# ReviewLikeAdmin
# ---------------------------------------------------------------------------

@admin.register(ReviewLike)
class ReviewLikeAdmin(ModelAdmin):
    list_display = ['id', 'review', 'ip_hash_short', 'created_at']
    ordering = ['-created_at']
    readonly_fields = ['review', 'ip_hash', 'created_at']

    @admin.display(description='IP Hash')
    def ip_hash_short(self, obj: ReviewLike) -> str:
        return obj.ip_hash[:16] + '...'
