import copy
import os
import re
import uuid
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Iterable, cast

from django.conf import settings
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, transaction
from django.db.models import (
    Avg,
    Case,
    Count,
    F,
    IntegerField,
    Max,
    Min,
    OuterRef,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.authentication import JWTAuthentication
from accounts.courses import finish_metric
from accounts.models import UserProfile
from accounts.serializers import RaceRecordSerializer, finish_allowed, upsert_linked_race_record
from core.analytics import track
from core.models import AnalyticsEvent
from core.pagination import StandardPagination
from core.utils import check_rate_limit, hash_ip, is_bot_request, post_count_subqueries
from notices.models import Notice
from posts.models import Post
from posts.serializers import PostListSerializer

from .listing_cache import listing_key
from .constants import DISTANCE_CATEGORIES, REGIONS, SCHEDULE_FIELDS, SCHEDULE_REVIEW_FIELDS, SPORTS
from .models import (
    DeviceToken, Race, RaceEditionAlert, RaceFavorite, RaceParticipation,
    RacePendingChange, Review, ReviewLike,
)
from .resolution import resolve_race, resolve_race_ids
from .edition_guides import PUBLIC_COURSE_FIELDS
from .introductions import introduction
from .publication import has_public_schedule, preferred_slug, public_races
from .services.crawl_policy import title_year_mismatch
from .services.google_index import google_excluded
from .services.race_editions import edition_alert_eligible, next_edition, past_races, race_options
from .services.timeline import published
from .services.recommendations import build_event_filter, build_recommendations, related_recommendations
from .status import cancellation_query


def _favorite_race_ids(request: Request, race_ids: Iterable[int] | None = None) -> set[int]:
    """Return set of race IDs favorited by the authenticated user (empty if anonymous)."""
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated:
        return set()
    qs = RaceFavorite.objects.filter(user=user)
    if race_ids is not None:
        qs = qs.filter(race_id__in=race_ids)
    return set(qs.values_list('race_id', flat=True))


def _inject_is_favorited(request: Request, race_dicts: list[dict[str, Any]]) -> None:
    """Overwrite isFavorited on a list of already-serialized race dicts for the current user.

    Used after cache retrieval since cached payloads are user-agnostic.
    """
    user = getattr(request, 'user', None)
    if not user or not user.is_authenticated or not race_dicts:
        return
    ids = [r['id'] for r in race_dicts if isinstance(r, dict) and 'id' in r]
    if not ids:
        return
    fav = set(RaceFavorite.objects.filter(
        user=user, race_id__in=ids,
    ).values_list('race_id', flat=True))
    for r in race_dicts:
        if isinstance(r, dict) and 'id' in r:
            r['isFavorited'] = r['id'] in fav
from .serializers import (
    DeviceTokenCreateSerializer,
    DeviceTokenSerializer,
    DeviceTokenUpdateSerializer,
    HomeRaceRecordSerializer,
    HomeRegistrationSerializer,
    HomeReviewSerializer,
    PastRaceSerializer,
    RaceFavoriteIdsSerializer,
    RaceListSerializer,
    RaceSerializer,
    RecommendationPreviewSerializer,
    ReviewCreateSerializer,
    ReviewSerializer,
    UpcomingRaceSerializer,
)


class HomeView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]
    CACHE_KEY = 'home_page_data_status_v4'
    CACHE_TTL = 300  # 5 minutes

    def get(self, request: Request) -> Response:
        cache_key = listing_key(self.CACHE_KEY)
        cached = cache.get(cache_key)
        if cached:
            import copy
            data = copy.deepcopy(cached)
            for key in ('closingSoon', 'upcomingRaces', 'recentlyAdded'):
                _inject_is_favorited(request, data.get(key) or [])
            return Response(data)

        today = timezone.localdate()

        closing_soon = public_races().closing_soon(7)[:6]

        upcoming = public_races().upcoming().filter(schedule_under_review=False).exclude(cancellation_query())
        upcoming_races = upcoming[:12]

        recently_added = public_races().order_by('-created_at')[:8]

        comment_count_sq, like_count_sq = post_count_subqueries()
        recent_posts = Post.objects.prefetch_related('races').annotate(
            _comment_count=comment_count_sq,
            _like_count=like_count_sq,
        ).order_by('-created_at')[:5]

        sport_counts_qs = upcoming.order_by().values('sport').annotate(
            count=Count('id')
        )
        sport_counts = {item['sport']: item['count'] for item in sport_counts_qs}

        total_upcoming = public_races().registration_open().count()

        data = {
            'closingSoon': RaceSerializer(closing_soon, many=True).data,
            'upcomingRaces': RaceSerializer(upcoming_races, many=True).data,
            'recentlyAdded': RaceSerializer(recently_added, many=True).data,
            'recentPosts': PostListSerializer(
                recent_posts, many=True,
                context={'include_tagged_races': True},
            ).data,
            'sportCounts': sport_counts,
            'totalUpcoming': total_upcoming,
        }
        cache.set(cache_key, data, self.CACHE_TTL)

        import copy
        response_data = copy.deepcopy(data)
        for key in ('closingSoon', 'upcomingRaces', 'recentlyAdded'):
            _inject_is_favorited(request, response_data.get(key) or [])
        return Response(response_data)


class HomeTodayView(APIView):
    """Registration starts and deadlines for today and the next seven KST dates."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        with timezone.override('Asia/Seoul'):
            return Response(self._schedule(timezone.localdate()))

    @staticmethod
    def _schedule(today: date) -> dict[str, Any]:
        until = today + timedelta(days=7)
        pending = RacePendingChange.objects.filter(
            status='pending',
            field_name__in=SCHEDULE_FIELDS,
        ).values('race_id')
        candidates = public_races().filter(
            Q(registration_start__range=(today, until)) | Q(registration_end__range=(today, until)),
            schedule_under_review=False,
            registration_start__lte=F('registration_end'),
            registration_end__gte=today,
        ).exclude(pk__in=pending).exclude(organizer_review__has_any_keys=SCHEDULE_REVIEW_FIELDS).only(
            'slug', 'title', 'sport', 'region', 'description', 'status', 'schedule_under_review',
            'race_date', 'race_end_date', 'registration_start', 'registration_end', 'registration_end_time', 'organizer_review',
        ).order_by('race_date', 'pk')

        groups: dict[str, list[tuple[date, Race]]] = {
            'opening': [], 'closing': [], 'nextOpening': [], 'nextClosing': [],
        }
        for race in candidates:
            start, close = race.registration_start, race.registration_end
            if not start or not close or not has_public_schedule(race):
                continue
            if race.race_end_date and race.race_end_date < race.race_date:
                continue
            # A cancellation, early closure or contradictory manual override
            # must not be promoted based solely on the original dates.
            expected = 'registration_open' if start <= today else 'upcoming'
            if race.computed_status != expected:
                continue
            if today <= start <= until:
                groups['opening' if start == today else 'nextOpening'].append((start, race))
            if today <= close <= until:
                groups['closing' if close == today else 'nextClosing'].append((close, race))

        data: dict[str, Any] = {'date': today.isoformat()}
        for key, events in groups.items():
            # Python's stable sort preserves race date and ID for ties.
            events.sort(key=lambda event: event[0])
            data[key] = HomeRegistrationSerializer([race for _, race in events[:5]], many=True).data
        return data


def _public_review_time() -> Subquery:
    from accounts.models import RaceRecord

    # The same race may have historical finishes imported from a merge.
    # Match the review's provenance as well as its author, in a single query.
    return Subquery(
        RaceRecord.objects.filter(
            user_id=OuterRef('user_id'), race_id=OuterRef('race_id'), is_public=True,
        ).annotate(
            source=Coalesce('merge_source_race_id', Value(0), output_field=IntegerField()),
        ).filter(
            source=Coalesce(OuterRef('merge_source_race_id'), Value(0), output_field=IntegerField()),
        ).values('duration_seconds')[:1]
    )


class HomeCommunityView(APIView):
    """Five most recently submitted reviews and public, linked finishes."""

    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        from accounts.models import RaceRecord

        # Count likes only for the five rows selected by the outer query. A
        # regular Count('likes') annotation makes PostgreSQL aggregate the
        # entire review/like table before applying LIMIT on every home visit.
        like_count = Coalesce(
            Subquery(
                ReviewLike.objects
                .filter(review_id=OuterRef('pk'))
                .order_by()
                .values('review_id')
                .annotate(count=Count('id'))
                .values('count'),
                output_field=IntegerField(),
            ),
            Value(0),
        )
        recent_reviews = list(
            Review.objects
            .select_related('race', 'user__profile')
            .only(
                'id', 'race_id', 'user_id', 'nickname', 'rating', 'comment',
                'completion_time', 'course_difficulty', 'operation_satisfaction',
                'recommendation_tags', 'created_at',
                'race__id', 'race__slug', 'race__title', 'race__sport', 'race__race_date',
                'user__id', 'user__profile__nickname',
            )
            .annotate(_like_count=like_count, _public_seconds=_public_review_time())
            .order_by('-created_at', '-pk')[:5]
        )
        review_ids = [review.pk for review in recent_reviews]
        liked_review_ids = set(
            ReviewLike.objects
            .filter(review_id__in=review_ids, ip_hash=hash_ip(request))
            .values_list('review_id', flat=True)
        )

        recent_records = list(
            RaceRecord.objects
            .filter(is_public=True, race__isnull=False)
            .select_related('race', 'user__profile')
            .only(
                'id', 'user_id', 'race_id', 'distance', 'course_code',
                'duration_seconds', 'created_at',
                'race__id', 'race__title', *(f'race__{field}' for field in PUBLIC_COURSE_FIELDS),
                'user__id', 'user__profile__nickname',
            )
            .order_by('-created_at', '-pk')[:5]
        )

        return Response({
            'recentReviews': HomeReviewSerializer(
                recent_reviews,
                many=True,
                context={'liked_review_ids': liked_review_ids},
            ).data,
            'recentRecords': HomeRaceRecordSerializer(
                recent_records,
                many=True,
                context={'request': request},
            ).data,
        })


class RecommendationsView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        user = request.user if request.user.is_authenticated else None
        session_id = request.COOKIES.get('ehub_sid') or request.META.get('HTTP_X_SESSION_ID', '')
        events = AnalyticsEvent.objects.filter(build_event_filter(user=user, session_id=session_id))
        result = build_recommendations(events, user)
        compact = request.query_params.get('compact') == '1'
        serializer = RecommendationPreviewSerializer if compact else RaceSerializer
        # Never reuse a personal ranking across accounts or after a new save.
        return Response({
            **result,
            'races': serializer(result['races'], many=True, context={'calendar_filters': compact}).data,
        }, headers={'Cache-Control': 'private, no-store'})


def _listed_regions() -> list[str]:
    # Cache the distinct query separately from the per-month calendar.
    region_key = listing_key('races_calendar_regions_v2')
    regions: list[str] | None = cache.get(region_key)
    if regions is None:
        regions = list(
            Race.objects.exclude(region__isnull=True)
            .exclude(region__in=['', '지역'])
            .values_list('region', flat=True)
            .distinct()
            .order_by('region')
        )
        cache.set(region_key, regions, 3600)
    return regions


def _race_filters(regions: list[str]) -> dict[str, Any]:
    return {
        'regions': list(dict.fromkeys([*REGIONS, *regions])),
        'sports': SPORTS,
        'distanceCategories': DISTANCE_CATEGORIES,
    }


class RaceListView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        sport = request.query_params.getlist('sport', [])
        if not sport:
            sport_single = request.query_params.get('sport')
            if sport_single:
                sport = [sport_single]

        region = request.query_params.getlist('region', [])
        if not region:
            region_single = request.query_params.get('region')
            if region_single:
                region = [region_single]

        status_filter = request.query_params.getlist('status', [])
        if not status_filter:
            status_single = request.query_params.get('status')
            if status_single:
                status_filter = [status_single]

        name = request.query_params.get('name')
        distance_category = request.query_params.getlist('distance_category', [])
        if not distance_category:
            dc_single = request.query_params.get('distance_category')
            if dc_single:
                distance_category = [dc_single]

        month_from = request.query_params.get('month_from') or None
        month_to = request.query_params.get('month_to') or None
        for field, month in (('month_from', month_from), ('month_to', month_to)):
            if month and not re.fullmatch(r'[1-9][0-9]{3}-(?:0[1-9]|1[0-2])', month):
                return Response({field: '개최월은 연도 네 자리와 월 두 자리로 입력해 주세요. 예) 2026-12'},
                                status=status.HTTP_400_BAD_REQUEST)
        if month_from and month_to and month_from > month_to:
            return Response({'month_to': '종료월은 시작월보다 앞설 수 없습니다.'}, status=status.HTTP_400_BAD_REQUEST)

        # Mobile-specific params
        upcoming_only = request.query_params.get('upcoming') == 'true'
        closing_soon_only = request.query_params.get('closing_soon') == 'true'
        try:
            days = int(request.query_params.get('days', 7))
            per_page = int(request.query_params['per_page']) if request.query_params.get('per_page') else None
            if not 0 <= days <= (date.max - timezone.localdate()).days or (per_page is not None and per_page < 1):
                raise ValueError
        except ValueError:
            return Response({'detail': '마감 일수와 페이지당 대회 수를 확인해 주세요.'}, status=status.HTTP_400_BAD_REQUEST)

        qs = public_races()

        # Unqualified searches show current/future races, not races that already
        # ended earlier this month. Explicit month bounds (or finished status)
        # retain access to the archive. Mobile flags intersect these filters.
        all_dates = request.query_params.get('period') == 'all'
        if upcoming_only or (not all_dates and not month_from and not month_to and 'finished' not in status_filter):
            qs = qs.upcoming()
        if month_from or month_to:
            qs = qs.by_month_range(month_from, month_to)
        if closing_soon_only:
            qs = qs.closing_soon(days)

        # Status choices are ORed with each other, then intersected with all
        # remaining filters. Keep this in SQL rather than loading every ID.
        has_closing_soon = 'closing_soon' in status_filter
        regular_statuses = [s for s in status_filter if s != 'closing_soon']
        if has_closing_soon and regular_statuses:
            qs = qs.filter(
                Q(pk__in=Race.objects.closing_soon(7).values('pk')) |
                Q(pk__in=Race.objects.by_status(regular_statuses).values('pk'))
            )
        elif has_closing_soon:
            qs = qs.closing_soon(7)
        elif regular_statuses:
            qs = qs.by_status(regular_statuses)

        if sport:
            qs = qs.by_sport(sport)
        if region:
            qs = qs.by_region(region)
        if name:
            qs = qs.by_name(name)

        # Distance category only when exactly 1 sport selected.
        if distance_category and len(sport) == 1:
            qs = qs.by_distance_category(sport[0], distance_category)

        # Drafts must not record a search or affect the visitor's recommendations.
        if request.query_params.get('count_only') == '1':
            return Response({'count': qs.count()})

        # Equal-date races need a stable tie-breaker across numbered pages.
        if closing_soon_only:
            qs = qs.order_by('registration_end', 'race_date', 'id')
        elif request.query_params.get('ordering') in ('race_date', '-race_date'):
            # Match PublicRaceSerializer's undated group before slicing into pages.
            last_day = Coalesce('race_end_date', 'race_date')
            needs_review = (
                Q(schedule_under_review=True) | Q(race_end_date__lt=F('race_date'))
                | Q(registration_start__gt=F('registration_end'))
                | Q(registration_start__gt=last_day) | Q(registration_end__gt=last_day)
            )
            displayed_date = Case(
                When(needs_review & ~cancellation_query(), then=None),
                default=F('race_date'),
            )
            sort_date = (displayed_date.desc(nulls_last=True)
                         if request.query_params.get('ordering') == '-race_date'
                         else displayed_date.asc(nulls_last=True))
            qs = qs.order_by(sort_date, 'id')
        else:
            qs = qs.order_by('race_date', 'id')

        paginator = StandardPagination()
        if per_page:
            paginator.page_size = min(per_page, 100)

        page: list[Race] = paginator.paginate_queryset(qs, request) or []
        page_ids = [r.id for r in page]
        favorite_ids = _favorite_race_ids(request, page_ids)
        serializer = RaceSerializer(page, many=True, context={'favorite_race_ids': favorite_ids})

        response_data = paginator.get_paginated_response(serializer.data).data
        response_data['filters'] = _race_filters(_listed_regions())
        applied = {
            'sport': sport,
            'region': region,
            'status': status_filter,
            'name': name,
            'distanceCategory': distance_category,
            'monthFrom': month_from,
            'monthTo': month_to,
        }
        response_data['applied'] = applied

        if sport or region or name or distance_category or status_filter:
            track('race_search', request, {
                k: v for k, v in applied.items() if v
            })

        return Response(response_data)


class RaceNlSearchView(APIView):
    """자연어 대회 검색. q(자연어)를 LLM으로 구조화 필터로 파싱 후 목록 반환.

    LLM 미설정/실패 시 q를 제목 키워드로 쓰는 폴백으로 동작한다.
    응답은 RaceListView 와 동일한 count/next/previous/results 형태에 interpretation(요약·칩)을 더한다.
    """
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request) -> Response:
        from .nl_search import VALID_DISTANCE_CATEGORIES, interpret_query

        raw_query = (request.query_params.get('q') or '').strip()

        today = timezone.localdate()
        parsed = interpret_query(raw_query, today) if raw_query else None

        if parsed is None:
            # 폴백: 키워드(제목) 검색만
            parsed = {
                'sports': [], 'regions': [], 'statuses': [],
                'distance_categories': [], 'month_from': '', 'month_to': '',
                'fee_max': None, 'q': raw_query, 'summary': '', 'chips': [],
            }

        sports = parsed['sports']
        regions = parsed['regions']
        statuses = parsed['statuses']
        distance_categories = parsed['distance_categories']
        fee_max = parsed['fee_max']
        keyword = parsed['q']

        # 월 범위: LLM 미지정 시 현재 월부터 (RaceListView 기본 동작과 동일)
        month_from = parsed['month_from'] or today.strftime('%Y-%m')
        month_to = parsed['month_to'] or None

        qs = public_races()
        if statuses:
            qs = qs.by_status(statuses)
        if sports:
            qs = qs.by_sport(sports)
        if regions:
            qs = qs.by_region(regions)
        # 거리 카테고리는 단일 종목일 때만 적용 (DISTANCE_CATEGORIES 가 종목별 키)
        applied_distance = []
        if distance_categories and len(sports) == 1:
            valid = VALID_DISTANCE_CATEGORIES.get(sports[0], set())
            applied_distance = [c for c in distance_categories if c in valid]
            if applied_distance:
                qs = qs.by_distance_category(sports[0], applied_distance)
        if fee_max:
            qs = qs.by_fee_max(fee_max)
        qs = qs.by_month_range(month_from, month_to)
        if keyword:
            qs = qs.by_name(keyword)

        paginator = StandardPagination()
        per_page = request.query_params.get('per_page')
        if per_page:
            paginator.page_size = min(int(per_page), 100)

        page: list[Race] = paginator.paginate_queryset(qs, request) or []
        page_ids = [r.id for r in page]
        favorite_ids = _favorite_race_ids(request, page_ids)
        serializer = RaceSerializer(page, many=True, context={'favorite_race_ids': favorite_ids})

        response_data = paginator.get_paginated_response(serializer.data).data
        response_data['interpretation'] = {
            'summary': parsed['summary'],
            'chips': parsed['chips'],
        }
        applied = {
            'query': raw_query,
            'sport': sports,
            'region': regions,
            'status': statuses,
            'distanceCategory': applied_distance,
            'feeMax': fee_max,
            'monthFrom': month_from,
            'monthTo': month_to,
            'name': keyword,
        }
        response_data['applied'] = applied

        if raw_query:
            track('race_search_nl', request, {
                k: v for k, v in applied.items() if v
            })

        return Response(response_data)


class RaceDetailView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def get(self, request: Request, slug: str) -> Response:
        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        # SvelteKit can fetch the detail as GET while serving a HEAD request.
        # This hint only affects analytics, never the public response.
        if (request.method == 'GET' and request.headers.get('X-Forwarded-Method', '').upper() != 'HEAD'
                and not is_bot_request(request)):
            Race.objects.filter(pk=race.pk).update(view_count=F('view_count') + 1)
            track('race_view', request, {
                'slug': race.slug,
                'sport': race.sport,
                'region': race.region,
            }, item_id=str(race.id), item_type='race')

        canonical = preferred_slug(race)
        intro = None if canonical else introduction(race)
        # Only listed pages are judged. The others already carry their own signals.
        excluded = not canonical and has_public_schedule(race) and google_excluded([race])
        next_edition, nearby = race_options(race)
        alert = RaceEditionAlert.objects.filter(
            race=race, user=request.user,
        ).first() if request.user.is_authenticated else None
        shown = [r.pk for r in nearby]
        if next_edition:
            shown.append(next_edition.pk)
        related_race_slots = related_recommendations(race, shown=shown)

        # Related posts
        comment_count_sq, like_count_sq = post_count_subqueries()
        related_posts = Post.objects.filter(
            races=race
        ).annotate(
            _comment_count=comment_count_sq,
            _like_count=like_count_sq,
        ).order_by('-created_at')[:5]

        # Reviews
        reviews = Review.objects.filter(race=race).select_related(
            'user__profile',
        ).order_by('-created_at')
        review_stats = reviews.aggregate(
            count=Count('id'),
            average=Avg('rating'),
            average_operation_satisfaction=Avg('operation_satisfaction'),
        )

        # Difficulty distribution
        difficulty_dist = {}
        for entry in reviews.exclude(course_difficulty__isnull=True).values('course_difficulty').annotate(cnt=Count('id')):
            difficulty_dist[entry['course_difficulty']] = entry['cnt']

        # New reviews are member-owned. Anonymous visitors have not reviewed;
        # legacy IP-only rows cannot be safely attributed to an account.
        ip_hash = hash_ip(request)
        has_reviewed = bool(
            request.user
            and request.user.is_authenticated
            and Review.objects.filter(race=race, user=request.user).exists()
        )

        # 공감 수는 별도 쿼리셋에 붙인다 — 위 aggregate/분포 집계에 조인이 끼면 값이 틀어진다.
        review_list = reviews.annotate(_like_count=Count('likes'), _public_seconds=_public_review_time())

        # 이 IP 가 공감한 리뷰 (리뷰당 쿼리 대신 한 번에)
        liked_review_ids = set(
            ReviewLike.objects
            .filter(review__race=race, ip_hash=ip_hash)
            .values_list('review_id', flat=True)
        )

        # Season records (공개 완주 기록 + 내 기록)
        season_records = self._season_records(race, request)

        related_race_ids = [race.id]
        for slot in related_race_slots:
            related_race_ids.extend(r.id for r in slot['races'])
        favorite_ids = _favorite_race_ids(request, related_race_ids)
        ctx = {'favorite_race_ids': favorite_ids}

        return Response({
            'race': RaceSerializer(race, context=ctx).data,
            'timelineEvents': published(race),
            **({'canonicalSlug': canonical} if canonical else {}),
            **({'intro': intro} if intro else {}),
            **({'googleNoindex': True} if excluded else {}),
            'nextEdition': RecommendationPreviewSerializer(next_edition).data if next_edition else None,
            'editionAlertSubscribed': bool(alert and not alert.sent_at),
            'editionAlertAvailable': not next_edition and not alert and edition_alert_eligible(race),
            'nearbyRaces': RecommendationPreviewSerializer(nearby, many=True).data,
            'pastRaces': PastRaceSerializer(past_races(race), many=True).data,
            'relatedRaces': [
                {
                    'label': slot['label'],
                    'races': RaceSerializer(slot['races'], many=True, context=ctx).data,
                }
                for slot in related_race_slots
            ],
            'relatedPosts': PostListSerializer(
                related_posts, many=True,
                context={'include_tagged_races': True},
            ).data,
            'reviews': ReviewSerializer(
                review_list, many=True,
                context={'liked_review_ids': liked_review_ids},
            ).data,
            'reviewStats': {
                'count': review_stats['count'] or 0,
                'average': round(review_stats['average'] or 0, 1),
                'averageOperationSatisfaction': round(review_stats['average_operation_satisfaction'] or 0, 1),
                'difficultyDistribution': difficulty_dist,
            },
            'hasReviewed': has_reviewed,
            'seasonRecords': season_records,
        })

    def _season_records(self, race: Race, request: Request) -> list[dict[str, Any]]:
        """이 대회의 공개 완주 기록 목록. 로그인 사용자의 기록은 비공개여도 me로 포함."""
        from accounts.models import RaceRecord

        user = request.user if request.user.is_authenticated else None
        records = RaceRecord.objects.filter(race=race).select_related('user__profile')
        out: list[dict[str, Any]] = []
        for rec in records:
            is_me = user is not None and rec.user_id == user.id
            if not rec.is_public and not is_me:
                continue
            total = rec.duration_seconds or 0
            hours, rem = divmod(total, 3600)
            minutes, seconds = divmod(rem, 60)
            time = f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'
            pace = finish_metric(race, rec)
            try:
                nickname = rec.user.profile.nickname or ''
            except ObjectDoesNotExist:
                nickname = ''
            out.append({
                'id': rec.pk,
                'isMergeHistory': rec.merge_source_race_id is not None,
                'nickname': nickname or '러너',
                'courseCode': rec.course_code,
                'courseLabel': rec.distance,
                'time': time,
                'pace': pace,
                # DATE는 대회일이 아니라 이 화면에 기록을 남긴 날짜다.
                # record_date는 참가자가 입력한 실제 대회일이므로 여기에는 쓰지 않는다.
                'date': timezone.localdate(rec.created_at).isoformat(),
                'durationSeconds': total,
                'me': is_me,
            })
        out.sort(key=lambda r: r['durationSeconds'])
        return out


def _calendar_entries(races: Iterable[Race]) -> list[Race]:
    # Preserve reviewed rows in search and personal records. A disputed year
    # cannot safely be assigned to either edition on a calendar.
    return [
        race for race in races
        if not (race.schedule_under_review and title_year_mismatch(race.title, race.race_date))
    ]


def _public_months(year: int) -> list[str]:
    """Share validated month links across monthly and annual views, independent of user filters."""
    key = listing_key(f'public_months_{year}')
    result: list[str] | None = cache.get(key)
    if result is None:
        candidates = public_races().filter(
            race_date__range=(date(max(1000, year - 1), 1, 1), date(min(9999, year + 1), 12, 31)),
            schedule_under_review=False,
        ).order_by().only(
            'slug', 'title', 'race_date', 'race_end_date', 'registration_start', 'registration_end', 'registration_end_time', 'organizer_review',
            'schedule_under_review',
        )
        months: set[str] = set()
        for race in candidates.iterator():
            month = race.race_date.isoformat()[:7]
            if month not in months and has_public_schedule(race):
                months.add(month)
        result = sorted(months)
        cache.set(key, result, 300)
    return result


class RaceYearlyView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]
    CACHE_TTL = 300  # 5 minutes

    @staticmethod
    def _cache_key(year: int) -> str:
        return listing_key(f'races_yearly_status_v6_{year}')

    def get(self, request: Request, year: int) -> Response:
        year = int(year)
        if not 1000 <= year <= 9999:
            raise NotFound('유효하지 않은 연도입니다.')
        cache_key = self._cache_key(year)

        cached = cache.get(cache_key)
        if cached:
            data = copy.deepcopy(cached)
            for races_in_month in (data.get('races') or {}).values():
                _inject_is_favorited(request, races_in_month)
            return Response(data)

        races = _calendar_entries(public_races().filter(
            race_date__gte=date(year, 1, 1),
            race_date__lte=date(year, 12, 31),
        ).order_by('race_date'))

        serialized = RaceListSerializer(races, many=True).data

        grouped = defaultdict(list)
        for race, race_data in zip(races, serialized):
            month = str(race.race_date.month)
            grouped[month].append(race_data)

        data = {
            'races': dict(grouped),
            'year': year,
            'publicMonths': _public_months(year),
            'totalCount': len(races),
        }
        cache.set(cache_key, data, self.CACHE_TTL)

        response_data = copy.deepcopy(data)
        for races_in_month in response_data['races'].values():
            _inject_is_favorited(request, races_in_month)
        return Response(response_data)


class RaceCalendarView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]
    CACHE_TTL = 300  # 5 minutes

    @staticmethod
    def _cache_key(year: int, month: int, sport: list[str], region: list[str], min_month: date, max_month: date) -> str:
        # 필터 조합마다 별도 키. 쿼리 파라미터 순서가 달라도 같은 키가 되도록 정렬.
        return listing_key('races_calendar_status_v7_{}_{}_{}_{}_{}_{}'.format(
            year,
            month,
            ','.join(sorted(sport)),
            ','.join(sorted(region)),
            min_month.isoformat(),
            max_month.isoformat(),
        ))

    @staticmethod
    def _query_month(request: Request) -> tuple[int, int, date, date]:
        today = timezone.localdate()
        raw_year = request.query_params.get('year')
        raw_month = request.query_params.get('month')

        # 링크와 canonical 이 만드는 형태만 허용한다. 이를 벗어난 값(02026, 09,
        # 2026foo 등)은 같은 달을 가리키는 중복 URL이나 서버 오류를 만들지 않고 404다.
        if raw_year is not None and not re.fullmatch(r'[1-9]\d{3}', raw_year):
            raise NotFound('유효하지 않은 연도입니다.')
        if raw_month is not None and not re.fullmatch(r'(?:[1-9]|1[0-2])', raw_month):
            raise NotFound('유효하지 않은 월입니다.')

        year = int(raw_year) if raw_year is not None else today.year
        month = int(raw_month) if raw_month is not None else today.month
        return year, month, date(year, month, 1), date(today.year, today.month, 1)

    @staticmethod
    def _adjacent_month(year: int, month: int, offset: int) -> dict[str, int]:
        month_index = year * 12 + month - 1 + offset
        return {
            'year': month_index // 12,
            'month': month_index % 12 + 1,
        }

    def get(self, request: Request) -> Response:
        year, month, requested_month, current_month = self._query_month(request)
        sport = request.query_params.getlist('sport')
        region = request.query_params.getlist('region')

        bounds = Race.objects.aggregate(
            min_date=Min('race_date'),
            max_date=Max('race_date'),
        )
        min_date = bounds['min_date']
        max_date = bounds['max_date']

        if min_date is None or max_date is None:
            # 새 서비스/빈 테스트 DB에서도 현재 달 진입점은 유지하되, 탐색 링크를 만들지
            # 않는다. 현재 달 외의 모든 URL은 실제 콘텐츠가 없으므로 404다.
            min_month = max_month = current_month
            if requested_month != current_month:
                raise NotFound('해당 월에 등록된 대회가 없습니다.')
        else:
            # /와 /calendar의 기본 진입점은 언제나 현재 달이다. 데이터가 전부
            # 과거 또는 미래에만 있어도 기본 화면이 404가 되지 않도록 실제
            # 데이터 범위에 현재 달을 포함한다. 범위 밖 URL은 계속 404다.
            min_month = min(date(min_date.year, min_date.month, 1), current_month)
            max_month = max(date(max_date.year, max_date.month, 1), current_month)
            if requested_month < min_month or requested_month > max_month:
                raise NotFound('대회 일정 범위를 벗어난 월입니다.')

        # 캐시 페이로드는 사용자 무관하게 만들고 즐겨찾기만 요청마다 덮어쓴다
        # (RaceYearlyView 와 같은 방식).
        cache_key = self._cache_key(
            year, month, sport, region, min_month, max_month,
        )
        cached = cache.get(cache_key)
        if cached:
            data = copy.deepcopy(cached)
            for races_on_day in (data.get('racesGrouped') or {}).values():
                _inject_is_favorited(request, races_on_day)
            return Response(data)

        import calendar
        _, last_day = calendar.monthrange(year, month)
        start_date = f'{year}-{month:02d}-01'
        end_date = f'{year}-{month:02d}-{last_day}'

        qs = public_races().filter(
            race_date__gte=start_date,
            race_date__lte=end_date,
        ).order_by('race_date')

        if sport:
            qs = qs.by_sport(sport)
        if region:
            qs = qs.by_region(region)

        races = _calendar_entries(qs)
        # Favorites are injected after caching. Course matches are the same for all visitors.
        serialized = RaceSerializer(races, many=True, context={'calendar_filters': True}).data

        grouped = defaultdict(list)
        for race, race_data in zip(races, serialized):
            date_key = race.race_date.strftime('%Y-%m-%d')
            grouped[date_key].append(race_data)

        regions = _listed_regions()

        # DB에 실제로 존재하는 전체 대회 월 범위를 넘어서는 링크는 만들지 않는다.
        # 범위 내부의 빈 달은 이동 흐름을 유지하기 위해 인접 월 링크를 제공한다.
        prev_month = (
            self._adjacent_month(year, month, -1)
            if requested_month > min_month
            else None
        )
        next_month = (
            self._adjacent_month(year, month, 1)
            if requested_month < max_month
            else None
        )

        data = {
            'year': year,
            'month': month,
            'startOfMonth': start_date,
            'racesGrouped': dict(grouped),
            'publicMonths': _public_months(year),
            'previousMonth': prev_month,
            'nextMonth': next_month,
            'sport': sport,
            'region': region,
            'sports': SPORTS,
            'regions': regions,
            'filters': _race_filters(regions),
        }
        cache.set(cache_key, data, self.CACHE_TTL)

        response_data = copy.deepcopy(data)
        for races_on_day in response_data['racesGrouped'].values():
            _inject_is_favorited(request, races_on_day)
        return Response(response_data)


class RaceSportsView(APIView):
    def get(self, request: Request) -> Response:
        return Response(SPORTS)


class RaceRegionsView(APIView):
    def get(self, request: Request) -> Response:
        return Response(REGIONS)


class ReviewCreateView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, slug: str) -> Response:
        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        # permission_classes=[IsAuthenticated] 가 이미 인증을 보장하므로 좁혀서 사용
        user = cast(User, request.user)

        if not finish_allowed(race):
            return Response(
                {'errors': {'review': ['일정이 확인되고 대회가 끝난 뒤에 리뷰를 작성할 수 있습니다.']}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        profile = getattr(user, 'profile', None)
        if not profile or not profile.email_verified or not user.email:
            return Response(
                {'errors': {'review': ['이메일 인증을 완료한 회원만 리뷰를 작성할 수 있습니다.']}},
                status=status.HTTP_403_FORBIDDEN,
            )

        ip_hash = hash_ip(request)

        # Check duplicate
        if Review.objects.filter(race=race, user=user).exists():
            return Response(
                {'errors': {'review': ['이미 이 대회에 리뷰를 작성하셨습니다.']}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = ReviewCreateSerializer(
            data=request.data,
            context={'race': race, 'user': request.user},
        )
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # Only valid attempts consume the shared-IP rate limit. Otherwise a
        # member correcting required result fields could lock themselves out.
        allowed, _ = check_rate_limit(ip_hash, 'review', 3, 3600)
        if not allowed:
            return Response(
                {'errors': {'review': ['리뷰 작성 제한에 도달했습니다. 잠시 후 다시 시도해주세요.']}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        data = serializer.validated_data
        result_data = data['race_record']
        hours, remainder = divmod(result_data['duration_seconds'], 3600)
        minutes, seconds = divmod(remainder, 60)
        completion_time = f'{hours}:{minutes:02d}:{seconds:02d}'

        try:
            with transaction.atomic():
                # Create the review first. Its database uniqueness constraint is
                # the final guard against concurrent submissions and prevents a
                # losing request from changing the user's existing race record.
                review = Review.objects.create(
                    race=race,
                    user=user,
                    nickname=profile.nickname or None,
                    rating=data['rating'],
                    comment=data['comment'],
                    completion_time=completion_time,
                    course_difficulty=data.get('course_difficulty') or None,
                    operation_satisfaction=data.get('operation_satisfaction'),
                    recommendation_tags=data.get('recommendation_tags') or None,
                    ip_hash=ip_hash,
                )
                race_record = upsert_linked_race_record(
                    user=user,
                    race=race,
                    result_data=result_data,
                )
        except IntegrityError:
            # The optimistic duplicate check above can race. Query after the
            # atomic block has rolled back so that loser requests get the same
            # stable API response instead of a database error/500.
            if Review.objects.filter(race=race, user=user).exists():
                return Response(
                    {'errors': {'review': ['이미 이 대회에 리뷰를 작성하셨습니다.']}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            raise

        track('review_submit', request, {
            'sport': race.sport,
            'rating': review.rating,
        }, item_id=str(race.id), item_type='race')

        return Response({
            'success': True,
            'message': '리뷰와 참가 기록이 등록되었습니다.',
            'review': ReviewSerializer(review, context={'liked_review_ids': set(), 'public_seconds': race_record.duration_seconds}).data,
            'race_record': RaceRecordSerializer(race_record).data,
        }, status=status.HTTP_201_CREATED)


class ReviewLikeToggleView(APIView):
    """POST /api/v1/races/<slug>/reviews/<review_id>/like/ — 리뷰 공감 토글.

    게시글 추천(PostLikeToggleView)과 동일하게 로그인 없이 IP 해시로 1인 1회.
    """

    def post(self, request: Request, slug: str, review_id: int) -> Response:
        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        review = Review.objects.filter(race=race, pk=review_id).first()
        if review is None:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        ip_hash = hash_ip(request)

        existing = ReviewLike.objects.filter(review=review, ip_hash=ip_hash).first()
        if existing:
            # 공감 취소 — 제한 없음
            existing.delete()
            return Response({
                'success': True,
                'liked': False,
                'likeCount': ReviewLike.objects.filter(review=review).count(),
            })

        # 공감 — 시간당 30회
        allowed, _ = check_rate_limit(ip_hash, 'review_like', 30, 3600)
        if not allowed:
            return Response({
                'success': False,
                'message': '공감 횟수 제한에 도달했습니다. 잠시 후 다시 시도해주세요.',
            }, status=status.HTTP_429_TOO_MANY_REQUESTS)

        ReviewLike.objects.get_or_create(review=review, ip_hash=ip_hash)
        return Response({
            'success': True,
            'liked': True,
            'likeCount': ReviewLike.objects.filter(review=review).count(),
        })


class RaceFavoritePreviewView(APIView):
    """Refresh browser bookmarks without counting them as detail visits."""

    authentication_classes = [JWTAuthentication]
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        serializer = RaceFavoriteIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data['ids']
        resolved = resolve_race_ids(ids)
        races = {race.pk: race for race in resolved.values()}
        context = {'favorite_race_ids': _favorite_race_ids(request, races)}
        return Response({
            'results': RaceSerializer(list(races.values()), many=True, context=context).data,
            'aliases': {str(pk): race.pk for pk, race in resolved.items() if pk != race.pk},
            'missing': [pk for pk in ids if pk not in resolved],
        })


def _restore_saved_plans(user: User, ids: Iterable[int]) -> None:
    now = timezone.now()
    RaceParticipation.objects.filter(
        user=user, race_id__in=ids, status=RaceParticipation.STATUS_ARCHIVED,
    ).update(status=RaceParticipation.STATUS_MAYBE, created_at=now, updated_at=now)


class RaceFavoriteImportView(APIView):
    """Add bookmarks to this account. Acknowledgements use the browser's IDs."""

    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = RaceFavoriteIdsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ids = serializer.validated_data['ids']
        # Another tab can switch the JWT cookie after the user opens the preview.
        user = cast(User, request.user)
        account_id = request.data.get('account_id') if isinstance(request.data, dict) else None
        if type(account_id) is not int or not 1 <= account_id <= 2**63 - 1:
            return Response({'errors': {'account_id': ['로그인한 계정을 확인해 주세요.']}},
                            status=status.HTTP_400_BAD_REQUEST)
        if account_id != user.pk:
            return Response({'detail': '로그인한 계정이 바뀌었습니다. 새로고침해 주세요.'},
                            status=status.HTTP_409_CONFLICT)
        with transaction.atomic():
            resolved = resolve_race_ids(ids, for_update=True)
            RaceFavorite.objects.bulk_create([
                RaceFavorite(user=user, race_id=pk)
                for pk in sorted({race.pk for race in resolved.values()})
            ], ignore_conflicts=True)
            _restore_saved_plans(user, {race.pk for race in resolved.values()})
        return Response({
            'saved': list(resolved),
            'missing': [pk for pk in ids if pk not in resolved],
        })


class _AuthenticatedRaceView(APIView):
    authentication_classes = [JWTAuthentication]
    permission_classes = [IsAuthenticated]

    def _get_race(self, slug: str) -> Race:
        try:
            return resolve_race(slug)
        except Race.DoesNotExist:
            raise NotFound('Not found.') from None


class RaceEditionAlertView(_AuthenticatedRaceView):
    def delete(self, request: Request, slug: str) -> Response:
        RaceEditionAlert.objects.filter(
            user=cast(User, request.user), race=self._get_race(slug), sent_at__isnull=True,
        ).delete()
        return Response({'subscribed': False})

    def put(self, request: Request, slug: str) -> Response:
        user = cast(User, request.user)
        if not UserProfile.email_recipients().filter(user=user).exists():
            return Response({'detail': '이메일 인증과 전체 이메일 수신 동의가 필요합니다.'}, status=403)
        race = self._get_race(slug)
        if not edition_alert_eligible(race) or next_edition(race):
            return Response({'detail': '대회 일정이 변경되었습니다. 새로고침 후 확인해 주세요.'}, status=409)
        alert, _ = RaceEditionAlert.objects.get_or_create(user=user, race=race)
        if alert.sent_at:
            return Response({'detail': '이미 다음 회차 알림을 보내드린 대회입니다.'}, status=409)
        return Response({'subscribed': True})


class RaceFavoriteToggleView(_AuthenticatedRaceView):
    """PUT saves a favorite idempotently. POST retains the existing toggle behavior."""

    @transaction.atomic
    def put(self, request: Request, slug: str) -> Response:
        race = self._get_race(slug)
        user = cast(User, request.user)
        RaceFavorite.objects.get_or_create(user=user, race=race)
        _restore_saved_plans(user, [race.pk])
        return Response({'success': True, 'favorited': True})

    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        race = self._get_race(slug)
        user = cast(User, request.user)
        existing = RaceFavorite.objects.filter(user=user, race=race).first()
        if existing:
            existing.delete()
            # A tentative plan is the timeline representation of a saved race.
            # A confirmed entry and any finish remain independently owned.
            plan = RaceParticipation.objects.select_for_update().filter(
                user=user, race=race, status=RaceParticipation.STATUS_MAYBE,
            ).first()
            if plan and (plan.note or plan.planned_codes or plan.main_goal):
                plan.status = RaceParticipation.STATUS_ARCHIVED
                plan.save(update_fields=['status', 'updated_at'])
            elif plan:
                plan.delete()
            return Response({'success': True, 'favorited': False})

        RaceFavorite.objects.get_or_create(user=user, race=race)
        _restore_saved_plans(user, [race.pk])
        return Response({'success': True, 'favorited': True})


class SitemapView(APIView):
    def get(self, request: Request) -> Response:
        from .detail_revisions import DETAIL_PUBLISHED, published_detail
        from .edition_guides import guide_last_modified

        candidates = public_races().order_by('-updated_at').only(
            'slug', 'title', 'updated_at', 'race_date', 'race_end_date',
            'registration_start', 'registration_end', 'registration_end_time', 'organizer_review', 'schedule_under_review',
        )
        races = []
        populated = set()
        calendar_lastmod: dict[str, date] = {}
        zone = timezone.get_default_timezone()
        now = timezone.localdate(timezone=zone)
        listed = [race for race in candidates.iterator() if has_public_schedule(race)]
        excluded = google_excluded(listed)
        for race in listed:
            item: dict[str, Any] = {'slug': race.slug, 'updatedAt': race.updated_at}
            modified = timezone.localdate(race.updated_at, zone)
            revision = guide_last_modified(race)
            if revision and revision > modified:
                # Preserve the database timestamp for existing API clients.
                modified = revision
                item['lastmod'] = revision.isoformat()
            # Detail-only releases do not change the month or year listings.
            if modified < DETAIL_PUBLISHED <= now and published_detail(race.pk, race.race_date):
                item['lastmod'] = DETAIL_PUBLISHED.isoformat()
            if race.pk not in excluded:
                races.append(item)
            day = race.race_date
            populated.add((day.year, day.month))
            # A listed year includes months outside the rolling calendar window.
            for period in (str(day.year), day.isoformat()[:7]):
                calendar_lastmod[period] = max(calendar_lastmod.get(period, modified), modified)

        posts = Post.objects.order_by('-updated_at').values('id', 'updated_at')
        notices = Notice.objects.filter(published_at__lte=timezone.now()).order_by('-updated_at').values(
            'id', 'slug', 'updated_at',
        )

        # 달력과 연간 일정은 유효한 대회가 있는 달 중 현재 기준 ±12개월만 제출한다.
        calendar_months = [
            {'year': y, 'month': m} for y, m in sorted(populated)
            if abs((y - now.year) * 12 + m - now.month) <= 12
        ]

        return Response({
            'races': races,
            'posts': [
                {'id': p['id'], 'updatedAt': p['updated_at']}
                for p in posts
            ],
            'notices': [
                {
                    'id': n['id'],
                    'slug': n['slug'],
                    'updatedAt': n['updated_at'],
                }
                for n in notices
            ],
            'calendarMonths': calendar_months,
            'calendarLastmod': {key: value.isoformat() for key, value in calendar_lastmod.items()},
        })


class DeviceTokenCreateView(APIView):
    def post(self, request: Request) -> Response:
        serializer = DeviceTokenCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data
        device, created = DeviceToken.objects.update_or_create(
            token=data['token'],
            defaults={
                'platform': data['platform'],
                'subscribed_sports': data.get('subscribed_sports'),
                'subscribed_regions': data.get('subscribed_regions'),
            },
        )

        return Response({
            'message': '푸시 토큰이 등록되었습니다.',
            'device_token': DeviceTokenSerializer(device).data,
        }, status=status.HTTP_201_CREATED)


class DeviceTokenUpdateView(APIView):
    def put(self, request: Request) -> Response:
        serializer = DeviceTokenUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data
        try:
            device = DeviceToken.objects.get(token=data['token'])
        except DeviceToken.DoesNotExist:
            return Response(
                {'message': '등록된 토큰을 찾을 수 없습니다.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        if 'subscribed_sports' in data:
            device.subscribed_sports = data['subscribed_sports']
        if 'subscribed_regions' in data:
            device.subscribed_regions = data['subscribed_regions']
        device.save()

        return Response({
            'message': '구독 설정이 업데이트되었습니다.',
            'device_token': DeviceTokenSerializer(device).data,
        })


class DeviceTokenDeleteView(APIView):
    def delete(self, request: Request) -> Response:
        token = cast(dict[str, Any], request.data).get('token')
        if not token:
            return Response(
                {'message': '토큰이 필요합니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            device = DeviceToken.objects.get(token=token)
        except DeviceToken.DoesNotExist:
            return Response(
                {'message': '등록된 토큰을 찾을 수 없습니다.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        device.delete()
        return Response({'message': '푸시 토큰이 삭제되었습니다.'})


class RaceImageUploadView(APIView):
    def post(self, request: Request, slug: str) -> Response:
        # Bearer token auth
        auth_header = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth_header.startswith('Bearer '):
            return Response(
                {'message': 'Invalid API key.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        token = auth_header[7:]
        if token != settings.CRAWLER_API_KEY:
            return Response(
                {'message': 'Invalid API key.'},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        image_type = cast(dict[str, Any], request.data).get('type')
        if image_type not in ('main', 'course', 'giveaway'):
            return Response(
                {'errors': {'type': ['type must be main, course, or giveaway']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        images = request.FILES.getlist('images')
        if not images or len(images) > 10:
            return Response(
                {'errors': {'images': ['1~10개의 이미지를 업로드해주세요.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # Save images
        dir_map = {'main': 'races', 'course': 'races/courses', 'giveaway': 'races/giveaways'}
        save_dir = os.path.join(str(settings.MEDIA_ROOT), dir_map[image_type])
        os.makedirs(save_dir, exist_ok=True)

        stored_paths = []
        urls = []
        timestamp = timezone.now().strftime('%Y%m%d_%H%M%S')

        for i, img in enumerate(images):
            ext = os.path.splitext(img.name or '')[1] or '.jpg'
            filename = f'{race.id}_{timestamp}_{i}{ext}'
            filepath = os.path.join(save_dir, filename)
            with open(filepath, 'wb') as f:
                for chunk in img.chunks():
                    f.write(chunk)

            rel_path = f'{dir_map[image_type]}/{filename}'
            stored_paths.append(rel_path)
            urls.append(f'{settings.STORAGE_URL}{rel_path}')

            # Convert to WebP + thumbnail
            from races.image_utils import process_image
            process_image(rel_path)

        # Create pending change for admin review
        import json
        if image_type == 'main' and stored_paths:
            RacePendingChange.objects.create(
                race=race,
                field_name='image_path',
                old_value=race.image_path,
                new_value=stored_paths[0],
                source='crawler',
                status='pending',
            )
        elif image_type == 'course':
            existing = race.course_image_uploads or []
            new_val = existing + stored_paths
            RacePendingChange.objects.create(
                race=race,
                field_name='course_image_uploads',
                old_value=json.dumps(existing),
                new_value=json.dumps(new_val),
                source='crawler',
                status='pending',
            )
        elif image_type == 'giveaway':
            existing = race.giveaway_image_uploads or []
            new_val = existing + stored_paths
            RacePendingChange.objects.create(
                race=race,
                field_name='giveaway_image_uploads',
                old_value=json.dumps(existing),
                new_value=json.dumps(new_val),
                source='crawler',
                status='pending',
            )

        return Response({
            'message': 'Images uploaded and pending review.',
            'race_id': race.id,
            'race_title': race.title,
            'type': image_type,
            'stored_paths': stored_paths,
            'urls': urls,
        }, status=status.HTTP_201_CREATED)
