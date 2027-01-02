"""Which finished race pages stay in Google's index. The rules are in docs/past-race-index.md."""

import re
from collections.abc import Iterable
from datetime import timedelta

from django.conf import settings
from django.db.models import Count, Sum
from django.db.models.functions import Length
from django.utils import timezone

from ..introductions import introduction
from ..models import Race, Review
from ..publication import PAIRS
from ..serializers import RaceSerializer
from .race_editions import last_day, superseded

GRACE = timedelta(days=60)
# Fourteen months, because an annual race can move, such as 28 March 2026 to 22 May 2027.
NEXT_YEAR = timedelta(days=425)
REVIEW_CHARS = 50
PREPARATION_ITEMS = 3
TEXT_CHARS = 150
# Race IDs to keep whatever the rules say, because Search Console showed clicks on their pages.
KEPT: frozenset[int] = frozenset()


class _PublicPage(RaceSerializer):
    """The values a visitor sees, after disputed fees and unconfirmed times are hidden."""

    class Meta(RaceSerializer.Meta):
        fields = [
            'slug', 'title', 'sport', 'race_date', 'status',
            'distances', 'entry_fee', 'start_time', 'course_image_srcs', 'description',
        ]


def google_excluded(races: Iterable[Race]) -> set[int]:
    """IDs of the listed races whose pages should leave Google's index."""
    if not settings.PAST_RACE_NOINDEX_ENABLED:
        return set()
    today = timezone.localdate()
    old = [race.pk for race in races if today - last_day(race) > GRACE and race.pk not in KEPT]
    if not old:
        return set()
    reviewed = Review.objects.values('race').annotate(chars=Sum(Length('comment'))).filter(chars__gte=REVIEW_CHARS)
    rows = list(Race.objects.filter(pk__in=old).exclude(pk__in=reviewed.values('race')).exclude(recap_url__gt=''))
    replaced = superseded(rows)
    # Hide reviewed duplicates without public_races(): PostgreSQL spends over 100 ms planning its text patterns.
    shared = set(Race.objects.filter(description__in=[race.description for race in rows if race.description])
                 .exclude(slug__in=[pair.secondary for pair in PAIRS])
                 .values('description').annotate(races=Count('pk')).filter(races__gt=1)
                 .values_list('description', flat=True))
    public = _PublicPage()

    excluded = set()
    for race in rows:
        if not (race.is_cancelled or race.pk in replaced or today - last_day(race) > NEXT_YEAR):
            page = public.to_representation(race)
            own_text = '' if race.description in shared else re.sub(r'[\W_]', '', page['description'] or '')
            if PREPARATION_ITEMS <= sum(map(bool, (
                page['entry_fee'],
                page['course_image_srcs'],
                page['start_time'] or any(course.get('start_time') for course in page['distances'] or []),
                introduction(race) or len(own_text) >= TEXT_CHARS,
            ))):
                continue
        excluded.add(race.pk)
    return excluded
