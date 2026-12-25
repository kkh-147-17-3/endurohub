"""Build both versions of a notification from the same facts, without sending it."""
from datetime import date, datetime, timedelta
from ipaddress import ip_address
from math import isfinite
from typing import TypeGuard
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import EmailMultiAlternatives
from django.core.validators import URLValidator
from django.template.loader import render_to_string
from django.utils import timezone

from accounts.models import UserProfile
from accounts.courses import normalize_course_code, race_course_options
from races.models import Race


def _official_link(value: str | None) -> str:
    """Check the public HTTP(S) URL format locally, without resolving hosts."""
    if not value or not value.isprintable() or '\\' in value:
        return ''
    try:
        URLValidator(schemes=['http', 'https'])(value)
        parsed = urlsplit(value)
        if parsed.username is not None or not parsed.hostname or parsed.port == 0:
            return ''
        host = parsed.hostname.rstrip('.')
    except (ValidationError, ValueError):
        return ''
    try:
        address = ip_address(host)
    except ValueError:
        if (
            '.' not in host or host.rsplit('.', 1)[-1].isnumeric()
            or host.endswith(('.localhost', '.local', '.internal', '.lan', '.home.arpa', '.test', '.invalid'))
        ):
            return ''
    else:
        if not address.is_global or address.is_multicast:
            return ''
    return value


def _planned_courses(race: Race, planned_codes: list[str] | None) -> str:
    # The serializer also supplies a generic sport fallback for races without
    # courses. It is not an actual distance selected by the participant.
    if not isinstance(planned_codes, list) or not planned_codes or not isinstance(race.distances, list):
        return ''
    try:
        if not any(
            isinstance(d, dict) and (d.get('name') or (d.get('distance_meter') or 0) > 0)
            for d in race.distances
        ):
            return ''
        options = race_course_options(race)
        planned_codes = [normalize_course_code(race, code) for code in planned_codes if isinstance(code, str)]
    except (TypeError, ValueError, AttributeError, OverflowError):
        return ''  # Unusable imported distances should not suppress the reminder.
    return ', '.join(label for code, label in options if code in planned_codes and isinstance(label, str))


def _number(value: object) -> TypeGuard[int | float]:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and isfinite(value)


def _forecast(race: Race, today: date) -> str:
    """Use today's Open-Meteo update, preferring the hours around the start."""
    data = race.weather_forecast
    if not isinstance(data, dict) or race.race_date != today + timedelta(days=1):
        return ''
    try:
        fetched = datetime.fromisoformat(data.get('fetched_at', ''))
    except (ValueError, TypeError):
        return ''
    if timezone.is_naive(fetched) or timezone.localdate(fetched) != today:
        return ''

    window = data.get('race_window')
    window_wind = None
    if (
        race.start_time and isinstance(window, dict)
        and window.get('start_time') == race.start_time.strftime('%H:00')
        and window.get('end_time')
    ):
        period = f"{window['start_time']}~{window['end_time']} "
        low, high, rain = window.get('temp_min'), window.get('temp_max'), window.get('rain_prob_max')
        condition = window.get('condition')
        window_wind = window.get('wind')
    else:
        period = ''
        low, high, rain = data.get('temp_low'), data.get('temp_high'), data.get('rain_prob')
        condition = data.get('condition')
    parts = [condition] if isinstance(condition, str) and condition.strip() else []
    if _number(low) and _number(high) and low <= high:
        parts.append(f'{low:g}~{high:g}°C' if low != high else f'{low:g}°C')
    if _number(rain) and 0 <= rain <= 100:
        parts.append(f'최대 강수 확률 {rain:g}%')
    daily_wind = data.get('wind')
    if isinstance(window_wind, str) and window_wind.strip():
        parts.append(f'바람 {window_wind.strip()}')
    elif isinstance(daily_wind, str) and daily_wind.strip():
        parts.append(f'하루 최대 풍속 {daily_wind.strip()}')
    if not parts:
        return ''
    return f"{period}{', '.join(parts)} (Open-Meteo, 오늘 {timezone.localtime(fetched):%H:%M} 기준)"


def _date_label(day: date) -> str:
    return f'{day.year}년 {day.month}월 {day.day}일'


def _race_copy(kind: str, race: Race, today: date) -> tuple[str, str]:
    if kind == 'next_edition':
        return '다음 회차 일정이 확인됐어요', '알림을 신청한 대회의 새 일정을 확인하세요. 이 알림은 한 번만 보내드립니다.'
    if kind == 'registration_open':
        when = '오늘' if race.registration_start == today else '내일'
        return f'{when} 접수가 시작돼요', '신청 전에 주최 측 공지에서 접수 시간과 참가 조건을 확인하세요.'
    if kind == 'registration_closing':
        return '접수 마감까지 3일 남았어요', '참가를 계획하고 있다면 남은 자리와 마감 시간을 확인하세요.'
    if kind == 'race_changes':
        if race.computed_status == 'cancelled':
            return '대회가 취소됐어요', '이미 신청하셨다면 주최 측의 취소 안내를 확인하세요.'
        return '대회 정보가 바뀌었어요', '어떤 내용이 달라졌는지 확인하세요.'
    if kind == 'race_eve':
        return '내일은 대회 날이에요', '출발 전에 주최 측의 최종 공지에서 집결 장소와 준비물을 확인하세요.'
    if kind == 'record_reminder':
        return '완주 기록을 남기시겠어요?', '대회를 완주하셨다면 내 시즌에서 참가한 코스와 기록을 입력해 보세요.'
    raise ValueError(f'Unknown notification kind: {kind}')


def build_notification(
    kind: str, profile: UserProfile, race: Race | None, *,
    changes: list[dict[str, str]] | None = None, year: int | None = None,
    count: int = 0, personal_bests: int = 0, today: date, planned_codes: list[str] | None = None,
) -> EmailMultiAlternatives:
    app_url = settings.APP_URL.rstrip('/')
    facts: list[tuple[str, str]] = []
    changes = (changes or []) if kind in ('race_changes', 'race_eve') else []
    change_heading = '최근 7일간 변경 사항' if changes and kind == 'race_eve' else ''
    official_url = ''
    if kind == 'season_recap':
        year = year or today.year
        heading = f'{year}년 내 시즌 결산'
        intro = '내 시즌에 남긴 완주 기록 중 직접 PB로 표시한 기록도 따로 집계했어요.'
        title = ''
        facts = [('완주 기록', f'{count}건'), ('개인 최고 기록(PB)', f'{personal_bests}건')]
        action_label = '내 시즌 보기'
        action_url = f'{app_url}/timeline?year={year}'
    else:
        if race is None:
            raise ValueError(f'{kind} requires a race')
        heading, intro = _race_copy(kind, race, today)
        title = ' '.join(race.title.split())
        event_date = _date_label(race.race_date)
        if race.race_end_date and race.race_end_date != race.race_date:
            event_date += f' ~ {_date_label(race.race_end_date)}'
        if kind in ('registration_open', 'next_edition') and race.registration_start:
            facts.append(('접수 시작', _date_label(race.registration_start)))
        if kind in ('registration_open', 'registration_closing', 'next_edition') and race.registration_end:
            facts.append(('접수 마감', _date_label(race.registration_end)))
        if kind != 'race_changes':
            facts.append(('대회일', event_date))
            if kind == 'race_eve' and (courses := _planned_courses(race, planned_codes)):
                facts.append(('참가 예정 코스', courses))
            if kind == 'race_eve' and race.start_time:
                facts.append(('출발 시간', race.start_time.strftime('%H:%M')))
            location = (race.location or '').strip()
            address = (race.address or '').strip()
            if location not in ('', '-', '미정'):
                facts.append(('대회 장소', location))
            if kind == 'race_eve' and address not in ('', '-', '미정', location):
                facts.append(('주소', address))
            if kind == 'race_eve' and (weather := _forecast(race, today)):
                facts.append(('날씨 예보', weather))
        if kind == 'record_reminder':
            action_label = '내 시즌에서 기록 입력하기'
            action_url = f'{app_url}/timeline?year={race.race_date.year}'
        else:
            action_label = '대회 상세 보기'
            action_url = f"{app_url}/races/{quote(race.slug, safe='')}?utm_source=email&utm_medium={kind}"
            official_url = _official_link(race.official_url)

    subject = f'[EnduroHub] {title} — {heading}' if title else f'[EnduroHub] {heading}'
    body = [heading, intro, '', title] if title else [heading, intro, '']
    body.extend(f'{label}  {value}' for label, value in facts)
    if change_heading:
        body.extend(['', change_heading])
    body.extend(f"{ch['field_label']}  {ch['old_value'] or '—'} → {ch['new_value'] or '—'}" for ch in changes)
    body.extend(['', action_label, action_url])
    if official_url:
        body.extend(['', '주최 측 홈페이지', official_url])
    body.extend(['', f'이메일 수신 설정 및 수신 거부  {app_url}/mypage?section=email-settings#email-settings'])
    html = render_to_string('emails/notification.html', {
        'app_url': app_url, 'kind': kind, 'heading': heading, 'intro': intro, 'race_title': title,
        'facts': facts, 'changes': changes, 'action_label': action_label, 'action_url': action_url,
        'change_heading': change_heading, 'official_url': official_url,
    })
    message = EmailMultiAlternatives(
        subject=subject, body='\n'.join(body), from_email=settings.DEFAULT_FROM_EMAIL, to=[profile.user.email],
    )
    message.attach_alternative(html, 'text/html')
    return message
