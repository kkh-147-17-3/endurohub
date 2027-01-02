import re
from typing import TYPE_CHECKING, Any

from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import serializers

from .courses import course_code_for as course_code_for, race_course_options as race_course_options, recorded_course
from .models import RaceRecord, SocialAccount, UserProfile

if TYPE_CHECKING:
    from django.contrib.auth.models import User as AuthUser
    from races.models import Race

User = get_user_model()


class UserMeSerializer(serializers.Serializer[UserProfile]):
    id = serializers.IntegerField(source='user.id')
    email = serializers.CharField(source='user.email', allow_blank=True)
    nickname = serializers.CharField(allow_null=True, allow_blank=True)
    profile_image = serializers.URLField(allow_blank=True)
    email_verified = serializers.BooleanField()
    email_updates_opt_in = serializers.BooleanField()
    email_registration_open = serializers.BooleanField()
    email_race_changes = serializers.BooleanField()
    email_race_eve = serializers.BooleanField()
    email_registration_closing = serializers.BooleanField()
    email_record_reminder = serializers.BooleanField()
    email_season_recap = serializers.BooleanField()
    preferred_sports = serializers.JSONField(default=None)
    preferred_regions = serializers.JSONField(default=None)
    onboarding_completed = serializers.BooleanField()
    needs_nickname = serializers.SerializerMethodField()
    needs_email_verification = serializers.SerializerMethodField()
    needs_onboarding = serializers.BooleanField()

    def get_needs_nickname(self, obj: UserProfile) -> bool:
        return not obj.nickname

    def get_needs_email_verification(self, obj: UserProfile) -> bool:
        return bool(obj.user.email) and bool(obj.nickname) and not obj.email_verified


class NicknameSetupSerializer(serializers.Serializer[dict[str, Any]]):
    nickname = serializers.CharField(max_length=50, min_length=2)

    def validate_nickname(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('닉네임을 입력해주세요.')
        if len(value) < 2:
            raise serializers.ValidationError('닉네임은 최소 2자 이상이어야 합니다.')
        if len(value) > 50:
            raise serializers.ValidationError('닉네임은 최대 50자까지 가능합니다.')
        if not re.match(r'^[가-힣a-zA-Z0-9_\- ]+$', value):
            raise serializers.ValidationError('닉네임은 한글, 영문, 숫자, 밑줄, 하이픈만 사용 가능합니다.')
        if UserProfile.objects.filter(nickname=value).exclude(user=self.context.get('user')).exists():
            raise serializers.ValidationError('이미 사용 중인 닉네임입니다.')
        return value


class EmailSendSerializer(serializers.Serializer[dict[str, Any]]):
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        user = self.context.get('user')
        email = (attrs.get('email') or (user.email if user else '') or '').strip().lower()

        if not email:
            raise serializers.ValidationError({'email': ['이메일을 입력해주세요.']})

        # Pending social signup: an address already on file is not a conflict — the
        # code we send to that inbox is what decides whether the social identity may
        # attach to that account.
        if self.context.get('allow_existing'):
            attrs['email'] = email
            return attrs

        if user:
            duplicate_user_exists = User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists()
            duplicate_social_exists = SocialAccount.objects.filter(email__iexact=email).exclude(user=user).exists()
        else:
            duplicate_user_exists = User.objects.filter(email__iexact=email).exists()
            duplicate_social_exists = SocialAccount.objects.filter(email__iexact=email).exists()

        if duplicate_user_exists or duplicate_social_exists:
            raise serializers.ValidationError({'email': ['이미 사용 중인 이메일입니다.']})

        attrs['email'] = email
        return attrs


class ProfilePreferencesSerializer(serializers.Serializer[dict[str, Any]]):
    email_updates_opt_in = serializers.BooleanField()
    email_registration_open = serializers.BooleanField(required=False)
    email_race_changes = serializers.BooleanField(required=False)
    email_race_eve = serializers.BooleanField(required=False)
    email_registration_closing = serializers.BooleanField(required=False)
    email_record_reminder = serializers.BooleanField(required=False)
    email_season_recap = serializers.BooleanField(required=False)


class OnboardingSerializer(serializers.Serializer[dict[str, Any]]):
    nationwide = serializers.BooleanField(required=False, default=False)
    preferred_sports = serializers.ListField(
        child=serializers.CharField(max_length=20),
        required=False,
        allow_empty=True,
        default=list,
    )
    preferred_regions = serializers.ListField(
        child=serializers.CharField(max_length=20),
        required=False,
        allow_empty=True,
        default=list,
    )

    def validate_preferred_sports(self, value: list[str]) -> list[str]:
        from races.constants import SPORT_LABELS
        valid = set(SPORT_LABELS.keys())
        for sport in value:
            if sport not in valid:
                raise serializers.ValidationError(f'유효하지 않은 종목입니다: {sport}')
        return value

    def validate_preferred_regions(self, value: list[str]) -> list[str]:
        from races.constants import REGIONS
        for region in value:
            if region not in REGIONS:
                raise serializers.ValidationError(f'유효하지 않은 지역입니다: {region}')
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs['nationwide'] and attrs['preferred_regions']:
            raise serializers.ValidationError({'preferred_regions': ['전국과 개별 지역을 함께 선택할 수 없습니다.']})
        return attrs


class RaceRecordSerializer(serializers.ModelSerializer[RaceRecord]):
    """Read serializer for a stored race record."""

    sport_label = serializers.SerializerMethodField()
    distance_meter = serializers.SerializerMethodField()
    time = serializers.SerializerMethodField()
    is_merge_history = serializers.SerializerMethodField()
    is_linked = serializers.SerializerMethodField()

    class Meta:
        model = RaceRecord
        fields = [
            'id', 'sport', 'sport_label', 'distance', 'distance_meter', 'name',
            'course_code', 'record_date', 'duration_seconds', 'time',
            'is_personal_best', 'is_public', 'created_at', 'is_merge_history', 'is_linked',
        ]

    def get_distance_meter(self, obj: RaceRecord) -> float | None:
        # Old linked results may have a rounded code (12.3K for 12,345m).
        race = obj.race
        course = recorded_course(race, obj) if race else None
        return course.meters if course else None

    def get_is_linked(self, obj: RaceRecord) -> bool:
        return obj.race_id is not None

    def get_is_merge_history(self, obj: RaceRecord) -> bool:
        return obj.merge_source_race_id is not None

    def get_sport_label(self, obj: RaceRecord) -> str:
        from races.constants import SPORT_LABELS
        return SPORT_LABELS.get(obj.sport, obj.sport)

    def get_time(self, obj: RaceRecord) -> str:
        total = obj.duration_seconds or 0
        hours, remainder = divmod(total, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f'{hours:02d}:{minutes:02d}:{seconds:02d}'


class RaceRecordCreateSerializer(serializers.Serializer[RaceRecord]):
    """Write serializer accepting a sport, distance, and HH/MM/SS time parts."""

    sport = serializers.CharField(max_length=20)
    distance = serializers.CharField(max_length=80)
    name = serializers.CharField(max_length=200, required=False, allow_blank=True, default='')
    record_date = serializers.CharField(max_length=20, required=False, allow_blank=True, default='')
    hours = serializers.IntegerField(required=False, min_value=0, max_value=99, default=0)
    minutes = serializers.IntegerField(required=False, min_value=0, max_value=59, default=0)
    seconds = serializers.IntegerField(required=False, min_value=0, max_value=59, default=0)
    is_public = serializers.BooleanField(required=False, default=False)

    def validate_sport(self, value: str) -> str:
        from races.constants import SPORT_LABELS
        if value not in SPORT_LABELS:
            raise serializers.ValidationError(f'유효하지 않은 종목입니다: {value}')
        return value

    def validate_distance(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('거리 / 종목 카테고리를 입력해주세요.')
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        total = attrs.get('hours', 0) * 3600 + attrs.get('minutes', 0) * 60 + attrs.get('seconds', 0)
        if total <= 0:
            raise serializers.ValidationError({'time': ['기록 시간을 입력해주세요.']})
        if attrs['sport'] in ('running', 'trail_running'):
            # Match the running tools' one-minute-per-km typo check.
            key = attrs['distance'].upper().replace(' ', '')
            km = {'하프': 21.0975, '하프코스': 21.0975, 'HM': 21.0975, '풀코스': 42.195, 'FM': 42.195}.get(key)
            if match := re.fullmatch(r'(\d+(?:\.\d+)?)K(?:M)?', key):
                km = float(match.group(1))
            if km and total < km * 60:
                raise serializers.ValidationError({'time': ['거리에 비해 기록이 너무 짧습니다. 시간, 분, 초를 확인해 주세요.']})
        attrs['duration_seconds'] = total
        return attrs

    def create(self, validated_data: dict[str, Any]) -> RaceRecord:
        return RaceRecord.objects.create(
            user=self.context['user'],
            sport=validated_data['sport'],
            distance=validated_data['distance'].strip(),
            name=(validated_data.get('name') or '').strip(),
            record_date=(validated_data.get('record_date') or '').strip(),
            duration_seconds=validated_data['duration_seconds'],
            is_public=validated_data.get('is_public', False),
        )


def finish_allowed(race: Race) -> bool:
    today = timezone.localdate()
    return (
        not race.schedule_under_review and race.computed_status != 'cancelled'
        and race.race_date <= today
        and (race.race_end_date or race.race_date) <= today
    )


def upsert_linked_race_record(*, user: AuthUser, race: Race, result_data: dict[str, Any]) -> RaceRecord:
    """Create or update the user's result for a curated race.

    Only explicitly supplied visibility/PB flags are updated. This lets callers
    such as review creation amend the finish without silently resetting an
    existing record's user-controlled settings.
    """
    code = result_data['course_code']
    label = next(
        (label for option_code, label in race_course_options(race) if option_code == code),
        code,
    )
    defaults = {
        'sport': race.sport,
        'distance': label[:80],
        'course_code': code,
        'name': race.title,
        'record_date': race.race_date.isoformat() if race.race_date else '',
        'duration_seconds': result_data['duration_seconds'],
    }
    for field in ('is_personal_best', 'is_public'):
        if field in result_data:
            defaults[field] = result_data[field]

    record, _ = RaceRecord.objects.update_or_create(
        user=user,
        race=race,
        merge_source_race_id__isnull=True,
        defaults=defaults,
    )
    return record


class RaceResultInputSerializer(serializers.Serializer[RaceRecord]):
    """Validate a course choice and finish time for a curated race.

    Requires the target Race in ``context['race']``. Persistence is intentionally
    separate so this serializer can also be nested in review creation.
    """

    course_code = serializers.CharField(max_length=20)
    hours = serializers.IntegerField(required=False, min_value=0, max_value=99, default=0)
    minutes = serializers.IntegerField(required=False, min_value=0, max_value=59, default=0)
    seconds = serializers.IntegerField(required=False, min_value=0, max_value=59, default=0)
    is_public = serializers.BooleanField(required=False)

    def validate_course_code(self, value: str) -> str:
        value = value.strip()
        if not value:
            raise serializers.ValidationError('완주한 종목을 선택해주세요.')
        race = self.context['race']
        codes = {code for code, _ in race_course_options(race) if code}
        # The timeline used ``CYCLE`` before the backend sport-code contract was
        # aligned to ``CYC``. Accept and normalize that legacy fallback so an
        # existing cycling record can still be edited during a rolling deploy.
        if value == 'CYCLE' and 'CYC' in codes:
            value = 'CYC'
        if value not in codes:
            raise serializers.ValidationError(f'이 대회에 없는 종목입니다: {value}')
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        total = attrs.get('hours', 0) * 3600 + attrs.get('minutes', 0) * 60 + attrs.get('seconds', 0)
        if total <= 0:
            raise serializers.ValidationError({'time': ['기록 시간을 입력해주세요.']})
        if not finish_allowed(self.context['race']):
            raise serializers.ValidationError({'time': ['일정이 확인되고 대회가 끝난 뒤에 기록을 남길 수 있습니다.']})
        attrs['duration_seconds'] = total
        return attrs


class RaceResultCreateSerializer(RaceResultInputSerializer):
    """Log a finish for a curated race → a RaceRecord linked to that race."""

    is_personal_best = serializers.BooleanField(required=False)
    is_public = serializers.BooleanField(required=False)

    def create(self, validated_data: dict[str, Any]) -> RaceRecord:
        return upsert_linked_race_record(
            user=self.context['user'],
            race=self.context['race'],
            result_data=validated_data,
        )
