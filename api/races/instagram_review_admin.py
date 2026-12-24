"""Staff review of Instagram race proposals. Only the decision service mutates races."""

import re
from typing import Any

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect, QueryDict
from django.template.response import TemplateResponse
from django.urls import reverse
from unfold.admin import ModelAdmin

from accounts.courses import course_rows

from .constants import REGIONS, SPORT_LABELS
from .models import InstagramRaceReview, Race
from .review_mail import _BUCKETS, _FIELDS, _SPORTS, _STATUS, _public_link, _text
from .services.instagram_review_decision import MAX_COURSE_FEE, approve_review, course_key, exclude_review


def _date_field(label: str) -> forms.DateField:
    return forms.DateField(label=label, required=False, widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))


class ReviewForm(forms.Form):
    title = forms.CharField(label='대회명', max_length=200, required=False)
    sport = forms.ChoiceField(label='종목', choices=[('', '선택'), *SPORT_LABELS.items()], required=False)
    race_date = _date_field('대회 시작일')
    race_end_date = _date_field('대회 종료일')
    region = forms.ChoiceField(label='지역', choices=[('', '선택'), *((s, s) for s in [*REGIONS, '기타'])], required=False)
    location = forms.CharField(label='장소', max_length=100, required=False)
    registration_start = _date_field('접수 시작일')
    registration_end = _date_field('접수 마감일')
    status = forms.ChoiceField(label='접수 상태', required=False, choices=[
        ('', '기존 상태 유지 · 신규는 날짜로 계산'),
        ('registration_open', '접수 중'), ('registration_closed', '접수 마감'),
    ])
    organizer = forms.CharField(label='주최사', max_length=100, required=False)
    official_url = forms.URLField(label='공식 안내 주소', assume_scheme='https', max_length=500, required=False)


def _event(payload: dict[str, Any]) -> dict[str, Any]:
    event = payload.get('event')
    return event if isinstance(event, dict) and event else payload


def _initial(payload: dict[str, Any]) -> dict[str, Any]:
    event = _event(payload)
    sport = str(event.get('discipline') or event.get('sport') or '')
    url = _public_link(event.get('official_url') or payload.get('source_url') or event.get('source_url'))
    if re.match(r'https?://(?:[\w-]+\.)*instagram\.com(?:/|$)', url):
        url = _public_link(payload.get('verification_url'))
    title = event.get('title', '')
    additional = event.get('registration_phase') == 'additional'
    return {
        'title': '' if str(title).startswith(('공식 대회 링크 확인', '공식 링크 대회명 확인')) else title,
        'sport': {'marathon': 'running', 'duathlon': 'triathlon', 'aquathlon': 'triathlon'}.get(sport, sport),
        'race_date': event.get('event_date') or event.get('race_date'),
        'race_end_date': event.get('event_end_date') or event.get('race_end_date'),
        'registration_start': None if additional else event.get('registration_start'),
        'registration_end': None if additional else event.get('registration_end'),
        'location': event.get('location'), 'region': event.get('region'),
        'organizer': event.get('organizer') or payload.get('organizer'), 'official_url': url,
    }


def _matches(payload: dict[str, Any]) -> list[Race]:
    ids = {row['id'] for row in (payload.get('matches') or [])
           if isinstance(row, dict) and type(row.get('id')) is int and 0 < row['id'] < 2**63}
    return list(Race.objects.filter(pk__in=ids).order_by('race_date', 'pk'))


def _course_label(item: dict[str, Any]) -> str:
    name, fee = _text(item.get('name')), item.get('fee')
    if type(fee) is int:
        return f'{name} {fee:,}원'
    if isinstance(fee, str) and fee.strip():
        return f'{name} {_text(fee)}'
    return name


def _courses(value: Any) -> str:
    return ' · '.join(_course_label(item) for item in course_rows(value)) or '—'


class FeeForm(forms.Form):
    fee = forms.IntegerField(
        label='참가비(원)', min_value=0, max_value=MAX_COURSE_FEE, required=False,
        widget=forms.NumberInput(attrs={'inputmode': 'numeric'}),
    )


class ExistingCourseForm(FeeForm):
    remove = forms.BooleanField(label='승인 시 삭제', required=False)


class AddCourseForm(FeeForm):
    include = forms.BooleanField(label='추가', required=False)
    name = forms.CharField(label='코스명', max_length=100, required=False)


CourseFormSet = forms.formset_factory(AddCourseForm, extra=1)


class CourseEditor:
    """Bind only the selected race's inputs. Existing course identity stays on the server."""

    def __init__(self, race: Race | None, collected: Any, data: QueryDict | None) -> None:
        self.target = str(race.pk) if race else 'new'
        self.locked = bool(race and race.is_field_locked('distances'))
        self.existing: list[dict[str, Any]] = []
        if self.locked:
            return
        prefix = f'courses-{self.target}'
        if data is not None and (data.get('target') != self.target or (
            race and data.get(f'version_{self.target}') != race.updated_at.isoformat()
        )):
            data = None
        suggestions: dict[str, list[dict[str, Any]]] = {}
        for row in course_rows(collected):
            if isinstance(row.get('name'), str):
                fee = row.get('fee')
                suggestions.setdefault(course_key(row['name']), []).append({
                    'name': row['name'], 'fee': fee if type(fee) is int and 0 <= fee <= MAX_COURSE_FEE else None,
                })
        existing_keys = set()
        current = race.distances if race else None
        for index, raw in enumerate(current if isinstance(current, list) else []):
            rows = course_rows([raw])
            if not rows:
                continue
            row = rows[0]
            key = course_key(str(row.get('name') or ''))
            existing_keys.add(key)
            matches = suggestions.get(key, [])
            suggested = matches[0].get('fee') if len(matches) == 1 else None
            self.existing.append({
                'index': index, 'course': row, 'current': _course_label(row),
                'suggested': suggested, 'suggested_label': f'{suggested:,}원' if type(suggested) is int else '',
                'form': ExistingCourseForm(data, prefix=f'{prefix}-existing-{index}'),
            })
        initial = [row for key, rows in suggestions.items() if key not in existing_keys for row in rows]
        self.additions = CourseFormSet(
            data if data is not None and any(k.startswith(prefix + '-add-') for k in data) else None,
            prefix=f'{prefix}-add', initial=initial,
        )

    def edits(self) -> list[dict[str, Any]]:
        if self.locked:
            return []
        edits = []
        for row in self.existing:
            form = row['form']
            if not form.is_bound:
                continue
            if not form.is_valid():
                raise ValidationError('기존 코스의 참가비를 확인해 주세요.')
            if form.cleaned_data['remove']:
                if form.data.getlist(form.add_prefix('remove')) != ['on'] or form.cleaned_data['fee'] is not None:
                    raise ValidationError('삭제할 코스의 참가비 변경을 해제해 주세요.')
                edits.append({'index': row['index'], 'remove': True})
            elif (fee := form.cleaned_data['fee']) is not None:
                edits.append({'index': row['index'], 'fee': fee})
        if self.additions.is_bound:
            if not self.additions.is_valid():
                raise ValidationError('추가할 코스와 참가비를 확인해 주세요.')
            for entry in self.additions.cleaned_data:
                if entry.get('include'):
                    edits.append({'name': entry['name'], 'fee': entry['fee']})
        return edits


def _comparison(payload: dict[str, Any], races: list[Race], initial: dict[str, Any]) -> dict[str, Any]:
    event = _event(payload)
    rows = []
    for key, field in ReviewForm.base_fields.items():
        if key == 'status':
            continue
        value = initial[key]
        current = [getattr(race, key) for race in races]
        if key == 'sport':
            value = _SPORTS.get(event.get('discipline') or value, value)
            current = [SPORT_LABELS.get(item, item) for item in current]
        if key == 'official_url':
            current = [_public_link(item) for item in current]
        rows.append((field.label, _text(value), [_text(item) for item in current]))
    rows.append(('접수 상태', _STATUS.get(event.get('registration_status', ''), '미확인'),
                 [race.status_label for race in races]))
    rows.append(('코스·참가비', _courses(event.get('distances')), [_courses(race.distances) for race in races]))
    changes = []
    for key, diff in payload.get('changes', {}).items():
        if isinstance(diff, dict):
            name = re.sub(r'([A-Z])', r'_\1', key).lower()
            changes.append((_FIELDS.get(name, _text(key)), _text(diff.get('old')), _text(diff.get('new'))))
    urls = [payload.get('source_url'), *payload.get('instagram_posts', []), *payload.get('sources', []),
            payload.get('verification_url'),
            event.get('official_url'), event.get('source_url'), event.get('evidence_url'), event.get('registration_url')]
    updates = []
    if event.get('registration_phase') == 'additional':
        updates.append(('추가 접수', _text(event.get('registration_start')), _text(event.get('registration_end')),
                        _STATUS.get(event.get('registration_status', ''), '미확인')))
    for item in payload.get('registration_updates', []):
        if isinstance(item, dict):
            urls.append(item.get('source_url'))
            phase = {'additional': '추가 접수', 'general': '일반 접수'}.get(item.get('phase', ''), '접수 공지')
            updates.append((phase, _text(item.get('start')), _text(item.get('end')), _STATUS.get(item.get('status', ''), '미확인')))
    evidence = [(label, _text(event[key])) for key, label in (
        ('amateur_evidence', '일반 참가 자격'), ('event_evidence', '개최 근거'),
        ('registration_status_evidence', '접수 상태 근거'),
    ) if event.get(key)]
    reason = payload.get('reason') or payload.get('message')
    return {
        'rows': rows, 'changes': changes, 'updates': updates, 'evidence': evidence,
        'reason': _text(reason) if reason else '',
        'links': list(dict.fromkeys(safe for url in urls if (safe := _public_link(url)))),
        'reporters': [_text(name).lstrip('@') for name in payload.get('reporters', [])],
    }


@admin.register(InstagramRaceReview)
class InstagramReviewAdmin(ModelAdmin):
    list_display = ('proposal', 'category', 'status', 'last_seen', 'decided_by')
    list_filter = ('status', 'bucket')
    search_fields = ('payload__event__title', 'payload__title', 'payload__reporters', 'race__title')
    list_select_related = ('decided_by',)
    actions = None

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    @admin.display(description='대회명')
    def proposal(self, obj: InstagramRaceReview) -> str:
        return _text(_event(obj.payload).get('title') or obj.payload.get('title') or '대회 정보 확인')

    @admin.display(description='분류')
    def category(self, obj: InstagramRaceReview) -> str:
        return _BUCKETS.get(obj.bucket, obj.bucket)

    @transaction.atomic
    def change_view(self, request: HttpRequest, object_id: str, form_url: str = '',
                    extra_context: dict[str, Any] | None = None) -> HttpResponse:
        review = self.get_object(request, object_id)
        if not review:
            raise Http404
        if not request.user.is_authenticated or not self.has_view_or_change_permission(request, review):
            raise PermissionDenied
        can_decide = self.has_change_permission(request, review) and review.status == review.STATUS_PENDING
        if request.method == 'POST' and not can_decide:
            raise PermissionDenied

        if request.method == 'POST':
            review = InstagramRaceReview.objects.select_for_update().get(pk=review.pk)
            if review.payload.get('revision', '') != request.POST.get('review_revision', ''):
                return HttpResponse('수집 정보가 변경됐습니다. 새로고침 후 다시 검토해 주세요.', status=409)
        payload = review.payload
        races = _matches(payload)
        targets = races if request.user.has_perm('races.change_race') else []
        can_create = not payload.get('matches') and request.user.has_perm('races.add_race')
        action = request.POST.get('action', '')
        note = request.POST.get('note', '').strip()
        initial = _initial(payload)
        form = ReviewForm(request.POST if action == 'approve' else None, initial=initial, label_suffix='')
        editors = {}
        if can_decide:
            for candidate in ([None] if can_create else targets):
                editor = CourseEditor(candidate, _event(payload).get('distances'),
                                      request.POST if action == 'approve' else None)
                editors[editor.target] = editor
        errors: list[str] = []
        if request.method == 'POST':
            try:
                if action == 'exclude':
                    exclude_review(review.pk, actor=request.user, note=note)
                    self.message_user(request, '검토 후보를 제외했습니다.')
                elif action == 'approve':
                    target = request.POST.get('target', '')
                    if not target or request.POST.get('confirmed') != 'on':
                        raise ValidationError('반영 대상을 선택하고 공식 안내와 참가 자격을 확인해 주세요.')
                    if target == 'new':
                        if not can_create:
                            raise PermissionDenied
                        target_id, version = None, None
                    else:
                        if target not in {str(race.pk) for race in targets}:
                            raise PermissionDenied
                        target_id = int(target)
                        version = request.POST.get(f'version_{target}')
                    if not form.is_valid():
                        raise ValidationError('입력한 대회 정보를 확인해 주세요.')
                    details = form.cleaned_data.copy()
                    if edits := editors[target].edits():
                        details['distances'] = edits
                    race = approve_review(review.pk, actor=request.user, details=details,
                                          target_id=target_id, target_version=version, note=note)
                    self.message_user(request, f'대회 #{race.pk}에 반영했습니다.')
                else:
                    raise ValidationError('처리 방법을 선택해 주세요.')
            except ValidationError as exc:
                errors = exc.messages
            else:
                return HttpResponseRedirect(reverse('admin:races_instagramracereview_change', args=[review.pk]))

        request.current_app = self.admin_site.name
        return TemplateResponse(request, 'admin/races/instagram_review.html', {
            **self.admin_site.each_context(request), **(extra_context or {}),
            'title': '인스타그램 대회 검토', 'opts': self.model._meta, 'original': review,
            'review': review, 'proposal': self.proposal(review), 'category': self.category(review),
            'matches': races, 'targets': targets, 'can_create': can_create, 'can_decide': can_decide,
            'missing_matches': len(races) < len(payload.get('matches') or []),
            'form': form, 'errors': errors, 'note': note, 'selected': request.POST.get('target'),
            'course_editors': editors.values(),
            'saved_courses': _courses(review.race.distances) if review.race else '',
            **_comparison(payload, races, initial),
        })
