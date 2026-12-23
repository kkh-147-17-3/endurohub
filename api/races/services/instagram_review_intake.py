"""Keep Instagram findings separate from races until an administrator acts."""

from datetime import date
import re
from typing import Any
from urllib.parse import urlsplit

from django.conf import settings
from django.db import connection, transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone

from races.services.instagram_proposal import Payload, digest, event_key, fingerprint, merge, unchanged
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


def _group(report: Payload, remaining: Payload) -> dict[str, tuple[str, Payload]]:
    groups: dict[str, tuple[str, Payload]] = {}
    links = []
    covered = set()
    for bucket in (*_BUCKETS, 'unchanged'):
        if bucket != 'unchanged':
            remaining[bucket] = []
        for entry in report.get(bucket, []):
            posts = instagram_posts(entry)
            if bucket == 'unchanged':
                covered.update(posts)
                continue
            if not posts:
                remaining[bucket].append(entry)
                continue
            if _historical(entry, timezone.localdate()):
                continue
            payload = _payload(entry, posts)
            if not payload['event'].get('event_date') and not payload['matches']:
                links.append((bucket, payload))
                continue
            key = event_key(payload)
            if key in groups:
                prior_bucket, prior = groups[key]
                payload = merge(prior, payload)
                bucket_name = prior_bucket
            else:
                bucket_name = bucket
            groups[key] = (bucket_name, payload)

    # Attach failed lookups after processing all buckets, regardless of report order.
    for bucket, link in links:
        posts_for_link = set(link['instagram_posts'])
        targets = [key for key, (_, item) in groups.items() if posts_for_link.intersection(item['instagram_posts'])]
        if targets:
            for key in targets:
                category, item = groups[key]
                groups[key] = (category, merge(item, link, evidence_only=True))
        elif not posts_for_link.issubset(covered):
            key = event_key(link)
            if key in groups:
                link = merge(groups[key][1], link, evidence_only=True)
            groups[key] = (bucket, link)
    return groups


@transaction.atomic
def link_instagram_reviews(report: dict[str, Any]) -> dict[str, Any]:
    """Serialize intake only. The admin decision remains the sole race writer."""
    if report.get('source') not in _CRAWLER_REPORTS:
        return report
    remaining = {**report, 'instagram_review': []}
    groups = _group(report, remaining)
    if not groups:
        return remaining
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(hashtext('instagram_review_intake'))")
    # Older rows have no key. Derive it in memory without rewriting decisions.
    history: dict[str, list[InstagramRaceReview]] = {}
    lookup = Q(payload__review_key__in=list(groups)) | ~Q(payload__has_key='review_key')
    known_posts: set[str] = set()
    for _, item in groups.values():
        if not item['event'].get('event_date'):
            for post in item['instagram_posts']:
                lookup |= Q(payload__instagram_posts__contains=[post]) if connection.vendor == 'postgresql' else Q(payload__icontains=post)
    required = {'event', 'matches', 'instagram_posts', 'registration_updates', 'changes', 'reason'}
    for row in InstagramRaceReview.objects.select_for_update().filter(lookup).order_by('-pk'):
        data = row.payload
        if not isinstance(data, dict) or not required.issubset(data):
            continue
        history.setdefault(data.get('review_key') or event_key(data), []).append(row)
        if data['event'].get('event_date'):
            known_posts.update(data['instagram_posts'])
    seen = timezone.now()
    for key, (bucket, payload) in groups.items():
        if not payload['event'].get('event_date') and set(payload['instagram_posts']).issubset(known_posts):
            continue
        if len(payload['matches']) == 1:
            race = Race.objects.filter(pk=payload['matches'][0]['id']).first()
            if race and unchanged(payload, race):
                continue
        rows = history.get(key, [])
        signature = fingerprint(payload)
        decided = next((r for r in rows if r.status != r.STATUS_PENDING), None)
        if decided and (fingerprint(decided.payload) == signature or signature in decided.payload.get('observations', [])):
            continue
        pending = next((r for r in rows if r.status == r.STATUS_PENDING), None)
        if pending:
            payload = merge(pending.payload, payload)
        # A merged decision also covers replays of its individual observations.
        payload['observations'] = sorted(set(payload.get('observations', [])) | {signature})
        payload['review_key'] = key
        payload.pop('revision', None)
        payload['revision'] = digest(payload)
        if pending:
            if pending.payload != payload:
                pending.payload = payload
                pending.save(update_fields=['payload', 'last_seen'])
            else:
                InstagramRaceReview.objects.filter(pk=pending.pk).update(last_seen=seen)
            review = pending
        else:
            review = InstagramRaceReview.objects.create(
                fingerprint=digest([signature, decided.pk if decided else None]), bucket=bucket, payload=payload,
            )
        remaining['instagram_review'].append(_card(review))
    return remaining


def pending_instagram_cards() -> list[dict[str, Any]]:
    today = timezone.localdate()
    return [_card(review) for review in InstagramRaceReview.objects.filter(status=InstagramRaceReview.STATUS_PENDING)
            if not _historical(review.payload, today)]
