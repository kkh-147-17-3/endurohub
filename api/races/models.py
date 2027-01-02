import json
import re
from collections import Counter
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from typing import Any, Self, TypedDict, cast

from django.conf import settings
from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.core.serializers.json import DjangoJSONEncoder
from django.db import IntegrityError, connections, models, router, transaction
from django.utils import timezone

from .constants import (
    DISTANCE_CATEGORIES,
    EVENT_REVIEW_FIELDS,
    REGISTRATION_REVIEW_FIELDS,
    SCHEDULE_REVIEW_FIELDS,
    SPORT_LABELS,
    STATUS_LABELS,
    TRAIL_RUNNING_KEYWORDS,
)
from .edition_guides import PUBLIC_COURSE_FIELDS, elapsed_cutoff, public_distances
from .image_utils import get_thumb_path, get_webp_path
from .listing_cache import listings_changed
from .status import cancellation_query, has_cancellation_notice


_EXPIRING_REGISTRATION_STATUSES = ('upcoming', 'registration_open', 'registration_closed')


def missing_race_text(value: str | None) -> bool:
    """Roadrun sometimes returns a zero or punctuation in place of event text."""
    return (value or '').strip() in {'', '0', '.', '...', '…'}


def race_text_errors(fields: dict[str, Any]) -> dict[str, str]:
    errors = {}
    if 'title' in fields and missing_race_text(fields['title']):
        errors['title'] = '실제 대회명을 입력해 주세요.'
    if fields.get('description') and missing_race_text(fields['description']):
        errors['description'] = '대회 설명을 입력하거나 비워 주세요.'
    return errors


def schedule_errors(day: date | None, finish: date | None, start: date | None, end: date | None) -> dict[str, str]:
    errors = {}
    last = finish or day
    if day and finish and finish < day:
        errors['race_end_date'] = '대회 종료일이 시작일보다 빠릅니다.'
    if start and end and start > end:
        errors['registration_end'] = '접수 마감일이 시작일보다 빠릅니다.'
    if last and start and start > last:
        errors['registration_start'] = '접수 시작일이 대회 종료일보다 늦습니다.'
    if last and end and end > last:
        errors['registration_end'] = '접수 마감일이 대회 종료일보다 늦습니다.'
    return errors


class DistanceCategory(TypedDict, total=False):
    value: str
    label: str
    type: str
    min: float
    max: float
    keyword: str

class RaceQuerySet(models.QuerySet["Race"]):

    # QuerySet writes bypass post_save. Django's bulk_update delegates to update.
    def update(self, **kwargs: Any) -> int:
        count = super().update(**kwargs)
        if count:
            listings_changed(self.db, kwargs.keys())
        return count

    def bulk_create(self, objs: Iterable[Any], *args: Any, **kwargs: Any) -> list[Any]:
        rows = super().bulk_create(objs, *args, **kwargs)
        if rows:
            listings_changed(self.db)
        return rows

    def upcoming(self) -> "RaceQuerySet":
        today = timezone.localdate()
        # A multi-day race remains current through its final day.
        return self.filter(
            models.Q(race_end_date__gte=today) |
            models.Q(race_end_date__isnull=True, race_date__gte=today)
        ).order_by('race_date', 'id')

    def closing_soon(self, days: int = 7) -> "RaceQuerySet":
        today = timezone.localdate()
        end_date = today + timedelta(days=days)
        return self.registration_open().upcoming().filter(
            registration_end__gte=today,
            registration_end__lte=end_date,
        ).order_by('registration_end')

    def by_month_range(self, month_from: str | None = None, month_to: str | None = None) -> "RaceQuerySet":
        from datetime import datetime
        qs = self
        if month_from:
            start = datetime.strptime(month_from, '%Y-%m').date().replace(day=1)
            qs = qs.filter(race_date__gte=start)
        if month_to:
            dt = datetime.strptime(month_to, '%Y-%m').date()
            import calendar
            last_day = calendar.monthrange(dt.year, dt.month)[1]
            end = dt.replace(day=last_day)
            qs = qs.filter(race_date__lte=end)
        return qs.order_by('race_date')

    def by_sport(self, sport: str | list[str] | tuple[str, ...]) -> "RaceQuerySet":
        if isinstance(sport, (list, tuple)):
            return self.filter(sport__in=sport)
        return self.filter(sport=sport)

    def by_region(self, region: str | list[str] | tuple[str, ...]) -> "RaceQuerySet":
        if isinstance(region, (list, tuple)):
            return self.filter(region__in=region)
        return self.filter(region=region)

    def by_status(self, statuses: str | list[str]) -> "RaceQuerySet":
        from django.db.models import Q
        if isinstance(statuses, str):
            statuses = [statuses]
        today = timezone.localdate()
        ended_q = (
            Q(race_end_date__lt=today, race_end_date__isnull=False) |
            Q(race_end_date__isnull=True, race_date__lt=today)
        )
        cutoffs = elapsed_cutoff(today)
        q = Q()
        for s in statuses:
            if s == 'cancelled':
                q |= cancellation_query()
                continue
            # Manual status override
            status_q = Q(status=s)
            if s in _EXPIRING_REGISTRATION_STATUSES:
                status_q &= ~ended_q
            # Date-based status also expires temporary registration overrides.
            auto_q = Q(status__isnull=True) | Q(status='')
            if s == 'finished':
                auto_q = (auto_q | Q(status__in=_EXPIRING_REGISTRATION_STATUSES)) & ended_q
            elif s == 'registration_open':
                auto_q &= Q(
                    registration_start__isnull=False,
                    registration_end__isnull=False,
                    registration_start__lte=today,
                    registration_end__gte=today,
                )
                # Also ensure race hasn't finished
                auto_q &= (
                    Q(race_end_date__gte=today) |
                    Q(race_end_date__isnull=True, race_date__gte=today)
                )
            elif s == 'registration_closed':
                auto_q &= Q(
                    registration_end__isnull=False,
                    registration_end__lt=today,
                )
                auto_q &= (
                    Q(race_end_date__gte=today) |
                    Q(race_end_date__isnull=True, race_date__gte=today)
                )
            elif s == 'upcoming':
                auto_q &= (
                    Q(race_end_date__gte=today) |
                    Q(race_end_date__isnull=True, race_date__gte=today)
                )
                auto_q &= (
                    Q(registration_end__isnull=True) |
                    Q(registration_end__gte=today)
                )
                auto_q &= (
                    Q(registration_start__isnull=True) |
                    Q(registration_end__isnull=True) |
                    Q(registration_start__gt=today)
                )
            else:
                auto_q = Q(pk__in=[])
            # Respect manual overrides. For automatic statuses, use exactly
            # the same verified closing time as computed_status.
            for edition in cutoffs:
                closing = Q(**edition.identity(), registration_end=edition.deadline)
                if s == 'registration_open':
                    auto_q &= ~closing
                elif s == 'registration_closed':
                    auto_q |= closing & (Q(status__isnull=True) | Q(status=''))
            elapsed = Q(registration_end=today, registration_end_time__lte=timezone.localtime().time()) & ~ended_q
            if s in ('registration_open', 'upcoming'):
                auto_q &= ~elapsed
            elif s == 'registration_closed':
                auto_q |= elapsed & (Q(status__isnull=True) | Q(status=''))
            matches = status_q | auto_q
            review = Q(organizer_review__has_any_keys=SCHEDULE_REVIEW_FIELDS)
            if s in ('registration_open', 'registration_closed'):
                matches &= Q(schedule_under_review=False) & ~review
            elif s == 'upcoming':
                reviewable = Q(status__isnull=True) | Q(status='') | Q(status__in=_EXPIRING_REGISTRATION_STATUSES)
                matches |= (Q(schedule_under_review=True) | review) & reviewable & ~ended_q
            q |= matches & ~cancellation_query()
        return self.filter(q)

    def by_name(self, name: str) -> "RaceQuerySet":
        # A cancelled listing can lose its name at the source. Search the
        # surviving URL and its reserved former names, not arbitrary URLs on
        # active races. Subqueries avoid duplicate rows and pagination drift.
        title = models.Q(title__icontains=name)
        key = re.sub(r'\s+', '-', name.strip())
        if not key:
            return self.filter(title)
        former = RaceAlias.objects.filter(source_slug__icontains=key).values('race_id')
        identity = models.Q(slug__icontains=key) | models.Q(pk__in=former)
        return self.filter(title | (cancellation_query() & identity))

    def by_distance_category(self, sport: str, categories: str | list[str]) -> "RaceQuerySet":
        """Filter by distance category using Python-based matching.

        Uses Race.parse_distance_km to handle distance strings like '42.195km', '1,800m'.
        Works with both json and jsonb column types.
        """
        if isinstance(categories, str):
            categories = [categories]
        sport_categories = cast("list[DistanceCategory]", DISTANCE_CATEGORIES.get(sport, []))
        if not sport_categories or not categories:
            return self

        cats: list[DistanceCategory] = []
        for cat_value in categories:
            cat = next((c for c in sport_categories if c['value'] == cat_value), None)
            if cat:
                cats.append(cat)
        if not cats:
            return self

        # Match against the same course choices the public serializer returns.
        candidates = self.filter(distances__isnull=False)
        matching_ids = [
            race.id for race in candidates.only('id', *PUBLIC_COURSE_FIELDS)
            if any(race.matching_distance_categories(cats))
        ]

        return self.filter(pk__in=matching_ids)

    def by_fee_max(self, max_fee: Any) -> "RaceQuerySet":
        """참가비 상한 필터 (Python 기반, by_distance_category 패턴 미러링).

        각 대회의 distances[].fee 중 파싱 가능한 최소 참가비가 max_fee 이하인 대회만 남긴다.
        참가비 정보가 전혀 없는 대회는 제외한다(검색 의도가 '저렴한 대회'이므로).
        """
        try:
            max_fee = int(max_fee)
        except (ValueError, TypeError):
            return self
        if max_fee <= 0:
            return self

        candidates = self.filter(distances__isnull=False)
        matching_ids: list[int] = []
        for race in candidates.only('id', 'distances'):
            dists = race.distances
            if not isinstance(dists, list) or not dists:
                continue
            fees: list[int] = []
            for d in dists:
                if isinstance(d, dict) and d.get('fee') is not None:
                    fee = Race.parse_fee(d['fee'])
                    if fee is not None:
                        fees.append(fee)
            if fees and min(fees) <= max_fee:
                matching_ids.append(race.id)

        return self.filter(pk__in=matching_ids)

    def registration_open(self) -> "RaceQuerySet":
        return self.by_status('registration_open')


RaceManager = models.Manager.from_queryset(RaceQuerySet)


class IndexNowSnapshot(models.Model):
    host = models.CharField(primary_key=True, max_length=255)
    fingerprints = models.JSONField(default=dict)


class Race(models.Model):
    title = models.CharField(max_length=200)
    slug = models.CharField(max_length=255, unique=True)
    sport = models.CharField(max_length=20)
    edition = models.CharField(max_length=50, null=True, blank=True)
    race_date = models.DateField()
    race_end_date = models.DateField(null=True, blank=True)
    period_race = models.JSONField(null=True, blank=True, editable=False)
    start_time = models.TimeField(null=True, blank=True)
    gathering_time = models.TimeField(null=True, blank=True)
    registration_status_checked_at = models.DateTimeField(null=True, blank=True, editable=False)
    organizer_notices = models.JSONField(null=True, blank=True)
    collection_report = models.JSONField(null=True, blank=True, editable=False)
    organizer_review = models.JSONField(null=True, blank=True, editable=False)
    registration_end_time = models.TimeField(null=True, blank=True)
    location = models.CharField(max_length=100)
    address = models.CharField(max_length=200, null=True, blank=True)
    latitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    longitude = models.DecimalField(max_digits=10, decimal_places=7, null=True, blank=True)
    region = models.CharField(max_length=50)
    distances = models.JSONField(null=True, blank=True)
    registration_start = models.DateField(null=True, blank=True)
    registration_end = models.DateField(null=True, blank=True)
    registration_phases = models.JSONField(null=True, blank=True)
    official_url = models.CharField(max_length=500, null=True, blank=True)
    recap_url = models.CharField(max_length=500, null=True, blank=True)
    ai_summary = models.TextField(null=True, blank=True)
    source = models.CharField(max_length=20, default='manual')
    source_url = models.CharField(max_length=500, null=True, blank=True)
    external_id = models.CharField(max_length=50, null=True, blank=True)
    status = models.CharField(max_length=30, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    organizer = models.CharField(max_length=100, null=True, blank=True)
    organizer_contact = models.CharField(max_length=100, null=True, blank=True)
    organizer_email = models.CharField(max_length=100, null=True, blank=True)
    image_url = models.CharField(max_length=500, null=True, blank=True)
    image_path = models.CharField(max_length=500, null=True, blank=True)
    giveaways = models.JSONField(null=True, blank=True)
    course_images = models.JSONField(null=True, blank=True)
    giveaway_images = models.JSONField(null=True, blank=True)
    course_image_uploads = models.JSONField(null=True, blank=True)
    giveaway_image_uploads = models.JSONField(null=True, blank=True)
    field_sources = models.JSONField(null=True, editable=False)
    official_evidence = models.JSONField(null=True, editable=False)
    course_audit_token = models.CharField(max_length=64, null=True, editable=False)
    view_count = models.PositiveIntegerField(default=0)
    weather_forecast = models.JSONField(null=True, blank=True)
    course_surface = models.CharField(max_length=100, null=True, blank=True)
    course_difficulty = models.CharField(max_length=100, null=True, blank=True)
    aid_stations = models.CharField(max_length=100, null=True, blank=True)
    timing_method = models.CharField(max_length=100, null=True, blank=True)
    parking = models.CharField(max_length=100, null=True, blank=True)
    schedule_under_review = models.BooleanField(
        '일정 확인 중', default=False, db_default=False,
        help_text='일정을 확인할 때까지 접수 중·마감 임박 목록에서 제외합니다. 검증 완료 시 해제됩니다.',
    )
    verified_at = models.DateTimeField(null=True, blank=True)
    verified_by = models.CharField(max_length=255, null=True, blank=True)
    locked_fields = models.JSONField(null=True, blank=True)
    auto_update_enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects: RaceManager = RaceManager()

    # 크롤러가 갱신 대상으로 삼는 필드들 (marathon_crawler._get_changes 와 동기화).
    # 어드민에서 이 중 하나를 직접 편집하면 자동으로 locked_fields 에 추가된다.
    CRAWLER_TRACKED_FIELDS = (
        'title', 'race_date', 'race_end_date', 'start_time', 'gathering_time', 'registration_end_time',
        'location', 'address', 'latitude', 'longitude', 'region',
        'distances', 'registration_start', 'registration_end',
        'official_url', 'description', 'organizer',
        'organizer_contact', 'organizer_email',
    )

    class Meta:
        db_table = 'races'
        ordering = ['race_date']

    @classmethod
    def from_db(
        cls, db: str | None, field_names: Collection[str], values: Collection[Any], **kwargs: Any,
    ) -> Self:
        race = super().from_db(db, field_names, values, **kwargs)
        # Legacy races.updated_at is a timestamp without time zone. PostgreSQL
        # stores the connection's wall time (UTC), not the viewer's local time.
        # Leave native timestamptz values and deferred columns untouched.
        updated = race.__dict__.get('updated_at')
        if db and updated is not None and timezone.is_naive(updated):
            zone = connections[db].timezone
            if zone is not None:
                race.updated_at = timezone.make_aware(updated, zone)
        return race

    def clean(self) -> None:
        super().clean()
        self._validate_alias_ownership()
        errors = race_text_errors({'title': self.title, 'description': self.description})
        errors.update(schedule_errors(self.race_date, self.race_end_date, self.registration_start, self.registration_end))
        if errors:
            raise ValidationError(errors)

    @staticmethod
    def validate_public_slug(slug: str) -> None:
        if not slug or slug in {'.', '..'} or any(char in slug for char in '/?#%\\'):
            raise ValidationError({'slug': '대회 URL에는 경로 구분자나 인코딩 문자를 사용할 수 없습니다.'})
        if slug.isascii() and slug.isdigit():
            raise ValidationError({'slug': '숫자로만 된 URL은 대회 ID와 충돌하므로 사용할 수 없습니다.'})

    def _validate_alias_ownership(self, *, using: str | None = None) -> None:
        self.validate_public_slug(self.slug)
        aliases = RaceAlias.objects.using(using)
        if aliases.filter(alias=self.slug).exclude(race_id=self.pk).exists():
            raise ValidationError({'slug': '다른 대회의 이전 URL은 재사용할 수 없습니다.'})
        if self.pk is not None:
            if aliases.filter(alias=str(self.pk)).exclude(race_id=self.pk).exists():
                raise ValidationError({'id': '병합된 대회의 이전 ID는 재사용할 수 없습니다.'})

    def save(self, **kwargs: Any) -> None:
        update_fields = kwargs.get('update_fields')
        writes_slug = self._state.adding or update_fields is None or 'slug' in update_fields
        if not writes_slug:
            self._save_race_fields(**kwargs)
            return

        database = kwargs.get('using') or router.db_for_write(type(self), instance=self)
        with transaction.atomic(using=database):
            previous_slug = None
            if self.pk is not None:
                previous_slug = Race.objects.using(database).filter(
                    pk=self.pk,
                ).values_list('slug', flat=True).first()

            self.validate_public_slug(self.slug)
            # Row uniqueness cannot serialize a URL that moves from Race to
            # RaceAlias. Coordinate both names across concurrent creates/renames.
            connection = connections[database]
            if connection.vendor == 'postgresql':
                names = {self.slug}
                if previous_slug:
                    names.add(previous_slug)
                with connection.cursor() as cursor:
                    for name in sorted(names):
                        cursor.execute('SELECT pg_advisory_xact_lock(%s, hashtext(%s))', [0x45485542, name])

            locked = list(Race.objects.using(database).select_for_update().filter(
                models.Q(pk=self.pk) | models.Q(slug=self.slug),
            ).order_by('pk').values_list('pk', 'slug'))
            current_slug = next((slug for pk, slug in locked if pk == self.pk), None)
            if current_slug != previous_slug:
                raise ValidationError({'slug': '대회 URL이 동시에 변경되었습니다. 새로고침 후 다시 시도해 주세요.'})
            self._validate_alias_ownership(using=database)
            if previous_slug and previous_slug != self.slug:
                # Reserve the former public URL before changing the live row. A
                # conflict or failed save rolls back both the alias and the edit.
                # Leave crawler identity blank: renaming a live race is not a merge.
                try:
                    alias, _ = RaceAlias.objects.using(database).get_or_create(
                        alias=previous_slug,
                        defaults={
                            'race_id': self.pk,
                            'source_race_id': self.pk,
                            'source_slug': previous_slug,
                            'source': 'slug_rename',
                        },
                    )
                except IntegrityError as exc:
                    raise ValidationError({'slug': '이전 URL을 안전하게 보존할 수 없습니다.'}) from exc
                if alias.race_id != self.pk:
                    raise ValidationError({'slug': '이전 URL이 다른 대회에 연결되어 있어 변경할 수 없습니다.'})
            self._save_race_fields(**kwargs)

    def _save_race_fields(self, **kwargs: Any) -> None:
        if self.sport == 'running' and self._title_matches_trail_running():
            self.sport = 'trail_running'
        self._fill_distance_meters()
        super().save(**kwargs)

    def _fill_distance_meters(self) -> None:
        """Auto-calculate distance_meter from name when not set."""
        if not self.distances or not isinstance(self.distances, list):
            return
        for d in self.distances:
            if isinstance(d, dict) and 'name' in d and not d.get('distance_meter'):
                km = Race.parse_distance_km(d['name'])
                if km is not None:
                    d['distance_meter'] = round(km * 1000)

    def _title_matches_trail_running(self) -> bool:
        title_lower = self.title.lower()
        return any(kw.lower() in title_lower for kw in TRAIL_RUNNING_KEYWORDS)

    def __str__(self) -> str:
        return self.title

    @property
    def registration_review(self) -> bool:
        return any(field in (self.organizer_review or {}) for field in REGISTRATION_REVIEW_FIELDS)

    @property
    def organizer_event_review(self) -> bool:
        return any(field in (self.organizer_review or {}) for field in EVENT_REVIEW_FIELDS)

    @property
    def event_review(self) -> bool:
        return self.schedule_under_review or self.organizer_event_review

    @property
    def is_cancelled(self) -> bool:
        return self.status == 'cancelled' or has_cancellation_notice(self.title, self.description)

    @property
    def computed_status(self) -> str:
        """Cancellation notices take precedence over registration dates/overrides."""
        if self.is_cancelled:
            return 'cancelled'
        if self.status and self.status not in _EXPIRING_REGISTRATION_STATUSES:
            return self.status
        today = timezone.localdate()
        end_date = self.race_end_date or self.race_date
        if end_date and end_date < today:
            return 'finished'
        if self.event_review or self.registration_review:
            return 'upcoming'
        if self.status:
            return self.status
        if self.registration_end == today and (
            (self.registration_end_time is not None and timezone.localtime().time() >= self.registration_end_time)
            or any(e.matches(self) for e in elapsed_cutoff(today))
        ):
            return 'registration_closed'
        if self.registration_start and self.registration_end:
            if self.registration_start <= today <= self.registration_end:
                return 'registration_open'
        if self.registration_end and self.registration_end < today:
            return 'registration_closed'
        return 'upcoming'

    @property
    def sport_label(self) -> str:
        return SPORT_LABELS.get(self.sport, self.sport)

    @property
    def status_label(self) -> str:
        status = self.computed_status
        if status != 'cancelled' and self.schedule_under_review:
            return '일정 확인 중'
        return STATUS_LABELS.get(status, status)

    @property
    def image_src(self) -> str | None:
        if self.image_url:
            return self.image_url
        if self.image_path:
            webp = get_webp_path(self.image_path)
            return f'{settings.STORAGE_URL}{webp}'
        return None

    @property
    def image_src_thumb(self) -> str | None:
        if self.image_url:
            return self.image_url
        if self.image_path:
            thumb = get_thumb_path(self.image_path)
            if thumb:
                return f'{settings.STORAGE_URL}{thumb}'
            return self.image_src
        return None

    @property
    def course_image_srcs(self) -> list[str]:
        images: list[str] = []
        if self.course_images:
            images.extend(self._resolve_image_urls(self.course_images))
        if self.course_image_uploads:
            images.extend(
                f'{settings.STORAGE_URL}{get_webp_path(p)}' for p in self.course_image_uploads
            )
        return images

    @property
    def giveaway_image_srcs(self) -> list[str]:
        images: list[str] = []
        if self.giveaway_images:
            images.extend(self._resolve_image_urls(self.giveaway_images))
        if self.giveaway_image_uploads:
            images.extend(
                f'{settings.STORAGE_URL}{get_webp_path(p)}' for p in self.giveaway_image_uploads
            )
        return images

    @property
    def days_until_race(self) -> int:
        if not self.race_date:
            return 0
        return (self.race_date - timezone.localdate()).days

    @property
    def days_until_registration_end(self) -> int | None:
        if not self.registration_end or self.event_review or self.registration_review or self.computed_status == 'cancelled':
            return None
        return (self.registration_end - timezone.localdate()).days

    @property
    def is_registration_open(self) -> bool:
        return self.computed_status == 'registration_open'

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None and not self.schedule_under_review

    @property
    def url(self) -> str:
        return f'/races/{self.slug}'

    def _resolve_image_urls(self, paths: Any) -> list[str]:
        resolved: list[str] = []
        for path in paths:
            if isinstance(path, str):
                if path.startswith(('http://', 'https://')):
                    resolved.append(path)
                else:
                    resolved.append(f'{settings.STORAGE_URL}{path}')
        return resolved

    def is_field_locked(self, field: str) -> bool:
        return field in (self.locked_fields or [])

    def lock_fields_for_edit(self, field_names: list[str]) -> list[str]:
        """편집된 필드 중 크롤러 추적 대상을 locked_fields 에 추가.

        Returns:
            새로 추가된 필드명 리스트 (이미 잠겨 있던 필드 / 비추적 필드는 제외).

        호출자는 반환값이 비어있지 않을 때 race.save(update_fields=[..., 'locked_fields'])
        에 'locked_fields' 를 포함시켜야 한다.
        """
        trackable = [f for f in field_names if f in self.CRAWLER_TRACKED_FIELDS]
        if not trackable:
            return []
        current = list(self.locked_fields or [])
        newly = [f for f in trackable if f not in current]
        if newly:
            self.locked_fields = current + newly
        return newly

    def matching_distance_categories(self, categories: list[DistanceCategory] | None = None) -> Iterable[str]:
        """Search can stop at the first match. A calendar row needs every matching course."""
        if categories is None:
            categories = cast("list[DistanceCategory]", DISTANCE_CATEGORIES.get(self.sport, []))
        courses = public_distances(self)
        if not isinstance(courses, list):
            return
        for course in courses:
            name = course.get('name') if isinstance(course, dict) else course
            label = name.strip() if isinstance(name, str) else ''
            km = self.course_km(course)
            for cat in categories:
                if (
                    (cat['type'] == 'range' and km is not None and cat['min'] <= km <= cat['max'])
                    or (cat['type'] == 'range_m' and km is not None and cat['min'] <= round(km * 1000) <= cat['max'])
                    or (cat['type'] == 'keyword' and cat['keyword'].lower() in label.lower())
                    or (cat['type'] == 'non_numeric' and km is None and label and not label[0].isdigit())
                ):
                    yield cat['value']

    @staticmethod
    def course_km(course: Any) -> float | None:
        """Prefer measured distances over a display name, also for legacy JSON."""
        if isinstance(course, dict):
            for key, scale in (('distance_meter', 1000), ('distance_km', 1)):
                value = course.get(key)
                if value is None or isinstance(value, bool):
                    continue
                try:
                    distance = float(value) / scale
                except (ValueError, TypeError, OverflowError):
                    continue
                if 0 < distance < float('inf'):
                    return distance
            course = course.get('name')
        return Race.parse_distance_km(course)

    @staticmethod
    def parse_distance_km(distance_string: Any) -> float | None:
        """Extract km value from distance strings like '42.195km', '10km', '1,800m'."""
        if not distance_string or not isinstance(distance_string, str):
            return None
        s = distance_string.strip()
        # Try km pattern first: e.g. "42.195km", "10km", "10.5"
        km_match = re.search(r'([\d,]+\.?\d*)\s*(?:km|K)', s, re.IGNORECASE)
        if km_match:
            try:
                return float(km_match.group(1).replace(',', ''))
            except (ValueError, TypeError):
                return None
        # Try meters pattern: e.g. "1,800m", "800m"
        m_match = re.search(r'([\d,]+\.?\d*)\s*m\b', s, re.IGNORECASE)
        if m_match:
            try:
                return float(m_match.group(1).replace(',', '')) / 1000.0
            except (ValueError, TypeError):
                return None
        # Try bare number (assume km)
        bare_match = re.match(r'^([\d,]+\.?\d*)$', s)
        if bare_match:
            try:
                return float(bare_match.group(1).replace(',', ''))
            except (ValueError, TypeError):
                return None
        return None

    @staticmethod
    def parse_fee(value: Any) -> int | None:
        """참가비 값에서 원 단위 정수 추출. '30,000', '30000원', '3만원', 30000 등 지원."""
        if value is None:
            return None
        if isinstance(value, (int, float)):
            return int(value) if value > 0 else None
        if not isinstance(value, str):
            return None
        s = value.strip().replace(',', '')
        if not s:
            return None
        # '3만원', '3만5천' 같은 만/천 단위 표기
        man_match = re.search(r'(\d+(?:\.\d+)?)\s*만', s)
        if man_match:
            try:
                total = float(man_match.group(1)) * 10000
                cheon_match = re.search(r'만\s*(\d+)\s*천', s)
                if cheon_match:
                    total += float(cheon_match.group(1)) * 1000
                return int(total) if total > 0 else None
            except (ValueError, TypeError):
                pass
        # 일반 숫자 (원/KRW 등 단위 접미사 무시)
        num_match = re.search(r'(\d+)', s)
        if num_match:
            try:
                n = int(num_match.group(1))
                return n if n > 0 else None
            except (ValueError, TypeError):
                return None
        return None

    @staticmethod
    def distance_names(distances: Any) -> list[str]:
        """Extract name strings from distances (supports both old and new format).

        Old format: ["50km", "30km"]
        New format: [{"name": "50km", "distance_km": 50, ...}, ...]
        Returns: ["50km", "30km"]
        """
        if not distances or not isinstance(distances, list):
            return []
        names: list[str] = []
        for d in distances:
            if isinstance(d, str):
                names.append(d)
            elif isinstance(d, dict) and 'name' in d:
                names.append(d['name'])
        return names

    @staticmethod
    def detect_distance_category(distances: Any, sport: Any) -> str | None:
        """Find matching distance category for given distances and sport.

        Finds max km from distances array, then matches against DISTANCE_CATEGORIES rules.
        Falls back to keyword matching if numeric match fails.
        """
        if not distances or not sport:
            return None
        sport_categories = cast("list[DistanceCategory]", DISTANCE_CATEGORIES.get(sport, []))
        if not sport_categories:
            return None

        names = Race.distance_names(distances)

        # Parse all distances to find max km
        km_values: list[float] = []
        for course in distances:
            km = Race.course_km(course)
            if km is not None:
                km_values.append(km)
        max_km = max(km_values) if km_values else None

        # Try numeric range matching first
        if max_km is not None:
            for cat in sport_categories:
                cat_type = cat.get('type')
                if cat_type == 'range':
                    if cat['min'] <= max_km <= cat['max']:
                        return cat['value']
                elif cat_type == 'range_m':
                    max_m = max_km * 1000.0
                    if cat['min'] <= max_m <= cat['max']:
                        return cat['value']

        # Fallback: keyword matching
        for cat in sport_categories:
            if cat.get('type') == 'keyword':
                keyword = cat['keyword']
                for name in names:
                    if keyword.lower() in name.lower():
                        return cat['value']

        return None

    @staticmethod
    def get_next_distance_category(distances: Any, sport: Any) -> str | None:
        """Get the next distance category above the current one.

        Returns the value of the next category, or None if already at max.
        """
        current = Race.detect_distance_category(distances, sport)
        if current is None:
            return None
        sport_categories = cast("list[DistanceCategory]", DISTANCE_CATEGORIES.get(sport, []))
        if not sport_categories:
            return None
        for i, cat in enumerate(sport_categories):
            if cat['value'] == current:
                if i + 1 < len(sport_categories):
                    return sport_categories[i + 1]['value']
                return None
        return None

    @staticmethod
    def get_distance_category_label(category_value: Any, sport: Any) -> str | None:
        """Look up human-readable label for a category value in a sport."""
        if not category_value or not sport:
            return None
        sport_categories = cast("list[DistanceCategory]", DISTANCE_CATEGORIES.get(sport, []))
        for cat in sport_categories:
            if cat['value'] == category_value:
                return cat['label']
        return None

    @staticmethod
    def generate_unique_slug(title: str) -> str:
        slug = Race.title_to_slug(title)
        original_slug = slug
        counter = 2
        while Race.objects.filter(slug=slug).exists() or RaceAlias.objects.filter(alias=slug).exists():
            slug = f'{original_slug}-{counter}'
            counter += 1
        return slug

    @staticmethod
    def title_to_slug(title: str) -> str:
        slug = re.sub(r'\s+', '-', title.strip())
        slug = re.sub(r'[^\w\-]', '', slug, flags=re.UNICODE)
        slug = re.sub(r'-+', '-', slug)
        slug = slug.strip('-')
        if not slug:
            return 'race'
        if slug.isascii() and slug.isdigit():
            slug = f'race-{slug}'
        return slug.lower()


class RaceAlias(models.Model):
    """Reserved former slug or numeric URL, always pointing to a live race."""

    alias = models.CharField(max_length=255, unique=True)
    race = models.ForeignKey(Race, on_delete=models.PROTECT, related_name='legacy_aliases')
    source_race_id = models.PositiveBigIntegerField()
    source_slug = models.CharField(max_length=255)
    source = models.CharField(max_length=20, blank=True, default='')
    source_url = models.CharField(max_length=500, blank=True, default='', db_index=True)
    external_id = models.CharField(max_length=50, blank=True, default='', db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'race_aliases'


class RaceMergeLog(models.Model):
    """Immutable pre-merge snapshots for an explicitly selected pair of IDs.

    IDs deliberately aren't foreign keys: subsequent merges must not alter or
    delete the historical evidence of what the operator combined.
    """

    source_race_id = models.PositiveBigIntegerField(unique=True)
    target_race_id = models.PositiveBigIntegerField(db_index=True)
    snapshot = models.JSONField(encoder=DjangoJSONEncoder)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'race_merge_logs'


class Review(models.Model):
    DIFFICULTY_CHOICES = [
        ('easy', '쉬움'),
        ('normal', '보통'),
        ('hard', '어려움'),
    ]

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name='reviews')
    # Legacy reviews were anonymous. Keep this nullable so those rows remain
    # visible, while every newly-created review is tied to an authenticated
    # member by ReviewCreateView.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='race_reviews',
    )
    # Only a merge service may set provenance. Imported overlapping reviews keep
    # their author, ID, content and likes while normal new reviews stay unique.
    merge_source_race_id = models.PositiveBigIntegerField(null=True, blank=True, editable=False)
    nickname = models.CharField(max_length=50, null=True, blank=True)
    rating = models.SmallIntegerField()
    comment = models.CharField(max_length=200)
    completion_time = models.CharField(max_length=20, null=True, blank=True)
    course_difficulty = models.CharField(max_length=10, choices=DIFFICULTY_CHOICES, null=True, blank=True)
    operation_satisfaction = models.SmallIntegerField(null=True, blank=True)
    recommendation_tags = models.JSONField(null=True, blank=True)
    ip_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'race_reviews'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['-created_at', '-id'], name='review_recent_idx'),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'race'],
                condition=models.Q(user__isnull=False, merge_source_race_id__isnull=True),
                name='uniq_member_review_per_race',
            ),
        ]

    def __str__(self) -> str:
        return f'{self.display_nickname}: {self.rating}star - {self.race}'

    @property
    def display_nickname(self) -> str:
        user = self.user
        if user is not None:
            try:
                nickname = user.profile.nickname
                if nickname:
                    return nickname
            except (AttributeError, ObjectDoesNotExist):
                pass
        return self.nickname or '익명'

    @property
    def like_count(self) -> int:
        return self.likes.count()


class RaceSourceConflict(models.Model):
    """One row per distinct disagreement, with repeat observations counted."""

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name='source_conflicts')
    field_name = models.CharField(max_length=64)
    source = models.CharField(max_length=32)
    source_url = models.TextField(blank=True)
    kept_source = models.CharField(max_length=32, blank=True)
    kept_value = models.JSONField(encoder=DjangoJSONEncoder, null=True)
    incoming_value = models.JSONField(encoder=DjangoJSONEncoder, null=True)
    review_id = models.BigIntegerField(null=True)
    signature = models.CharField(max_length=64)
    first_seen = models.DateTimeField(auto_now_add=True)
    last_seen = models.DateTimeField(auto_now=True)
    count = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['race', 'signature'], name='unique_race_source_conflict'),
        ]


class RacePendingChange(models.Model):
    CRAWLER_SCHEDULE_FIELDS = ('race_date', 'race_end_date', 'start_time', 'registration_start', 'registration_end', 'registration_end_time', 'gathering_time')

    FIELD_LABELS = {
        'title': '대회명',
        'status': '대회 상태',
        'race_date': '대회일',
        'race_end_date': '대회종료일',
        'period_race': '기간형 팀 대회',
        'start_time': '출발시간',
        'organizer_notices': '주최 측 공지 검토',
        'gathering_time': '집결 시간',
        'registration_end_time': '접수 마감 시각',
        'location': '장소',
        'address': '주소',
        'region': '지역',
        'distances': '종목',
        'registration_start': '접수시작일',
        'registration_end': '접수마감일',
        'registration_phases': '접수 단계',
        'official_url': '공식 URL',
        'description': '설명',
        'organizer': '주최',
        'image_path': '대표 이미지',
        'course_image_uploads': '코스 이미지',
        'course_images': '코스 이미지 링크',
        'giveaway_image_uploads': '기념품 이미지',
    }

    STATUS_LABELS = {
        'pending': '대기중',
        'approved': '승인됨',
        'rejected': '거부됨',
        'superseded': '자동 종료',
    }

    JSON_FIELDS = [
        'period_race', 'organizer_notices', 'distances', 'giveaways', 'course_images', 'giveaway_images',
        'course_image_uploads', 'giveaway_image_uploads', 'registration_phases',
    ]

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name='pending_changes')
    field_name = models.CharField(max_length=255)
    organizer_data = models.JSONField(null=True, blank=True)
    old_value = models.TextField(null=True, blank=True)
    new_value = models.TextField(null=True, blank=True)
    source = models.CharField(max_length=255, default='crawler')
    status = models.CharField(max_length=20, default='pending')
    reviewed_by = models.CharField(max_length=255, null=True, blank=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'race_pending_changes'
        ordering = ['-created_at']

    def __str__(self) -> str:
        return f'{self.race} - {self.field_label} ({self.status_display})'

    @property
    def field_label(self) -> str:
        return self.FIELD_LABELS.get(self.field_name, self.field_name)

    @property
    def status_display(self) -> str:
        return self.STATUS_LABELS.get(self.status, self.status)

    @staticmethod
    def _course_fees_only(current: Any, proposed: Any) -> bool:
        # Fee corrections can be reviewed for a protected course, provided
        # every course, start group and other detail survives unchanged.
        if not isinstance(current, list) or not isinstance(proposed, list) or len(current) != len(proposed):
            return False
        for before, after in zip(current, proposed):
            if before == after:
                continue
            if not isinstance(before, dict) or not isinstance(after, dict):
                return False
            fee = after.get('fee')
            if fee is None or after != {**before, 'fee': fee}:
                return False
        return True

    @transaction.atomic
    def approve(self, reviewed_by: str | None = None) -> bool:
        from accounts.race_changes import reviewed_race_edit

        # Crawlers and the admin must acquire locks in the same order.
        race = Race.objects.select_for_update().filter(pk=self.race_id).first()
        if not race or not RacePendingChange.objects.select_for_update().filter(
            pk=self.pk, race=race, status='pending', field_name=self.field_name, source=self.source,
            old_value=self.old_value, new_value=self.new_value,
        ).exists():
            return False
        # A proposal was reviewed against a particular stored value. Check it
        # again under the race lock before replacing any schedule or metadata.
        if self.field_name not in (*Race.CRAWLER_TRACKED_FIELDS, *self.JSON_FIELDS, 'status', 'image_path'):
            return False
        current = getattr(race, self.field_name)
        field = Race._meta.get_field(self.field_name)
        if not isinstance(field, models.Field):
            return False
        try:
            if self.field_name in self.JSON_FIELDS:
                old_value = json.loads(self.old_value) if self.old_value is not None else None
                new_value = json.loads(self.new_value) if self.new_value is not None else None
                if self.field_name in {'course_image_uploads', 'giveaway_image_uploads'}:
                    current = current or []
            else:
                old_value = field.to_python(self.old_value)
                new_value = field.to_python(self.new_value)
        except (ValidationError, ValueError, TypeError):
            return False
        # Old approval links can outlive a cancellation or an incomplete
        # scrape. Removing a course (including one of several starts sharing
        # the same name) requires a manual edit, never a crawler approval.
        unsafe = self.source in {'crawler', 'roadrun', 'official_verification'} and (
            (self.field_name in self.CRAWLER_SCHEDULE_FIELDS and race.computed_status == 'cancelled')
            or (self.field_name == 'distances' and (
                not isinstance(new_value, list)
                or not Counter(Race.distance_names(current)) <= Counter(Race.distance_names(new_value))
            ))
        )
        # A bulk approval is not an explicit edit of a protected field.
        # Recheck today's locks even if the old value still matches.
        locked = race.is_field_locked(self.field_name) and not (
            self.field_name == 'distances' and self._course_fees_only(current, new_value)
        )
        if self.field_name in {'course_images', 'course_image_uploads'}:
            locked = locked or race.is_field_locked('course_images') or race.is_field_locked('course_image_uploads')
        disabled = self.source in {'crawler', 'roadrun', 'reg_status', 'organizer', 'official_verification'} and not race.auto_update_enabled
        extra = self.organizer_data or {}
        replace_maps = self.source == 'organizer' and self.field_name == 'course_image_uploads'
        if self.source == 'organizer':
            from .services.enrichment import identity
            unsafe |= (race.computed_status in ('finished', 'cancelled') or extra.get('identity') != identity(race)
                       or self.field_name == 'registration_end' and (
                           race.is_field_locked('registration_end_time')
                           or extra.get('previous_time') != str(race.registration_end_time)))
        if replace_maps:
            from .services.enrichment import cancellation_pending, course_snapshot
            unsafe |= (not new_value or not extra.get('course_snapshot')
                       or extra['course_snapshot'] != course_snapshot(race)
                       or cancellation_pending(race) or bool(race.organizer_event_review))
        if self.source == 'organizer' and extra.get('check'):
            from .services.organizer_reviews import reviewable
            unsafe |= (not reviewable(race, self.field_name, extra['check'])
                       or (race.organizer_review or {}).get(self.field_name) != self.pk)
        if self.field_name == 'period_race':
            from .services.period_races import current as current_period
            unsafe |= self.source != 'organizer' or not current_period(race, self, new_value)
        placeholder = self.field_name in {'title', 'description'} and missing_race_text(new_value)
        if current != old_value or unsafe or locked or disabled or placeholder:
            now = timezone.now()
            RacePendingChange.objects.filter(pk=self.pk).update(
                status='superseded', reviewed_by='system', reviewed_at=now, updated_at=now,
            )
            self._clear_review(race)
            return False
        if self.source == 'organizer' and extra.get('check') and current == new_value:
            # A confirmation has no replacement value. Never clear a deadline time or reopen registration.
            from .services.field_sources import remember
            remember(race, [self.field_name], 'admin', extra['url'])
            self.status, self.reviewed_by, self.reviewed_at = 'approved', reviewed_by, timezone.now()
            self.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at'])
            self._clear_review(race)
            return True
        if self.field_name in {'race_date', 'race_end_date', 'registration_start', 'registration_end'}:
            if not isinstance(new_value, date):
                return False
            day = new_value if self.field_name == 'race_date' else race.race_date
            last = new_value if self.field_name == 'race_end_date' else (race.race_end_date or day)
            start = new_value if self.field_name == 'registration_start' else race.registration_start
            end = new_value if self.field_name == 'registration_end' else race.registration_end
            if schedule_errors(day, last, start, end):
                return False
        setattr(race, self.field_name, new_value)
        fields = [self.field_name]
        if replace_maps and race.course_images:
            # The reviewed files replace the entire gallery, including legacy links.
            race.course_images = []
            fields.append('course_images')
        if self.field_name == 'period_race':
            from .services.period_races import apply_period
            fields.extend(apply_period(race, cast(dict[str, Any], new_value)))
        if self.field_name == 'registration_end':
            race.registration_end_time = Race._meta.get_field('registration_end_time').to_python(extra.get('time'))
            fields.append('registration_end_time')
        with reviewed_race_edit(race, fields):
            race.save(update_fields=[*fields, 'updated_at'])
        from .services.field_sources import remember
        remember(race, fields, 'admin', extra.get('url') or race.source_url)
        self.status = 'approved'
        self.reviewed_by = reviewed_by
        self.reviewed_at = timezone.now()
        self.save(update_fields=['status', 'reviewed_by', 'reviewed_at', 'updated_at'])
        if self.observations.exists():
            from races.services.verification import confirm
            confirm(race, self)
        self._clear_review(race)
        return True

    def _clear_review(self, race: Race) -> None:
        if self.source == 'organizer' and self.field_name in {'distances', 'organizer_notices'}:
            from .services.enrichment import finish_fee_review
            finish_fee_review(race, self)
        review = dict(race.organizer_review or {})
        if review.get(self.field_name) == self.pk:
            review.pop(self.field_name)
            race.organizer_review = review or None
            race.save(update_fields=['organizer_review', 'updated_at'])

    @transaction.atomic
    def reject(self, reviewed_by: str | None = None) -> bool:
        race = Race.objects.select_for_update().get(pk=self.race_id)
        now = timezone.now()
        if not RacePendingChange.objects.filter(
            pk=self.pk, race_id=self.race_id, status='pending', field_name=self.field_name,
            old_value=self.old_value, new_value=self.new_value,
        ).update(status='rejected', reviewed_by=reviewed_by, reviewed_at=now, updated_at=now):
            return False
        self.status = 'rejected'
        self.reviewed_by = reviewed_by
        self.reviewed_at = self.updated_at = now
        self._clear_review(race)
        return True


class InstagramRaceReview(models.Model):
    """Preserve a decision across repeated imports of the same Instagram proposal."""

    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_EXCLUDED = 'excluded'
    STATUS_CHOICES = [
        (STATUS_PENDING, '검토 대기'),
        (STATUS_APPROVED, '승인'),
        (STATUS_EXCLUDED, '제외'),
    ]

    fingerprint = models.CharField('후보 식별값', max_length=64, unique=True)
    bucket = models.CharField('분류', max_length=16)
    payload = models.JSONField('후보 정보', default=dict)
    status = models.CharField(
        '상태', max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True,
    )
    first_seen = models.DateTimeField('최초 수집일시', auto_now_add=True)
    last_seen = models.DateTimeField('최근 수집일시', auto_now=True)
    decided_at = models.DateTimeField('처리일시', null=True, blank=True)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='+', verbose_name='처리자',
    )
    race = models.ForeignKey(
        Race, on_delete=models.SET_NULL, null=True, blank=True, related_name='+', verbose_name='대회',
    )
    decision_note = models.TextField('처리 사유', blank=True, default='')

    class Meta:
        db_table = 'instagram_race_reviews'
        verbose_name = '인스타그램 대회 검토'
        verbose_name_plural = '인스타그램 대회 검토'
        ordering = ['-last_seen', '-pk']

    def __str__(self) -> str:
        return f'인스타그램 대회 검토 #{self.pk}'


class DeviceToken(models.Model):
    token = models.CharField(max_length=255, unique=True)
    platform = models.CharField(max_length=10)
    subscribed_sports = models.JSONField(null=True, blank=True)
    subscribed_regions = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'device_tokens'

    def __str__(self) -> str:
        return f'{self.platform}: {self.token[:20]}...'


class RaceEditionAlert(models.Model):
    """One explicit next-edition email request per member and source race."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    race = models.ForeignKey(Race, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['user', 'race'], name='unique_user_race_edition_alert'),
        ]


class RaceFavorite(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='race_favorites',
    )
    race = models.ForeignKey(
        Race,
        on_delete=models.CASCADE,
        related_name='favorites',
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'race_favorites'
        unique_together = [('user', 'race')]
        indexes = [models.Index(fields=['user', '-created_at'])]

    def __str__(self) -> str:
        return f'{self.user_id} -> Race#{self.race_id}'


class RaceParticipation(models.Model):
    """A user's planning state for a curated race ("내 시즌" 타임라인).

    Distinct from RaceFavorite (단순 관심/북마크): this carries intent —
    참가 예정 여부, 뛰려는 종목(planned_codes), 시즌 메인 목표 여부.
    완주 결과는 별도(accounts.RaceRecord, race FK)로 기록한다.
    """

    STATUS_MAYBE = 'maybe'              # 관심 — 고민 중, 종목 미정
    STATUS_GOING = 'confirmed_going'    # 참가 예정 — 종목까지 확정
    STATUS_ARCHIVED = 'archived'        # 관심 해제 시 메모와 선택 코스를 보관
    STATUS_CHOICES = [
        (STATUS_ARCHIVED, '관심 해제'),
        (STATUS_MAYBE, '관심'),
        (STATUS_GOING, '참가 예정'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='race_participations',
    )
    race = models.ForeignKey(
        Race,
        on_delete=models.CASCADE,
        related_name='participations',
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_MAYBE)
    # Course codes the user intends to run (e.g. ['HM', '10K']); the frontend
    # derives these the same way it renders course labels.
    planned_codes = models.JSONField(default=list, blank=True)
    main_goal = models.BooleanField(default=False)
    note = models.CharField(max_length=200, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'race_participations'
        unique_together = [('user', 'race')]
        indexes = [models.Index(fields=['user', '-updated_at'])]

    def __str__(self) -> str:
        return f'{self.user_id} -> Race#{self.race_id} ({self.status})'


class ReviewLike(models.Model):
    """리뷰 공감 — 게시글 추천(PostLike)과 같이 IP 해시 기준으로 1인 1회."""

    review = models.ForeignKey(Review, on_delete=models.CASCADE, related_name='likes')
    ip_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'race_review_likes'
        # (review, ip_hash) 유니크 인덱스의 선행 컬럼이 review 라 개수 집계도 이걸 탄다.
        unique_together = [('review', 'ip_hash')]

    def __str__(self) -> str:
        return f'Like on Review#{self.review_id} by {self.ip_hash[:8]}...'


class RaceTimelineEvent(models.Model):
    """One milestone revision. A pending revision never hides the published one."""
    class State(models.TextChoices):
        PENDING = 'pending', '검토 대기'
        LIVE = 'approved', '승인'
        REJECTED = 'rejected', '제외'
        OLD = 'superseded', '이전 버전'

    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name='timeline_events')
    kind = models.CharField('유형', max_length=32)
    course = models.CharField('코스', max_length=80, blank=True)
    phase = models.CharField('차수', max_length=60, blank=True)
    day = models.DateField('날짜')
    at = models.TimeField('시각', null=True, blank=True)
    detail = models.CharField('조건', max_length=180, blank=True)
    source = models.URLField('출처', max_length=1000, blank=True)
    evidence = models.TextField('근거')
    state = models.CharField('상태', choices=State.choices, max_length=16, default=State.PENDING)
    baseline = models.JSONField(default=dict)
    checked_at = models.DateTimeField('마지막 확인', default=timezone.now)
    reviewed_at = models.DateTimeField('처리 시각', null=True)
    reviewer = models.CharField('처리자', max_length=160, blank=True)

    class Meta:
        verbose_name = '대회 일정 검토'
        verbose_name_plural = '대회 일정 검토'
        indexes = [models.Index(fields=['race', 'state', 'day'])]
        constraints = [models.UniqueConstraint(
            fields=['race', 'kind', 'course', 'phase'], condition=models.Q(state='approved'),
            name='unique_live_race_milestone',
        )]

    def __str__(self) -> str:
        return f'{self.race} {self.day} {self.course} {self.phase} {self.kind}'


class RaceVerification(models.Model):
    scheduled_on = models.DateField('수집 예정일', null=True)
    deferred_events = models.JSONField(default=list, blank=True)
    completed = models.BooleanField('처리 완료', default=False)
    race = models.ForeignKey(Race, on_delete=models.CASCADE, related_name='verifications')
    checked_at = models.DateTimeField('확인 시각', default=timezone.now)
    pages = models.PositiveIntegerField('문서 수')
    issues = models.JSONField('수집 및 검증 오류', default=list, blank=True)

    class Meta:
        verbose_name = verbose_name_plural = '공식 홈페이지 수집 이력'
        indexes = [models.Index(fields=['race', '-checked_at'], name='verification_latest')]


class RaceObservation(models.Model):
    change = models.ForeignKey(RacePendingChange, on_delete=models.SET_NULL, null=True, related_name='observations')
    run = models.ForeignKey(RaceVerification, on_delete=models.CASCADE, related_name='observations')
    field = models.CharField('항목', max_length=40)
    previous = models.JSONField('기존 값', null=True)
    value = models.JSONField('공식 안내')
    source = models.URLField('출처', max_length=1000)
    evidence = models.TextField('원문 근거')
    verified_at = models.DateTimeField('검증 시각', null=True)

    class Meta:
        verbose_name = verbose_name_plural = '대회 항목별 검증'
        indexes = [models.Index(fields=['field', '-verified_at'], name='verified_field_time')]
