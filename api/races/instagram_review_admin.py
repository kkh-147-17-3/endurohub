"""Staff review of Instagram race proposals. Only the decision service mutates races."""

import re
from typing import Any

from django import forms
from django.contrib import admin
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from unfold.admin import ModelAdmin

from .constants import REGIONS, SPORT_LABELS
from .models import InstagramRaceReview, Race
from .review_mail import _BUCKETS, _FIELDS, _SPORTS, _STATUS, _public_link, _text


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


def _courses(value: Any) -> str:
    return ' · '.join(
        _text(item.get('name')) + (f" {item['fee']:,}원" if type(item.get('fee')) is int else '')
        for item in value or [] if isinstance(item, dict)
    ) or '—'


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

        payload = review.payload
        races = _matches(payload)
        targets = races if request.user.has_perm('races.change_race') else []
        can_create = not payload.get('matches') and request.user.has_perm('races.add_race')
        action = request.POST.get('action', '')
        note = request.POST.get('note', '').strip()
        initial = _initial(payload)
        form = ReviewForm(request.POST if action == 'approve' else None, initial=initial, label_suffix='')
        errors: list[str] = []
        if request.method == 'POST':
            from .services.instagram_review_decision import approve_review, exclude_review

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
                    race = approve_review(review.pk, actor=request.user, details=form.cleaned_data,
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
            **_comparison(payload, races, initial),
        })
