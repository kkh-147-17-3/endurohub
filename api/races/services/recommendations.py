"""Rank races that a visitor can still enter or plan for."""

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import groupby
from typing import Any, Collection

from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.db.models import Case, F, Q, QuerySet, Value, When
from django.db.models.functions import Coalesce
from django.utils import timezone

from core.models import AnalyticsEvent

from ..constants import REGIONS, SCHEDULE_FIELDS, SCHEDULE_REVIEW_FIELDS, SPORT_LABELS
from ..models import Race, RaceFavorite, RaceParticipation, RacePendingChange
from ..publication import public_races

LOOKBACK_DAYS = 30
MAX_EVENTS = 100
RESULT_COUNT = 6
EVENT_WEIGHTS = {'review_submit': 4, 'race_view': 2, 'race_search': 3, 'race_search_nl': 3}


def build_event_filter(user: User | None = None, session_id: str = '', since: datetime | None = None) -> Q:
    if not user and not session_id:
        return Q(pk__in=[])
    owner = Q(user=user) if user else Q(session_id=session_id, user__isnull=True)
    return owner & Q(
        event_type__in=EVENT_WEIGHTS.keys(),
        created_at__gte=since or timezone.now() - timedelta(days=LOOKBACK_DAYS),
    )


def _valid(values: object, choices: Collection[str]) -> list[str]:
    items = values if isinstance(values, list) else [values]
    return list(dict.fromkeys(item for item in items if isinstance(item, str) and item in choices))


@dataclass
class Interests:
    sports: Counter[str] = field(default_factory=Counter)
    regions: Counter[str] = field(default_factory=Counter)
    excluded: set[int] = field(default_factory=set)

    def add(self, sports: object, regions: object, weight: int) -> None:
        for sport in _valid(sports, SPORT_LABELS):
            self.sports[sport] += weight
        for region in _valid(regions, REGIONS):
            self.regions[region] += weight

    def load_member(self, user: User) -> None:
        profile = getattr(user, 'profile', None)
        if profile:
            self.add(profile.preferred_sports, profile.preferred_regions, 12)

        # A plan and a bookmark on the same race express one choice.
        planned = RaceParticipation.objects.filter(user=user).exclude(
            status=RaceParticipation.STATUS_ARCHIVED,
        ).values_list('race_id', 'race__sport', 'race__region')
        saved = RaceFavorite.objects.filter(user=user).values_list('race_id', 'race__sport', 'race__region')
        for race_id, sport, region in planned.union(saved).order_by('-race_id'):
            self.excluded.add(race_id)
            self.add(sport, region, 6)

    def load_events(self, events: QuerySet[AnalyticsEvent]) -> None:
        recent = timezone.now() - timedelta(days=7)
        seen: set[tuple[str, str]] = set()
        history = events.order_by('-created_at', '-pk').values_list(
            'event_type', 'item_type', 'item_id', 'properties', 'created_at',
        )[:MAX_EVENTS]
        for kind, item_type, item_id, props, created in history:
            if not isinstance(props, dict) or kind not in EVENT_WEIGHTS:
                continue
            weight = EVENT_WEIGHTS[kind] * (2 if created >= recent else 1)
            if kind in ('race_search', 'race_search_nl'):
                # Ignore free text and repeated requests for a filter (e.g. pagination).
                for key, choices, scores in (
                    ('sport', SPORT_LABELS, self.sports), ('region', REGIONS, self.regions),
                ):
                    for value in _valid(props.get(key), choices):
                        if (key, value) not in seen:
                            scores[value] += weight
                            seen.add((key, value))
            elif item_type == 'race' and item_id.isascii() and item_id.isdigit():
                race_id = int(item_id)
                if 0 < race_id < 2**63 and race_id not in self.excluded:
                    self.excluded.add(race_id)
                    self.add(props.get('sport'), props.get('region'), weight)


def _affinity(field_name: str, preferences: list[str]) -> Case:
    # Favor sport over region. Stronger signals determine order within each list.
    return Case(*(
        When(**{field_name: value}, then=Value(3 - index))
        for index, value in enumerate(preferences)
    ), default=Value(0))


def eligible_races(*, include_closed: bool = False) -> QuerySet[Race]:
    today = timezone.localdate()
    # Use the same status rules as search. Also reject contradictory legacy
    # imports and stale manual overrides, even if they still say "open".
    statuses = ['registration_open', 'upcoming']
    if include_closed:
        statuses.append('registration_closed')
    candidates = (
        public_races().upcoming().by_status(statuses)
        .filter(schedule_under_review=False)
        .exclude(organizer_review__has_any_keys=SCHEDULE_REVIEW_FIELDS)
        .exclude(pk__in=RacePendingChange.objects.filter(
            status='pending', field_name__in=SCHEDULE_FIELDS,
        ).values('race_id'))
        .exclude(title__in=['', '0'])
        .alias(last_day=Coalesce('race_end_date', 'race_date'))
        .exclude(
            Q(race_end_date__lt=F('race_date'))
            | Q(registration_start__gt=F('registration_end'))
            | Q(registration_end__gt=F('last_day')) | Q(registration_start__gt=F('last_day'))
            | Q(status='registration_open', registration_start__gt=today)
            | Q(status='upcoming', registration_start__lte=today, registration_end__gte=today)
        )
    )

    if include_closed:
        return candidates.exclude(registration_end__lt=today, status__in=['registration_open', 'upcoming'])
    return candidates.exclude(registration_end__lt=today)


def public_link(title: str, slug: str) -> bool:
    if title.strip() in ('', '0') or not slug.strip():
        return False
    try:
        Race.validate_public_slug(slug)
    except ValidationError:
        return False
    return True


def _rank(
    interests: Interests, sports: list[str], regions: list[str], *, related_to: Race | None = None,
) -> list[Race]:
    today = timezone.localdate()
    candidates = eligible_races().exclude(pk__in=interests.excluded)
    if related_to:
        candidates = candidates.filter(sport=related_to.sport)

    is_open = Q(status='registration_open') | (
        (Q(status='') | Q(status__isnull=True)) & Q(registration_start__lte=today, registration_end__gte=today)
    )
    closing = is_open & Q(registration_end__lte=today + timedelta(days=7))
    # Details already require a sport match. Keep open alternatives visible
    # even if the entire local calendar is still awaiting registration dates.
    priority = ('-availability', '-affinity') if related_to else ('-affinity', '-availability')
    # Fetch only ranking fields for a bounded shortlist, then hydrate the winners.
    rows = candidates.annotate(
        is_checked=Case(When(verified_at__isnull=False, then=Value(1)), default=Value(0)),
        affinity=_affinity('sport', sports) * 2 + _affinity('region', regions),
        availability=Case(
            When(closing, then=Value(3)), When(is_open, then=Value(2)),
            When(registration_start__gt=today, then=Value(1)), default=Value(0),
        ),
    ).order_by(
        *priority, Case(When(closing, then='registration_end')),
        '-is_checked', '-view_count', 'race_date', 'pk',
    ).values_list('affinity', 'availability', 'sport', 'region', 'pk', 'slug', 'title')[:RESULT_COUNT * 6]

    selected: list[int] = []
    # Avoid filling the first screen with a single discipline and region.
    # Diversity never promotes a weaker match or an unknown registration period.
    for _, group in groupby(rows, key=lambda row: row[:2]):
        pairs: set[tuple[str, str]] = set()
        repeats: list[int] = []
        for _, _, sport, region, pk, slug, title in group:
            if not public_link(title, slug):
                continue
            pair = (sport, region)
            if pair in pairs:
                repeats.append(pk)
            else:
                selected.append(pk)
                pairs.add(pair)
        selected.extend(repeats)
        if len(selected) >= RESULT_COUNT:
            break
    ids = selected[:RESULT_COUNT]
    races = Race.objects.in_bulk(ids)
    return [races[pk] for pk in ids if pk in races]


def build_recommendations(events: QuerySet[AnalyticsEvent], user: User | None = None) -> dict[str, Any]:
    interests = Interests()
    if user:
        interests.load_member(user)
    interests.load_events(events)
    sports = [value for value, _ in interests.sports.most_common(3)]
    regions = [value for value, _ in interests.regions.most_common(3)]
    races = _rank(interests, sports, regions)
    matched = any(r.sport in sports or r.region in regions for r in races)
    return {
        'type': 'personalized' if matched else 'popular',
        'races': races,
        'reason': {'topSports': sports, 'topRegions': regions} if matched else None,
    }


def popular_recommendations() -> dict[str, Any]:
    return build_recommendations(AnalyticsEvent.objects.none())


def related_recommendations(race: Race, *, shown: Collection[int] = ()) -> list[dict[str, Any]]:
    """Anonymous, contextual alternatives even on old search-engine landings."""
    interests = Interests(excluded={race.pk, *shown})
    races = _rank(interests, [], [race.region] if race.region else [], related_to=race)
    slots = []
    for is_open, label in ((True, '지금 접수 가능한 대회'), (False, '같은 종목의 예정 대회')):
        matches = [r for r in races if r.is_registration_open == is_open]
        if matches:
            slots.append({'label': label, 'races': matches})
    return slots
