import re
from typing import Any, NotRequired, TypedDict, cast

from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone
from rest_framework import serializers

from accounts.models import RaceRecord
from accounts.courses import course_rows, finish_metric
from accounts.serializers import RaceResultInputSerializer

from .models import DeviceToken, Race, RaceParticipation, Review, schedule_errors
from .edition_guides import apply_edition_guide, public_distances
from .publication import public_course_rows, review_public_copy
from .services.enrichment import confirmed_fields, hide_disputed_fees
from .status import CANCELLATION_ONLY, PLACEHOLDER_PHONE


class ReviewCreateData(TypedDict):
    rating: int
    comment: str
    nickname: NotRequired[str | None]
    completion_time: NotRequired[str | None]
    course_difficulty: NotRequired[str | None]
    operation_satisfaction: NotRequired[int | None]
    recommendation_tags: NotRequired[list[str] | None]


class DeviceTokenCreateData(TypedDict):
    token: str
    platform: str
    subscribed_sports: NotRequired[list[str] | None]
    subscribed_regions: NotRequired[list[str] | None]


class DeviceTokenUpdateData(TypedDict):
    token: str
    subscribed_sports: NotRequired[list[str] | None]
    subscribed_regions: NotRequired[list[str] | None]


class RaceParticipationWriteData(TypedDict):
    status: NotRequired[str]
    planned_codes: NotRequired[list[str]]
    main_goal: NotRequired[bool]
    note: NotRequired[str]


class RaceFavoriteIdsSerializer(serializers.Serializer[dict[str, list[int]]]):
    # IntegerField also accepts numeric strings and floats. Only JSON integers
    # are valid identifiers for locally saved races.
    ids = serializers.JSONField()

    def validate_ids(self, value: Any) -> list[int]:
        if not isinstance(value, list) or not 1 <= len(value) <= 50:
            raise serializers.ValidationError('대회 ID를 1개에서 50개까지 보내 주세요.')
        if any(type(pk) is not int or not 1 <= pk <= 2**63 - 1 for pk in value):
            raise serializers.ValidationError('대회 ID는 양의 정수여야 합니다.')
        return list(dict.fromkeys(value))


class PublicRaceSerializer(serializers.ModelSerializer[Race]):
    """Read-only display repairs. Never feed an inferred name into admin edits."""

    def to_representation(self, instance: Race) -> dict[str, Any]:
        data = super().to_representation(instance)
        if self.context.get('admin'):
            return data
        if self.context.get('calendar_filters'):
            data['distance_category_values'] = list(dict.fromkeys(instance.matching_distance_categories()))
        if isinstance(data.get('distances'), list):
            data['distances'] = public_course_rows(course_rows(public_distances(instance)))
        review_public_copy(data)
        if CANCELLATION_ONLY.fullmatch(instance.title):
            hint = instance.slug.replace('-', ' ').strip()
            if (re.search(r'[가-힣a-zA-Z]', hint)
                    and not re.fullmatch(r'race(?: \d+)*', hint, re.I)
                    and not CANCELLATION_ONLY.fullmatch(re.sub(r' \d+$', '', hint))):
                data.update(title=hint, title_from_slug=True)
            else:
                data['title'] = '대회명 확인 중'
        if 'status' not in data:
            return data
        invalid = schedule_errors(instance.race_date, instance.race_end_date,
                                  instance.registration_start, instance.registration_end)
        if invalid:
            for field in ('registration_start', 'registration_end', 'registration_phases', 'days_until_registration_end'):
                if field in data:
                    data[field] = None
            if 'is_registration_open' in data:
                data['is_registration_open'] = False
            if data['status'] != 'cancelled':
                if data['status'] != 'finished':
                    data['status'] = 'upcoming'
                if 'status_label' in data:
                    data['status_label'] = '일정 확인 중'
                if 'is_verified' in data:
                    data['is_verified'] = False
        period_review = 'period_race' in (instance.organizer_review or {})
        evidence_hold = instance.organizer_event_review
        if (instance.schedule_under_review or invalid or evidence_hold) and data['status'] != 'cancelled':
            data['schedule_under_review'] = True
            if evidence_hold and data['status'] != 'finished':
                data.update(status='upcoming', status_label='일정 확인 중', is_registration_open=False)
            if not evidence_hold and not invalid and 'course_image_srcs' in data and (confirmed := confirmed_fields(instance)):
                if confirmed.get('courses'):
                    confirmed['courses'] = public_course_rows(confirmed['courses'])
                data['official_confirmation'] = confirmed
        if data['status'] == 'cancelled':
            for field in ('location', 'address', 'organizer', 'organizer_contact'):
                if CANCELLATION_ONLY.fullmatch(data.get(field) or ''):
                    data[field] = '' if field == 'location' else None
        apply_edition_guide(instance, data)
        if period_review:
            for field in ('race_end_date', 'distances', 'entry_fee', 'start_time', 'registration_start',
                          'registration_end', 'registration_end_time', 'registration_phases',
                          'days_until_registration_end', 'distance_category_values'):
                if field in data:
                    data[field] = None
        elif 'course_image_srcs' in data and instance.period_race:
            data['period_race'] = instance.period_race
        review = instance.organizer_review or {}
        for name in ('start_time', 'gathering_time'):
            if name in review:
                data[name] = None
                data[name + '_review'] = True
        if instance.registration_review:
            data.update(registration_review=True, registration_start=None, registration_phases=None,
                        registration_end=None, registration_end_time=None,
                        days_until_registration_end=None, is_registration_open=False)
            if data['status'] not in {'finished','cancelled'}:
                data.update(status='upcoming', status_label='접수 확인 필요')
        if 'distances' in data:
            hide_disputed_fees(instance, data)
        if PLACEHOLDER_PHONE.fullmatch((data.get('organizer_contact') or '').strip()):
            data['organizer_contact'] = None
        return data


class RaceSerializer(PublicRaceSerializer):
    sport_label = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    status_label = serializers.SerializerMethodField()
    image_src = serializers.SerializerMethodField()
    image_src_thumb = serializers.SerializerMethodField()
    course_image_srcs = serializers.SerializerMethodField()
    giveaway_image_srcs = serializers.SerializerMethodField()
    days_until_race = serializers.SerializerMethodField()
    days_until_registration_end = serializers.SerializerMethodField()
    is_registration_open = serializers.SerializerMethodField()
    is_verified = serializers.SerializerMethodField()
    verified_at = serializers.DateTimeField(read_only=True)
    url = serializers.SerializerMethodField()
    entry_fee = serializers.SerializerMethodField()
    is_favorited = serializers.SerializerMethodField()

    class Meta:
        model = Race
        fields = [
            'id', 'slug', 'title', 'edition', 'sport', 'sport_label',
            'race_date', 'race_end_date', 'start_time', 'registration_end_time', 'gathering_time', 'registration_status_checked_at', 'organizer_notices',
            'location', 'address', 'latitude', 'longitude', 'region',
            'distances',
            'registration_start', 'registration_end', 'registration_phases',
            'entry_fee',
            'official_url', 'source', 'source_url',
            'status', 'status_label',
            'description', 'organizer', 'organizer_contact', 'organizer_email',
            'image_src', 'image_src_thumb', 'giveaways', 'course_image_srcs', 'giveaway_image_srcs',
            'view_count', 'days_until_race', 'days_until_registration_end',
            'is_registration_open', 'is_verified', 'verified_at',
            'recap_url', 'ai_summary', 'url',
            'is_favorited',
            'weather_forecast',
            'course_surface', 'course_difficulty', 'aid_stations',
            'timing_method', 'parking',
            'created_at', 'updated_at',
        ]

    def get_sport_label(self, obj: Race) -> str:
        label: str = obj.sport_label
        return label

    def get_status(self, obj: Race) -> str:
        value: str = obj.computed_status
        return value

    def get_status_label(self, obj: Race) -> str:
        label: str = obj.status_label
        return label

    def get_image_src(self, obj: Race) -> str | None:
        src: str | None = obj.image_src
        return src

    def get_image_src_thumb(self, obj: Race) -> str | None:
        src: str | None = obj.image_src_thumb
        return src

    def get_course_image_srcs(self, obj: Race) -> list[str]:
        srcs: list[str] = obj.course_image_srcs
        return srcs

    def get_giveaway_image_srcs(self, obj: Race) -> list[str]:
        srcs: list[str] = obj.giveaway_image_srcs
        return srcs

    def get_days_until_race(self, obj: Race) -> int:
        days: int = obj.days_until_race
        return days

    def get_days_until_registration_end(self, obj: Race) -> int | None:
        days: int | None = obj.days_until_registration_end
        return days

    def get_is_registration_open(self, obj: Race) -> bool:
        return bool(obj.is_registration_open)

    def get_is_verified(self, obj: Race) -> bool:
        return obj.is_verified

    def get_url(self, obj: Race) -> str:
        url: str = obj.url
        return url

    def get_entry_fee(self, obj: Race) -> list[dict[str, str]] | None:
        """Derive entry_fee from distances for backward compatibility."""
        if not obj.distances or not isinstance(obj.distances, list):
            return None
        result: list[dict[str, str]] = []
        for d in obj.distances:
            if isinstance(d, dict) and d.get('fee') is not None:
                result.append({
                    'distance': d.get('name', ''),
                    'fee': str(d['fee']),
                })
        return result or None

    def get_is_favorited(self, obj: Race) -> bool:
        favorite_ids = self.context.get('favorite_race_ids')
        if favorite_ids is None:
            return False
        return obj.id in favorite_ids


class HomeRegistrationSerializer(RaceSerializer):
    """Public, non-personalized fields for the daily registration list."""

    class Meta(RaceSerializer.Meta):
        fields = [
            'id', 'slug', 'title', 'sport', 'sport_label', 'region',
            'race_date', 'race_end_date', 'registration_start', 'registration_end',
            'status', 'status_label', 'is_registration_open', 'days_until_registration_end', 'url',
        ]


class PastRaceSerializer(PublicRaceSerializer):
    class Meta:
        model = Race
        fields = ['id', 'slug', 'title', 'race_date']


class RecommendationPreviewSerializer(RaceSerializer):
    """The home page only needs dates, course options and public listing fields."""

    class Meta(RaceSerializer.Meta):
        fields = [
            'id', 'slug', 'title', 'sport', 'sport_label', 'region', 'distances', 'race_date',
            'registration_start', 'registration_end', 'status', 'days_until_registration_end',
        ]


class RaceListSerializer(PublicRaceSerializer):
    """Slim serializer for list/card views.

    Drops heavy fields (description, ai_summary, weather_forecast,
    image/course/giveaway uploads, organizer, registration_phases, etc.)
    and avoids any filesystem-checking image properties. Keeps only what
    list pages (yearly, calendar, races list, home cards/rows) actually use.
    """

    days_until_race = serializers.SerializerMethodField()
    days_until_registration_end = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    url = serializers.SerializerMethodField()
    entry_fee = serializers.SerializerMethodField()
    is_favorited = serializers.SerializerMethodField()

    class Meta:
        model = Race
        fields = [
            'id', 'slug', 'title', 'sport',
            'race_date', 'race_end_date', 'region',
            'distances', 'entry_fee',
            'status', 'url',
            'days_until_race', 'days_until_registration_end',
            'is_favorited',
        ]

    def get_days_until_race(self, obj: Race) -> int:
        days: int = obj.days_until_race
        return days

    def get_days_until_registration_end(self, obj: Race) -> int | None:
        days: int | None = obj.days_until_registration_end
        return days

    def get_status(self, obj: Race) -> str:
        value: str = obj.computed_status
        return value

    def get_url(self, obj: Race) -> str:
        url: str = obj.url
        return url

    def get_entry_fee(self, obj: Race) -> list[dict[str, str]] | None:
        if not obj.distances or not isinstance(obj.distances, list):
            return None
        result: list[dict[str, str]] = []
        for d in obj.distances:
            if isinstance(d, dict) and d.get('fee') is not None:
                result.append({
                    'distance': d.get('name', ''),
                    'fee': str(d['fee']),
                })
        return result or None

    def get_is_favorited(self, obj: Race) -> bool:
        favorite_ids = self.context.get('favorite_race_ids')
        if favorite_ids is None:
            return False
        return obj.id in favorite_ids


class FavoriteScheduleSerializer(RaceSerializer):
    """Fields needed to find deadlines and training goals across all saved races."""

    class Meta(RaceSerializer.Meta):
        fields = [
            'id', 'slug', 'title', 'sport', 'race_date', 'race_end_date', 'status',
            'registration_start', 'registration_end', 'distances', 'days_until_race',
        ]


class TaggedRaceSerializer(PublicRaceSerializer):
    sport_label = serializers.SerializerMethodField()

    class Meta:
        model = Race
        fields = ['id', 'slug', 'title', 'sport', 'sport_label']

    def get_sport_label(self, obj: Race) -> str:
        label: str = obj.sport_label
        return label


class UpcomingRaceSerializer(PublicRaceSerializer):
    sport_label = serializers.SerializerMethodField()
    race_date = serializers.SerializerMethodField()

    class Meta:
        model = Race
        fields = ['id', 'title', 'sport', 'sport_label', 'race_date', 'schedule_under_review']

    def get_sport_label(self, obj: Race) -> str:
        label: str = obj.sport_label
        return label

    def get_race_date(self, obj: Race) -> str | None:
        if obj.race_date and not obj.schedule_under_review:
            return obj.race_date.strftime('%Y.%m.%d')
        return None


class ReviewSerializer(serializers.ModelSerializer[Review]):
    completion_time = serializers.SerializerMethodField()
    nickname = serializers.SerializerMethodField()
    created_at_formatted = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    has_liked = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = [
            'id', 'nickname', 'rating', 'comment',
            'completion_time', 'course_difficulty',
            'operation_satisfaction', 'recommendation_tags',
            'created_at', 'created_at_formatted',
            'like_count', 'has_liked',
        ]

    def get_completion_time(self, obj: Review) -> str | None:
        # Anonymous legacy reviews have no linked result. Member reviews must
        # never fall back to a snapshot after privacy changes or deletion.
        if obj.user_id is None:
            return obj.completion_time
        total = getattr(obj, '_public_seconds', self.context.get('public_seconds'))
        if not total:
            return None
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f'{hours}:{minutes:02d}:{seconds:02d}'

    def get_nickname(self, obj: Review) -> str:
        nickname: str = obj.display_nickname
        return nickname

    def get_like_count(self, obj: Review) -> int:
        annotated: Any = getattr(obj, '_like_count', None)
        if annotated is not None:
            return cast(int, annotated)
        return obj.like_count

    def get_has_liked(self, obj: Review) -> bool:
        # 목록에서는 뷰가 미리 구한 id 집합을 넘긴다 (리뷰당 쿼리 방지).
        liked_ids = self.context.get('liked_review_ids')
        if liked_ids is not None:
            return obj.id in liked_ids
        ip_hash = self.context.get('ip_hash')
        if not ip_hash:
            return False
        return obj.likes.filter(ip_hash=ip_hash).exists()

    def get_created_at_formatted(self, obj: Review) -> str:
        if obj.created_at is None:
            return ''
        # Legacy race_reviews.created_at timestamps without an offset already represent wall time.
        created = timezone.localtime(obj.created_at) if timezone.is_aware(obj.created_at) else obj.created_at
        return created.strftime('%Y.%m.%d')


class HomeActivityRaceSerializer(PublicRaceSerializer):
    """Small race reference shared by the home review and finish feeds."""

    sport_label = serializers.SerializerMethodField()

    class Meta:
        model = Race
        fields = ['id', 'slug', 'title', 'sport', 'sport_label', 'race_date']

    def get_sport_label(self, obj: Race) -> str:
        return obj.sport_label


class HomeReviewSerializer(ReviewSerializer):
    race = HomeActivityRaceSerializer(read_only=True)

    class Meta(ReviewSerializer.Meta):
        fields = [*ReviewSerializer.Meta.fields, 'race']


class HomeRaceRecordSerializer(serializers.ModelSerializer[RaceRecord]):
    """Public, catalogue-linked finish shown in the home activity board."""

    nickname = serializers.SerializerMethodField()
    sport = serializers.CharField(source='race.sport', read_only=True)
    sport_label = serializers.CharField(source='race.sport_label', read_only=True)
    course_label = serializers.CharField(source='distance', read_only=True)
    time = serializers.SerializerMethodField()
    metric_label = serializers.SerializerMethodField()
    metric_value = serializers.SerializerMethodField()
    date = serializers.SerializerMethodField()
    me = serializers.SerializerMethodField()
    race = HomeActivityRaceSerializer(read_only=True)

    class Meta:
        model = RaceRecord
        fields = [
            'id', 'nickname', 'sport', 'sport_label',
            'course_code', 'course_label', 'time', 'metric_label', 'metric_value', 'date',
            'duration_seconds', 'me', 'created_at', 'race',
        ]

    def get_nickname(self, obj: RaceRecord) -> str:
        try:
            return obj.user.profile.nickname or '러너'
        except (AttributeError, ObjectDoesNotExist):
            return '러너'

    def get_time(self, obj: RaceRecord) -> str:
        total = obj.duration_seconds or 0
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f'{hours}:{minutes:02d}:{seconds:02d}'

    def get_metric_label(self, obj: RaceRecord) -> str:
        race = cast(Race, obj.race)
        if race.sport == 'cycling':
            return '평균 속도'
        if race.sport in ('running', 'trail_running', 'swimming'):
            return '평균 페이스'
        return '평균 페이스 · 속도'

    def get_metric_value(self, obj: RaceRecord) -> str:
        return finish_metric(cast(Race, obj.race), obj) or '—'

    def get_date(self, obj: RaceRecord) -> str | None:
        return timezone.localdate(obj.created_at).isoformat() if obj.created_at else None

    def get_me(self, obj: RaceRecord) -> bool:
        request = self.context.get('request')
        user = getattr(request, 'user', None)
        return bool(user and user.is_authenticated and user.pk == obj.user_id)


class ReviewCreateSerializer(serializers.Serializer[ReviewCreateData]):
    nickname = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = serializers.CharField(min_length=5, max_length=200)
    race_record = RaceResultInputSerializer()
    course_difficulty = serializers.ChoiceField(
        choices=['easy', 'normal', 'hard'],
        required=False, allow_blank=True, allow_null=True,
    )
    operation_satisfaction = serializers.IntegerField(
        min_value=1, max_value=5, required=False, allow_null=True,
    )
    recommendation_tags = serializers.ListField(
        child=serializers.CharField(max_length=20),
        required=False, allow_null=True, max_length=10,
    )

    def validate_rating(self, value: Any) -> Any:
        if not isinstance(value, int) or value < 1:
            raise serializers.ValidationError('별점을 선택해주세요.')
        if value > 5:
            raise serializers.ValidationError('별점은 5점 이하이어야 합니다.')
        return value

    def validate_comment(self, value: Any) -> Any:
        if not value or not value.strip():
            raise serializers.ValidationError('한줄평을 입력해주세요.')
        if len(value.strip()) < 5:
            raise serializers.ValidationError('한줄평은 최소 5자 이상 입력해주세요.')
        if len(value) > 200:
            raise serializers.ValidationError('한줄평은 최대 200자까지 입력 가능합니다.')
        return value.strip()

    def validate(self, attrs: Any) -> Any:
        if attrs.get('race_record', {}).get('is_public') is not True:
            raise serializers.ValidationError({
                'race_record': ['리뷰와 완주 기록 공개에 동의해주세요.'],
            })
        return attrs

    default_error_messages = {
        'required': '이 필드는 필수입니다.',
    }


class DeviceTokenSerializer(serializers.ModelSerializer[DeviceToken]):
    class Meta:
        model = DeviceToken
        fields = ['id', 'token', 'platform', 'subscribed_sports', 'subscribed_regions',
                  'created_at', 'updated_at']
        read_only_fields = ['id', 'created_at', 'updated_at']


class DeviceTokenCreateSerializer(serializers.Serializer[DeviceTokenCreateData]):
    token = serializers.CharField(max_length=255)
    platform = serializers.ChoiceField(choices=['android', 'ios'])
    subscribed_sports = serializers.ListField(
        child=serializers.ChoiceField(
            choices=['running', 'swimming', 'cycling', 'triathlon', 'trail_running']
        ),
        required=False,
        allow_null=True,
    )
    subscribed_regions = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        allow_null=True,
    )


class DeviceTokenUpdateSerializer(serializers.Serializer[DeviceTokenUpdateData]):
    token = serializers.CharField(max_length=255)
    subscribed_sports = serializers.ListField(
        child=serializers.ChoiceField(
            choices=['running', 'swimming', 'cycling', 'triathlon', 'trail_running']
        ),
        required=False,
        allow_null=True,
    )
    subscribed_regions = serializers.ListField(
        child=serializers.CharField(max_length=50),
        required=False,
        allow_null=True,
    )


class RaceParticipationWriteSerializer(serializers.Serializer[RaceParticipationWriteData]):
    """Upsert a user's planning state (관심 / 참가 예정) for one race."""

    status = serializers.ChoiceField(
        choices=[RaceParticipation.STATUS_MAYBE, RaceParticipation.STATUS_GOING],
        required=False,
    )
    planned_codes = serializers.ListField(
        child=serializers.CharField(max_length=20, allow_blank=True),
        required=False,
        allow_empty=True,
    )
    main_goal = serializers.BooleanField(required=False)
    note = serializers.CharField(max_length=200, required=False, allow_blank=True)

    def validate(self, attrs: RaceParticipationWriteData) -> RaceParticipationWriteData:
        # A status-only request must not erase an earlier note or course selection.
        if 'planned_codes' in attrs:
            attrs['planned_codes'] = [c.strip() for c in attrs['planned_codes'] if c.strip()]
        return attrs
