"""Admin-only REST API for inline race editing and image management.

Auth: `Authorization: Bearer <ADMIN_SECRET>`. The SvelteKit `/admin` UI
proxies browser requests through its own server endpoints, validates the
`admin_token` cookie, then forwards here with the bearer header.
크롤러(crawler-worker)도 같은 bearer 인증으로 이 API를 사용한다.
"""
from decimal import Decimal
from urllib.parse import urljoin

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone
from rest_framework import serializers as drf_serializers
from rest_framework import status
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from typing import Any, cast

from accounts.race_changes import reviewed_race_edit

from .image_utils import delete_upload, get_webp_path, process_image, save_upload
from .models import Race, RaceAlias, race_text_errors, schedule_errors
from .resolution import resolve_race
from .serializers import RaceSerializer
from .services.field_sources import is_roadrun, owner, remember
from .services.course_refresh import review_course_maps
from .services.period_races import PeriodRace, queue_period
from .services.organizer_reviews import CHECK_FIELDS, queue_checks
from .services.enrichment import (
    calendar_detail, cancellation_pending, conditional_event, course_audit, course_snapshot, enrichment_url,
    generic_gift, identity, matches_target, merge_official, pending_cancellations, queue_image_review, same_registration,
)


class IsAdminBearer(BasePermission):
    message = 'Admin authorization required.'

    def has_permission(self, request: Request, view: APIView) -> bool:
        secret = getattr(settings, 'ADMIN_SECRET', '')
        if not secret:
            return False
        auth: str = request.META.get('HTTP_AUTHORIZATION', '')
        if not auth.startswith('Bearer '):
            return False
        return auth[7:] == secret


EDITABLE_FIELDS = [
    'title', 'slug', 'sport', 'edition',
    'race_date', 'race_end_date', 'start_time',
    'location', 'address', 'latitude', 'longitude', 'region',
    'registration_start', 'registration_end', 'registration_phases',
    'distances', 'giveaways',
    'official_url', 'recap_url', 'ai_summary',
    'status', 'description',
    'organizer', 'organizer_contact', 'organizer_email',
    'course_surface', 'course_difficulty', 'aid_stations', 'timing_method', 'parking',
    'auto_update_enabled', 'locked_fields',
]


class RaceAdminEditSerializer(drf_serializers.ModelSerializer[Race]):
    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        errors = race_text_errors(attrs)
        # A PATCH can change just one boundary of an existing date range.
        if {'race_date', 'race_end_date', 'registration_start', 'registration_end'}.intersection(attrs):
            errors.update(schedule_errors(
                attrs.get('race_date', getattr(self.instance, 'race_date', None)),
                attrs.get('race_end_date', getattr(self.instance, 'race_end_date', None)),
                attrs.get('registration_start', getattr(self.instance, 'registration_start', None)),
                attrs.get('registration_end', getattr(self.instance, 'registration_end', None)),
            ))
        if errors:
            raise drf_serializers.ValidationError(errors)
        return attrs

    def validate_slug(self, value: str) -> str:
        try:
            Race.validate_public_slug(value)
        except DjangoValidationError as exc:
            raise drf_serializers.ValidationError(exc.message_dict['slug']) from exc
        aliases = RaceAlias.objects.filter(alias=value)
        if self.instance is not None:
            aliases = aliases.exclude(race_id=self.instance.pk)
        if aliases.exists():
            raise drf_serializers.ValidationError('다른 대회의 이전 URL은 재사용할 수 없습니다.')
        return value

    class Meta:
        model = Race
        fields = EDITABLE_FIELDS
        extra_kwargs = {
            **{f: {'required': False} for f in EDITABLE_FIELDS},
            'latitude': {'required': False, 'min_value': Decimal('-90'), 'max_value': Decimal('90')},
            'longitude': {'required': False, 'min_value': Decimal('-180'), 'max_value': Decimal('180')},
        }


def _get_race(slug: str) -> Race:
    return resolve_race(slug)


class RaceAdminListView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminBearer]

    def get(self, request: Request) -> Response:
        q = (request.query_params.get('q') or '').strip()
        per_page = max(1, min(int(request.query_params.get('per_page') or 50), 200))
        page = max(1, int(request.query_params.get('page') or 1))

        qs = Race.objects.all()
        if q:
            qs = qs.by_name(q)

        total = qs.count()
        offset = (page - 1) * per_page
        items = qs.order_by('-race_date')[offset:offset + per_page]

        return Response({
            'races': [
                {
                    'id': r.id,
                    'slug': r.slug,
                    'title': r.title,
                    'sport': r.sport,
                    'sport_label': r.sport_label,
                    'race_date': r.race_date.isoformat() if r.race_date else None,
                    'region': r.region,
                    'location': r.location,
                    'image_src_thumb': r.image_src_thumb,
                    'is_verified': r.is_verified,
                }
                for r in items
            ],
            'total': total,
            'page': page,
            'per_page': per_page,
        })


def _missing_enrich_fields(race: Race, *, official: bool = False) -> list[str]:
    """보강(enrich) 크롤러가 채울 수 있는 누락 필드 목록. locked_fields 는 제외."""
    locked = set(race.locked_fields or [])
    missing = []
    if 'distances' not in locked:
        if official or not Race.distance_names(race.distances):
            missing.append('distances')
        elif not any(isinstance(d, dict) and d.get('fee') is not None
                     for d in race.distances or []):
            missing.append('fee')
    if 'giveaways' not in locked and (not race.giveaways or (
            official and any(isinstance(g, str) and generic_gift(g) for g in race.giveaways))):
        missing.append('giveaways')
    if (not race.course_images and not race.course_image_uploads
            and not locked.intersection({'course_images', 'course_image_uploads'})):
        missing.append('course_images')
    if (official and not race.giveaway_images and not race.giveaway_image_uploads
            and not locked.intersection({'giveaway_images', 'giveaway_image_uploads'})):
        missing.append('giveaway_images')
    return missing


class RaceAdminEnrichTargetsView(APIView):
    """보강 크롤러용 — 아직 안 끝났고 URL이 있으며 누락 필드가 있는 대회 목록."""

    authentication_classes = []
    permission_classes = [IsAdminBearer]

    def get(self, request: Request) -> Response:
        limit = max(1, min(int(request.query_params.get('limit') or 500), 1000))
        today = timezone.localdate()
        not_finished = (
            Q(race_end_date__gte=today) |
            Q(race_end_date__isnull=True, race_date__gte=today)
        )
        has_url = (
            (Q(official_url__isnull=False) & ~Q(official_url='')) |
            (Q(source_url__isnull=False) & ~Q(source_url=''))
        )
        qs = (
            Race.objects.filter(not_finished)
            .filter(has_url)
            .filter(auto_update_enabled=True)
            .annotate(cancelling=Exists(pending_cancellations().filter(race_id=OuterRef('pk'))))
            .order_by('race_date')
        )
        if ids := request.query_params.get('ids'):
            tokens = ids.split(',')
            if len(tokens) > 100 or not all(t.isdecimal() and len(t) <= 18 for t in tokens):
                return Response(status=status.HTTP_400_BAD_REQUEST)
            qs = qs.filter(pk__in=[int(t) for t in tokens])
        targets: list[dict[str, Any]] = []
        for race in qs.iterator():
            official = (request.query_params.get('version') == '2' and bool(race.official_url)
                        and not is_roadrun(race.official_url))
            if race.computed_status == 'cancelled' or (race.schedule_under_review and not official):
                continue
            missing = _missing_enrich_fields(race, official=official)
            refresh = (official and request.query_params.get('schedule') == '1'
                       and not race.verified_at and race.source != 'manual')
            if refresh and owner(race, 'location') != 'admin':
                missing.append('location')
            if (refresh and not race.schedule_under_review and not race.registration_phases
                    and not {'registration_end','registration_end_time','start_time','gathering_time','status'}.issubset(
                        race.locked_fields or [])):
                missing.append('schedule')
            audit = course_audit(race) if request.query_params.get('version') == '2' and not race.cancelling else None
            # The organizer can replace a map without any change to our local files.
            course_refresh = course_snapshot(race) if official and not race.cancelling else None
            links = ([urljoin(settings.APP_URL, url) for url in race._resolve_image_urls(race.course_images)]
                     if course_refresh and race.course_images else [])
            if not missing and not audit and not course_refresh:
                continue
            report = race.collection_report or {}
            known_media = report.get('media') if official and report.get('identity') == identity(race) else None
            targets.append({
                **({'previous_media': known_media} if known_media else {}),
                **({'course_audit': audit} if audit else {}),
                **({'course_refresh': course_refresh} if course_refresh else {}),
                **({'course_links': links} if links else {}),
                **({'calendar_detail': guide} if official and (guide := calendar_detail(race)) else {}),
                'identity': identity(race) if official else None,
                'id': race.id,
                'slug': race.slug,
                'title': race.title,
                'sport': race.sport,
                'sport_label': race.sport_label,
                'race_date': race.race_date.isoformat() if race.race_date else None,
                'location': race.location,
                'schedule_under_review': race.schedule_under_review,
                'registration_start': race.registration_start,
                'registration_end': race.registration_end,
                'race_end_date': race.race_end_date,
                'start_time': race.start_time,
                'giveaways': race.giveaways,
                'official_url': enrichment_url(race) if official else race.official_url,
                'source_url': race.source_url,
                'distances': race.distances,
                'locked_fields': list(race.locked_fields or []),
                'missing': missing,
            })
            if len(targets) >= limit:
                break
        return Response({'targets': targets})


class ImageAudit(drf_serializers.Serializer):
    token = drf_serializers.CharField(max_length=64)
    exclude = drf_serializers.ListField(child=drf_serializers.IntegerField(min_value=0))


class CourseAuditView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminBearer]

    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        serializer = ImageAudit(data=request.data)
        serializer.is_valid(raise_exception=True)
        race = Race.objects.select_for_update().filter(slug=slug).first()
        values = serializer.validated_data
        if not race or not queue_image_review(race, values['token'], set(values['exclude'])):
            return Response(status=status.HTTP_409_CONFLICT)
        return Response({'review': bool(values['exclude'])})


class CourseRefresh(drf_serializers.Serializer):
    token = drf_serializers.CharField(max_length=64)
    identity = drf_serializers.CharField(max_length=64)
    detail_url = drf_serializers.URLField(max_length=500)
    images = drf_serializers.ListField(child=drf_serializers.ImageField(), min_length=1, max_length=20)
    link_digests = drf_serializers.ListField(
        child=drf_serializers.RegexField(r'^[a-f0-9]{64}$'), required=False,
    )


class CourseRefreshView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminBearer]

    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        serializer = CourseRefresh(data=request.data)
        serializer.is_valid(raise_exception=True)
        race = Race.objects.select_for_update().filter(slug=slug).first()
        values = serializer.validated_data
        if (not race or not matches_target(race, values['identity'], values['detail_url'])
                or course_snapshot(race) != values['token'] or cancellation_pending(race)
                or race.organizer_event_review):
            return Response(status=status.HTTP_409_CONFLICT)
        return Response({'review': review_course_maps(race, values)})


class FeeOption(drf_serializers.Serializer):
    name = drf_serializers.CharField(max_length=100)
    price = drf_serializers.IntegerField(min_value=1000, max_value=2000000)
    general = drf_serializers.BooleanField()
    giveaways = drf_serializers.ListField(child=drf_serializers.CharField(max_length=60), max_length=12, required=False)


class StartWave(drf_serializers.Serializer):
    name = drf_serializers.CharField(max_length=30)
    time = drf_serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$')


class ObservedCourse(drf_serializers.Serializer):
    start_time = drf_serializers.RegexField(r'^(?:[01]\d|2[0-3]):[0-5]\d$', required=False)
    waves = drf_serializers.ListField(child=StartWave(), required=False, allow_empty=False, max_length=20)
    selectable_days = drf_serializers.ListField(
        child=drf_serializers.DateField(), required=False, min_length=2, max_length=31)
    repeat_entry_allowed = drf_serializers.BooleanField(required=False)
    fee_options = drf_serializers.ListField(child=FeeOption(), max_length=40, allow_empty=False, required=False)
    cutoff = drf_serializers.CharField(max_length=40, required=False)
    name = drf_serializers.CharField(max_length=30)
    fee = drf_serializers.IntegerField(min_value=1000, max_value=2000000, required=False)


    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if days := attrs.get('selectable_days'):
            if days != sorted(set(days)):
                raise drf_serializers.ValidationError('참가일은 중복 없이 날짜순이어야 합니다.')
            attrs['selectable_days'] = [str(day) for day in days]
        elif attrs.get('repeat_entry_allowed'):
            raise drf_serializers.ValidationError('선택할 수 있는 참가일을 확인해 주세요.')
        if (waves := attrs.get('waves')) and ('start_time' in attrs or len({w['name'] for w in waves}) != len(waves)):
            raise drf_serializers.ValidationError('그룹별 출발 정보를 확인해 주세요.')
        return attrs


class OrganizerAttempt(drf_serializers.Serializer):
    url = drf_serializers.URLField(max_length=1000)
    reason = drf_serializers.CharField(max_length=60)
    length = drf_serializers.IntegerField(min_value=0)
    status = drf_serializers.IntegerField(min_value=0, max_value=599, required=False)
    frames = drf_serializers.IntegerField(min_value=0, required=False)
    links = drf_serializers.IntegerField(min_value=0, required=False)
    posters = drf_serializers.IntegerField(min_value=0, required=False)
    evidence = drf_serializers.CharField(max_length=280, required=False)


class MediaCheck(drf_serializers.Serializer):
    field = drf_serializers.ChoiceField(choices=['course_images', 'giveaway_images', 'giveaways', 'schedule', 'artwork'])
    stage = drf_serializers.ChoiceField(choices=['download', 'decode', 'model', 'cache', 'text'])
    result = drf_serializers.ChoiceField(choices=[
        'IMAGE_DOWNLOAD_FAILED', 'IMAGE_DECODE_FAILED', 'IMAGE_MODEL_FAILED', 'IMAGE_REJECTED',
        'NOT_ANNOUNCED', 'PENDING_REVIEW', 'COLLECTED',
    ])
    version = drf_serializers.CharField(max_length=160)
    digest = drf_serializers.RegexField(r'^[a-f0-9]{64}$', required=False)
    url = drf_serializers.RegexField(r'^(?:https?://[^/?#@\s]+(?:/[^?#\s]*)?|inline:[a-f0-9]{64})$',
                                    max_length=900, allow_blank=True)


class OrganizerCheck(drf_serializers.Serializer):
    code = drf_serializers.ChoiceField(choices=list(CHECK_FIELDS))
    summary = drf_serializers.CharField(max_length=500)
    sources = drf_serializers.ListField(child=drf_serializers.URLField(max_length=1000), min_length=1, max_length=4)
    start = drf_serializers.RegexField(r'^\d{4}-\d{2}-\d{2}$', required=False, allow_null=True)
    end = drf_serializers.RegexField(r'^\d{4}-\d{2}-\d{2}$', required=False, allow_null=True)


class OfficialObservation(drf_serializers.Serializer):
    course_refresh = drf_serializers.CharField(max_length=64, required=False)
    race_end_date = drf_serializers.DateField(required=False)
    period_race = PeriodRace(required=False)
    conditional_fees = drf_serializers.BooleanField(required=False)
    corroborating_url = drf_serializers.URLField(max_length=500, required=False)
    checks = drf_serializers.ListField(child=OrganizerCheck(), required=False, max_length=12)
    media = drf_serializers.ListField(child=MediaCheck(), required=False, max_length=24)
    trace = drf_serializers.ListField(child=OrganizerAttempt(), required=False, max_length=32)
    location = drf_serializers.CharField(max_length=100, required=False)
    provisional_date = drf_serializers.BooleanField(required=False)
    cancellation = drf_serializers.CharField(max_length=300, required=False)
    report = drf_serializers.DictField(child=drf_serializers.CharField(max_length=80), required=False)
    fee_conflicts = drf_serializers.ListField(child=drf_serializers.CharField(max_length=30), required=False, max_length=20)
    review_notices = drf_serializers.ListField(child=drf_serializers.CharField(max_length=300), required=False, max_length=10)
    sources = drf_serializers.ListField(child=drf_serializers.URLField(max_length=1000), required=False, max_length=20)
    registration_state = drf_serializers.ChoiceField(choices=['open','closed'], required=False)
    notice = drf_serializers.CharField(max_length=500, required=False)
    notice_url = drf_serializers.URLField(max_length=500, required=False)
    gathering_time = drf_serializers.TimeField(required=False)
    start_time = drf_serializers.TimeField(required=False)
    registration_end = drf_serializers.DateField(required=False)
    registration_end_time = drf_serializers.TimeField(required=False)
    identity = drf_serializers.CharField(max_length=64)
    detail_url = drf_serializers.URLField(max_length=500)
    distances = drf_serializers.ListField(child=ObservedCourse(), required=False, max_length=20)
    giveaways = drf_serializers.ListField(
        child=drf_serializers.CharField(max_length=30), required=False, max_length=10,
    )


class RaceEnrichmentView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminBearer]

    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        serializer = OfficialObservation(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        race = Race.objects.select_for_update().filter(slug=slug).first()
        if (not race or not matches_target(race, values['identity'], values['detail_url'])
                or ('notice_url' in values and not matches_target(race, values['identity'], values['notice_url']))):
            return Response(status=status.HTTP_409_CONFLICT)
        if any('selectable_days' in row and (str(race.race_date) != row['selectable_days'][0] or 'race_end_date' in values)
               for row in values.get('distances', [])):
            return Response(status=status.HTTP_409_CONFLICT)
        if 'race_end_date' in values and (values['race_end_date'] - race.race_date).days != 1:
            return Response(status=status.HTTP_409_CONFLICT)
        if values.get('conditional_fees') and not conditional_event(race, values):
            return Response(status=status.HTTP_409_CONFLICT)
        if corroboration := values.get('corroborating_url'):
            if (not matches_target(race, values['identity'], corroboration)
                    or not same_registration(values['detail_url'], corroboration)
                    or values['detail_url'].split('#', 1)[0] == corroboration.split('#', 1)[0]
                    or values.get('location') != race.location):
                return Response(status=status.HTTP_409_CONFLICT)
        checks = values.get('checks', [])
        evidence = [url for check in checks for url in check['sources']]
        if checks and ('report' not in values or any(
            not matches_target(race, values['identity'], url) for url in evidence
        ) or not same_registration(values['detail_url'], *evidence)):
            return Response(status=status.HTTP_409_CONFLICT)
        if entry := values.get('period_race'):
            if 'report' not in values or checks or not queue_period(race, entry):
                return Response(status=status.HTTP_409_CONFLICT)
        queue_checks(race, checks)
        allowed = set(_missing_enrich_fields(race, official=True))
        # Venue corrections change the identity. Only renew a still-current gallery.
        gallery = values.pop('course_refresh', None)
        renew = gallery and gallery == course_snapshot(race)
        changed = [] if 'report' in values else merge_official(race, values, allowed)
        saved = [f for f in changed if f not in ('official_evidence','organizer_review','registration_status_checked_at')]
        pending = list(race.pending_changes.filter(status='pending').values_list('field_name',flat=True))
        if 'report' in values:
            fields = dict(values['report'])
            for check in checks:
                field = CHECK_FIELDS[check['code']]
                if fields.get(field) in (None, 'NO_CANDIDATE', 'UNCHANGED'):
                    fields[field] = 'PENDING_REVIEW' if field in pending else check['code']
            if 'period_race' in pending:
                fields['period_race'] = 'PENDING_REVIEW'
            Race.objects.filter(pk=race.pk).update(collection_report={
                'checked': timezone.now().isoformat(), 'fields': fields,
                'url': values['detail_url'], 'sources': values.get('sources', []),
                'notice': values.get('notice'), 'review': values.get('review_notices', []),
                'pending': pending, 'trace': values.get('trace', []),
                'identity': identity(race), 'media': values.get('media', []), 'checks': checks,
            })
        confirmed = 'official_evidence' in changed and not values.get('provisional_date', False)
        return Response({'changed': saved, 'pending': pending, 'confirmed': confirmed,
                         **({'course_refresh': course_snapshot(race)} if renew and 'location' in changed else {}),
                         'identity': identity(race)})


def _admin_payload(race: Race) -> dict[str, Any]:
    """Race detail plus admin-only image upload paths (not exposed publicly)."""
    data: dict[str, Any] = dict(RaceSerializer(race, context={'admin': True}).data)
    data['course_image_uploads'] = _resolve_uploads(race.course_image_uploads)
    data['giveaway_image_uploads'] = _resolve_uploads(race.giveaway_image_uploads)
    data['locked_fields'] = list(race.locked_fields or [])
    data['auto_update_enabled'] = race.auto_update_enabled
    data['crawler_tracked_fields'] = list(Race.CRAWLER_TRACKED_FIELDS)
    return data


def _resolve_uploads(paths: list[str] | None) -> list[dict[str, str]]:
    paths = paths or []
    return [
        {'path': p, 'url': f"{settings.STORAGE_URL}{get_webp_path(p)}"}
        for p in paths
    ]


class RaceAdminDetailView(APIView):
    authentication_classes = []
    permission_classes = [IsAdminBearer]

    def get(self, request: Request, slug: str) -> Response:
        try:
            race = _get_race(slug)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(_admin_payload(race))

    @transaction.atomic
    def patch(self, request: Request, slug: str) -> Response:
        try:
            race = Race.objects.select_for_update().get(pk=_get_race(slug).pk)
        except Race.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = RaceAdminEditSerializer(race, data=request.data, partial=True)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        # The crawler uses the same bearer token. Only the authenticated web
        # editor marks its PATCH as reviewed, independently of payload fields.
        reviewed = request.headers.get('X-EnduroHub-Editor') == 'admin'
        if not reviewed:
            # Older enrichment workers echo the locks seen before fetching
            # external pages. Only the editor may change the current lock set.
            serializer.validated_data.pop('locked_fields', None)
            protected = (any(owner(race, name) in {'admin', 'official', 'official_notice'}
                             for name in serializer.validated_data)
                         or race.pending_changes.filter(
                             status='pending', field_name__in=serializer.validated_data.keys(),
                         ).exists())
            if protected or not race.auto_update_enabled:
                return Response(
                    {'detail': '자동 편집이 잠긴 항목입니다. 대회 편집 화면에서 직접 수정해 주세요.'},
                    status=status.HTTP_409_CONFLICT,
                )
        edited_fields = [name for name, value in serializer.validated_data.items()
                         if reviewed and getattr(race, name, None) != value]
        try:
            with reviewed_race_edit(race, serializer.validated_data.keys() if reviewed else ()):
                serializer.save()
        except DjangoValidationError as exc:
            errors = exc.message_dict if hasattr(exc, 'message_dict') else {'non_field_errors': exc.messages}
            return Response({'errors': errors}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        except IntegrityError:
            # The model transaction has already rolled back an overlapping edit.
            return Response(
                {'errors': {'slug': ['다른 대회와 URL이 충돌하여 변경하지 않았습니다.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # 사용자가 locked_fields 자체를 명시적으로 보내지 않았다면, 이번에 편집한
        # 필드 중 크롤러 추적 대상을 자동으로 보호 처리.
        if reviewed and 'locked_fields' not in serializer.validated_data:
            edited = list(serializer.validated_data.keys())
            newly_locked = race.lock_fields_for_edit(edited)
            if newly_locked:
                race.save(update_fields=['locked_fields', 'updated_at'])

        if edited_fields:
            remember(race, edited_fields, 'admin')
        race.refresh_from_db()
        return Response(_admin_payload(race))


class RaceAdminImageView(APIView):
    """POST: upload N images. DELETE: remove one by path. PUT: reorder."""

    authentication_classes = []
    permission_classes = [IsAdminBearer]

    KIND_CONFIG = {
        'course': {'field': 'course_image_uploads', 'subdir': 'races/course'},
        'giveaway': {'field': 'giveaway_image_uploads', 'subdir': 'races/giveaway'},
    }

    def _resolve(self, slug: str, kind: Any) -> tuple[Race | None, dict[str, str] | None, Response | None]:
        try:
            race = _get_race(slug)
        except Race.DoesNotExist:
            return None, None, Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
        cfg = self.KIND_CONFIG.get(kind)
        if not cfg:
            return None, None, Response(
                {'errors': {'kind': ['kind must be one of: course, giveaway']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return race, cfg, None

    @transaction.atomic
    def post(self, request: Request, slug: str) -> Response:
        data = cast("dict[str, Any]", request.data)
        kind = data.get('kind') or request.query_params.get('kind')
        race, cfg, err = self._resolve(slug, kind)
        if err:
            return err
        race = cast(Race, race)
        cfg = cast("dict[str, str]", cfg)

        race = Race.objects.select_for_update().get(pk=race.pk)
        if request.headers.get('X-EnduroHub-Enrich') == '2':
            if (not matches_target(race, data.get('identity', ''), data.get('detail_url', ''))
                    or cancellation_pending(race) or race.organizer_event_review
                    or f'{kind}_images' not in _missing_enrich_fields(race, official=True)):
                return Response(status=status.HTTP_409_CONFLICT)
        files = request.FILES.getlist('images')
        if not files:
            return Response(
                {'errors': {'images': ['이미지를 한 개 이상 업로드해주세요.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        if len(files) > 20:
            return Response(
                {'errors': {'images': ['한 번에 최대 20장까지 업로드할 수 있습니다.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        existing = list(getattr(race, cfg['field']) or [])
        new_paths: list[str] = []
        for f in files:
            rel = save_upload(f, subdir=cfg['subdir'])
            process_image(rel)
            new_paths.append(rel)

        setattr(race, cfg['field'], existing + new_paths)
        race.save(update_fields=[cfg['field'], 'updated_at'])
        if request.headers.get('X-EnduroHub-Enrich') == '2':
            remember(race, [cfg['field']], 'official', data.get('detail_url'))
        elif request.headers.get('X-EnduroHub-Editor') == 'admin':
            remember(race, [cfg['field']], 'admin')
        race.refresh_from_db()
        return Response(
            {'images': self._serialize_images(race, cfg)},
            status=status.HTTP_201_CREATED,
        )

    @transaction.atomic
    def delete(self, request: Request, slug: str) -> Response:
        data = cast("dict[str, Any]", request.data)
        kind = request.query_params.get('kind') or data.get('kind')
        path = request.query_params.get('path') or data.get('path')
        race, cfg, err = self._resolve(slug, kind)
        if err:
            return err
        race = cast(Race, race)
        cfg = cast("dict[str, str]", cfg)
        if not path:
            return Response(
                {'errors': {'path': ['path is required']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        race = Race.objects.select_for_update().get(pk=race.pk)
        existing = list(getattr(race, cfg['field']) or [])
        if path not in existing:
            return Response(
                {'errors': {'path': ['Not found in this race.']}},
                status=status.HTTP_404_NOT_FOUND,
            )
        existing.remove(path)
        setattr(race, cfg['field'], existing)
        race.save(update_fields=[cfg['field'], 'updated_at'])
        transaction.on_commit(lambda: delete_upload(path))
        race.refresh_from_db()
        return Response({'images': self._serialize_images(race, cfg)})

    @transaction.atomic
    def put(self, request: Request, slug: str) -> Response:
        data = cast("dict[str, Any]", request.data)
        kind = data.get('kind')
        paths = data.get('paths')
        race, cfg, err = self._resolve(slug, kind)
        if err:
            return err
        race = cast(Race, race)
        cfg = cast("dict[str, str]", cfg)
        if not isinstance(paths, list):
            return Response(
                {'errors': {'paths': ['paths must be an array']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        race = Race.objects.select_for_update().get(pk=race.pk)
        existing = set(getattr(race, cfg['field']) or [])
        if set(paths) != existing:
            return Response(
                {'errors': {'paths': ['paths must contain exactly the existing image paths']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        setattr(race, cfg['field'], list(paths))
        race.save(update_fields=[cfg['field'], 'updated_at'])
        race.refresh_from_db()
        return Response({'images': self._serialize_images(race, cfg)})

    @staticmethod
    def _serialize_images(race: Race, cfg: dict[str, str]) -> list[dict[str, str]]:
        paths = getattr(race, cfg['field']) or []
        return [
            {'path': p, 'url': f"{settings.STORAGE_URL}{get_webp_path(p)}"}
            for p in paths
        ]
