"""Keep Instagram findings separate from races until an administrator acts."""

from datetime import date
from hashlib import sha256
import json
import re
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from races.models import InstagramRaceReview, Race
from races.review_mail import _historical, _public_link, _text


_BUCKETS = ('review', 'duplicates', 'new', 'changes', 'issues')
_CRAWLER_REPORTS = {'instagram_business_discovery', 'official_organizers'}
_POST = re.compile(r'/(?:p|reel|tv)/[A-Za-z0-9_-]+/?')
_FIELDS = (
    'title', 'discipline', 'event_date', 'event_end_date', 'location', 'region', 'organizer',
    'registration_start', 'registration_end', 'registration_status', 'registration_phase',
    'amateur_evidence', 'event_evidence', 'registration_status_evidence',
)
_SPORTS = {
    'marathon': ('running',), 'trail_running': ('trail_running', 'running'), 'swimming': ('swimming',),
    'cycling': ('cycling',), 'triathlon': ('triathlon',), 'duathlon': ('triathlon',), 'aquathlon': ('triathlon',),
}


def instagram_posts(entry: dict[str, Any]) -> list[str]:
    """Find original post permalinks in a report, including old reports without a source flag."""
    values = [entry.get('source_url'), *(entry.get('sources') or ())]
    values.extend(update.get('source_url') for update in (entry.get('registration_updates') or [])
                  if isinstance(update, dict))
    posts = set()
    for value in values:
        safe = _public_link(value)
        if not safe:
            continue
        target = urlsplit(safe)
        if target.hostname in {'www.instagram.com', 'instagram.com'} and _POST.fullmatch(target.path):
            posts.add(f'https://www.instagram.com{target.path.rstrip("/")}/')
    return sorted(posts)


def is_instagram_entry(entry: dict[str, Any]) -> bool:
    return bool(entry.get('reporters') or instagram_posts(entry))


def _match_races(entry: dict[str, Any], event: dict[str, Any]) -> list[dict[str, Any]]:
    from races.services.official_import import same_title

    ids = {int(ident) for row in (entry.get('matches') or []) if isinstance(row, dict)
           and type(ident := row.get('id')) is int and 0 < ident < 2**63}
    scope = Race.objects.all()
    if ids:
        rows = list(scope.filter(pk__in=ids))
    else:
        rows = []
        sports = _SPORTS.get(event.get('discipline', ''))
        title = event.get('title', '')
        start: date | None
        end: date | None
        try:
            start = date.fromisoformat(event.get('event_date', ''))
            end = date.fromisoformat(event.get('event_end_date') or start.isoformat())
        except ValueError:
            start = end = None
        if sports and title and start and end and 0 <= (end - start).days <= 31:
            candidate = Race(title=title, race_date=start)
            window = scope.filter(sport__in=sports, race_date__lte=end).filter(
                Q(race_date__gte=start) | Q(race_end_date__gte=start),
            )
            rows = [row for row in window.only('id', 'slug', 'title', 'sport', 'race_date') if same_title(candidate, row)]
    return [{'id': row.pk, 'slug': row.slug, 'title': row.title, 'sport': row.sport,
             'raceDate': row.race_date.isoformat()} for row in sorted(rows, key=lambda row: row.pk)]


def _payload(entry: dict[str, Any], posts: list[str]) -> dict[str, Any]:
    event = entry.get('event') or entry
    fields: dict[str, Any] = {key: _text(value) for key in _FIELDS if isinstance(value := event.get(key), str) and value.strip()}
    if registration := _public_link(event.get('registration_url')):
        fields['registration_url'] = registration
    courses = [{'name': _text(course.get('name')), 'fee': course.get('fee')}
               for course in event.get('distances') or []
               if isinstance(course, dict) and isinstance(course.get('name'), str)
               and (course.get('fee') is None or type(course.get('fee')) is int)]
    if courses:
        fields['distances'] = courses
    source_url = _public_link(entry.get('source_url')) or posts[0]
    sources = sorted({source_url, *posts, *(safe for value in (entry.get('sources') or [])
                                           if (safe := _public_link(value)))})
    changes = {key: {side: _text(change[side]) for side in ('old', 'new') if side in change}
               for key, change in (entry.get('changes') or {}).items() if isinstance(change, dict)}
    updates = [{**{key: _text(update[key]) for key in ('phase', 'start', 'end', 'status')
                   if update.get(key) is not None}, 'source_url': _public_link(update.get('source_url'))}
               for update in (entry.get('registration_updates') or []) if isinstance(update, dict)]
    reporters = sorted({_text(name) for name in entry.get('reporters', []) if isinstance(name, str)})
    return {
        'event': fields,
        'source_url': source_url, 'sources': sources, 'instagram_posts': posts,
        'organizer': _text(entry.get('organizer')) if entry.get('organizer') else '',
        'verification_url': _public_link(entry.get('verification_url')),
        'reporters': reporters, 'registration_updates': updates,
        'matches': _match_races(entry, fields), 'changes': changes,
        'reason': _text(entry.get('reason') or entry.get('message')) if entry.get('reason') or entry.get('message') else '',
    }


def _card(review: InstagramRaceReview) -> dict[str, Any]:
    path = reverse('admin:races_instagramracereview_change', args=[review.pk])
    return {**review.payload, 'admin_url': settings.APP_URL.rstrip('/') + path}


def link_instagram_reviews(report: dict[str, Any]) -> dict[str, Any]:
    """Save review records before delivery. Retrying a report preserves prior decisions."""
    if report.get('source') not in _CRAWLER_REPORTS:
        return report
    remaining = {**report, 'instagram_review': []}
    sent = set()
    seen = timezone.now()
    for bucket in _BUCKETS:
        remaining[bucket] = []
        for entry in report.get(bucket, []):
            posts = instagram_posts(entry)
            if not posts:
                remaining[bucket].append(entry)
                continue
            if _historical(entry, timezone.localdate()):
                continue
            payload = _payload(entry, posts)
            # Human decisions apply to immutable evidence and values, regardless of changing prose.
            identity = {key: value for key, value in payload.items() if key != 'reason'}
            fingerprint = sha256(json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
            review, created = InstagramRaceReview.objects.get_or_create(
                fingerprint=fingerprint, defaults={'bucket': bucket, 'payload': payload},
            )
            if not created:
                InstagramRaceReview.objects.filter(pk=review.pk).update(last_seen=seen)
            if review.status == InstagramRaceReview.STATUS_PENDING and review.pk not in sent:
                remaining['instagram_review'].append(_card(review))
                sent.add(review.pk)
    return remaining


def pending_instagram_cards() -> list[dict[str, Any]]:
    today = timezone.localdate()
    return [_card(review) for review in InstagramRaceReview.objects.filter(status=InstagramRaceReview.STATUS_PENDING)
            if not _historical(review.payload, today)]
