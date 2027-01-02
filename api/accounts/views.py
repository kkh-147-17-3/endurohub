import logging
import secrets
import string
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, cast

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Coalesce
from django.template.loader import render_to_string
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.analytics import track

from .courses import finish_metric, needs_course_confirmation, normalize_course_code, recorded_course
from .mail_limit import MailLimitReached, release_mail_slot, reserve_mail_slot
from .models import EmailVerification, PendingSocialLogin, RaceRecord, SocialAccount, UserProfile
from .policies import PRIVACY_VERSION, TERMS_VERSION
from .providers import OAuthError, get_provider, is_allowed_redirect_uri
from .serializers import (
    EmailSendSerializer,
    NicknameSetupSerializer,
    OnboardingSerializer,
    ProfilePreferencesSerializer,
    RaceRecordCreateSerializer,
    RaceRecordSerializer,
    RaceResultCreateSerializer,
    UserMeSerializer,
)
from .tokens import create_access_token, revoke_access_token

if TYPE_CHECKING:
    from races.models import Race, RaceParticipation

logger = logging.getLogger(__name__)
PENDING_SOCIAL_LOGIN_TTL = timedelta(minutes=30)
VERIFICATION_CODE_TTL = timedelta(minutes=10)
EMAIL_RESEND_WAIT = timedelta(minutes=1)
MAX_CODE_ATTEMPTS = 5


def coalesce_email(current_value: str, new_value: str) -> str:
    """Keep the existing email when the provider no longer returns one."""
    return (new_value or current_value or '').strip()


def generate_verification_code() -> str:
    return ''.join(secrets.choice(string.digits) for _ in range(6))


def parse_checkbox_value(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {'1', 'true', 'on', 'yes'}


def _parse_device_label(user_agent: str) -> str:
    """Best-effort 'Browser · OS' label from a User-Agent string for the email's
    request-info panel. Returns '' when nothing recognizable is found."""
    if not user_agent:
        return ''
    ua = user_agent
    browser = next(
        (
            name
            for token, name in (
                ('Edg', 'Edge'),
                ('OPR', 'Opera'),
                ('SamsungBrowser', 'Samsung Internet'),
                ('Chrome', 'Chrome'),
                ('Firefox', 'Firefox'),
                ('Safari', 'Safari'),
            )
            if token in ua
        ),
        '',
    )
    os_name = next(
        (
            name
            for token, name in (
                ('iPhone', 'iPhone'),
                ('iPad', 'iPad'),
                ('Android', 'Android'),
                ('Mac OS X', 'macOS'),
                ('Windows', 'Windows'),
                ('Linux', 'Linux'),
            )
            if token in ua
        ),
        '',
    )
    return ' · '.join(p for p in (browser, os_name) if p)


def send_verification_email(email: str, code: str, request: Request | None = None) -> None:
    now = timezone.localtime()
    expires_at = now + timedelta(minutes=10)

    context = {
        'code': code,
        'account_email': email,
        'requested_at': now.strftime('%m.%d %H:%M'),
        'expires_at_label': expires_at.strftime('%H:%M'),
        'verify_url': f'{settings.APP_URL}/auth/onboarding',
        'app_url': settings.APP_URL,
    }
    if request is not None:
        context['device_label'] = _parse_device_label(
            request.META.get('HTTP_USER_AGENT', '')
        )

    html_message = render_to_string('emails/verification_code.html', context)
    send_mail(
        subject='[EnduroHub] 이메일 인증 코드',
        message=f'인증 코드: {code}\n\n이 코드는 10분간 유효합니다.',
        html_message=html_message,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[email],
        fail_silently=False,
    )


def deliver_verification_code(email: str, code: str, request: Request) -> Response | None:
    """Mail the code inside the caller's transaction. Returns the error response, if any.

    Unless the mail is delivered the whole transaction is undone, so the verified
    address stays in place and the member can retry at once.
    """
    try:
        slot = reserve_mail_slot(request._request)
    except MailLimitReached:
        transaction.set_rollback(True)
        return Response(
            {'error': '인증 메일을 너무 많이 요청했습니다. 1시간 후에 다시 시도해주세요.'},
            status=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    try:
        send_verification_email(email, code, request=request)
    except Exception:
        release_mail_slot(slot)
        transaction.set_rollback(True)
        logger.exception('Failed to send verification email', extra={'email': email})
        return Response(
            {'error': '이메일 발송에 실패했습니다. 잠시 후 다시 시도해주세요.'},
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
    return None


def rejected_code_response(*, exhausted: bool) -> Response:
    message = (
        f'인증 코드를 {MAX_CODE_ATTEMPTS}번 잘못 입력했습니다. 코드를 다시 받아 입력해주세요.'
        if exhausted else '유효하지 않거나 만료된 인증 코드입니다.'
    )
    return Response({'errors': {'code': [message]}}, status=status.HTTP_400_BAD_REQUEST)


def belongs_to_staff(email: str, current_user: User | None) -> bool:
    """Whether the address leads to an administrator other than the one signing in."""
    staff = User.objects.filter(
        Q(is_staff=True) | Q(is_superuser=True),
        Q(email__iexact=email) | Q(social_accounts__email__iexact=email),
    )
    return (staff.exclude(pk=current_user.pk) if current_user else staff).exists()


def get_pending_social_login(request: Request, *, lock: bool = False) -> PendingSocialLogin | None:
    data = cast(dict[str, Any], request.data)
    pending_token = (
        data.get('pending_token', '').strip()
        or request.COOKIES.get('pending_social_token', '').strip()
    )
    if not pending_token:
        return None

    queryset = PendingSocialLogin.objects.select_for_update() if lock else PendingSocialLogin.objects
    return queryset.filter(
        token=pending_token,
        # Counted from the sign-in itself, so resending a code cannot extend it.
        created_at__gte=timezone.now() - PENDING_SOCIAL_LOGIN_TTL,
    ).first()


def ensure_profile(
    user: User,
    user_info: dict[str, Any],
    mark_email_verified: bool = False,
    email_updates_opt_in: bool | None = None,
) -> tuple[UserProfile, bool]:
    profile, created = UserProfile.objects.get_or_create(
        user=user,
        defaults={
            'profile_image': user_info.get('profile_image', ''),
            'email_verified': mark_email_verified,
            'email_updates_opt_in': email_updates_opt_in if email_updates_opt_in is not None else False,
        },
    )

    updated_fields: list[str] = []
    if not profile.profile_image and user_info.get('profile_image'):
        profile.profile_image = user_info['profile_image']
        updated_fields.append('profile_image')
    if mark_email_verified and not profile.email_verified:
        profile.email_verified = True
        updated_fields.append('email_verified')
    if email_updates_opt_in is not None and profile.email_updates_opt_in != email_updates_opt_in:
        profile.email_updates_opt_in = email_updates_opt_in
        updated_fields.append('email_updates_opt_in')
    if updated_fields:
        updated_fields.append('updated_at')
        profile.save(update_fields=updated_fields)

    return profile, created


def build_auth_response(
    request: Request,
    user: User,
    user_info: dict[str, Any],
    provider: str,
    is_new_user: bool,
    mark_email_verified: bool = False,
    email_updates_opt_in: bool | None = None,
) -> Response:
    profile, _ = ensure_profile(
        user,
        user_info,
        mark_email_verified=mark_email_verified,
        email_updates_opt_in=email_updates_opt_in,
    )
    jwt_token = create_access_token(user.id)

    track('auth_login', request, {
        'provider': provider,
        'is_new_user': is_new_user,
    }, user=user)

    return Response({
        'token': jwt_token,
        'user': UserMeSerializer(profile).data,
    })


class OAuthLoginView(APIView):
    """POST /api/v1/auth/{provider}/login/ — returns OAuth authorize URL."""

    def post(self, request: Request, provider: str) -> Response:
        try:
            oauth = get_provider(provider)
        except OAuthError:
            return Response(
                {'error': '지원하지 않는 소셜 로그인입니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = cast(dict[str, Any], request.data)
        redirect_uri = data.get('redirect_uri', '')
        if not redirect_uri:
            return Response(
                {'error': 'redirect_uri가 필요합니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not is_allowed_redirect_uri(provider, redirect_uri):
            return Response(
                {'error': '허용되지 않은 redirect_uri입니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        kwargs = {'redirect_uri': redirect_uri}
        if provider == 'naver':
            state = secrets.token_urlsafe(16)
            kwargs['state'] = state

        authorize_url = oauth.get_authorize_url(**kwargs)

        response_data = {'authorize_url': authorize_url}
        if provider == 'naver':
            response_data['state'] = state

        return Response(response_data)


class OAuthCallbackView(APIView):
    """POST /api/v1/auth/{provider}/callback/ — exchange code for JWT."""

    def post(self, request: Request, provider: str) -> Response:
        try:
            oauth = get_provider(provider)
        except OAuthError:
            return Response(
                {'error': '지원하지 않는 소셜 로그인입니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = cast(dict[str, Any], request.data)
        code = data.get('code', '')
        redirect_uri = data.get('redirect_uri', '')
        state = data.get('state', '')

        if not code or not redirect_uri:
            return Response(
                {'error': 'code와 redirect_uri가 필요합니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not is_allowed_redirect_uri(provider, redirect_uri):
            return Response(
                {'error': '허용되지 않은 redirect_uri입니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            # Exchange code for tokens
            kwargs = {'code': code, 'redirect_uri': redirect_uri}
            if provider == 'naver':
                kwargs['state'] = state
            token_data = oauth.exchange_code(**kwargs)

            access_token = token_data.get('access_token', '')
            refresh_token = token_data.get('refresh_token', '')

            # Get user info from provider
            user_info = oauth.get_user_info(access_token)
        except OAuthError as e:
            logger.error('OAuth error', extra={'provider': provider, 'error': str(e)})
            return Response(
                {'error': '소셜 로그인에 실패했습니다. 다시 시도해주세요.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        provider_uid = user_info['provider_uid']
        email = user_info.get('email', '').strip()

        social_account = SocialAccount.objects.filter(
            provider=provider,
            provider_uid=provider_uid,
        ).select_related('user', 'user__profile').first()

        if social_account:
            social_account.access_token = access_token
            social_account.refresh_token = refresh_token
            social_account.extra_data = user_info
            social_account.save(update_fields=[
                'access_token', 'refresh_token', 'extra_data', 'updated_at',
            ])
            user = social_account.user

            # Provider contact details can change independently of the address
            # verified here. They are only a hint for the pending verification UI.
            profile = getattr(user, 'profile', None)
            if profile is not None and profile.email_verified and user.email:
                PendingSocialLogin.objects.filter(provider=provider, provider_uid=provider_uid).delete()
                return build_auth_response(
                    request, user, user_info, provider, is_new_user=False,
                )
            email = coalesce_email(social_account.email, email)

        # Either a new social identity or one whose email we have never verified.
        # An email the provider hands us is not trusted — not even when the provider
        # says it verified it — so no account and no token comes out of here. The
        # login parks as a PendingSocialLogin and only our own code verification
        # (POST /auth/pending/email/{send,verify}/) turns it into a session. The
        # provider email travels along as a prefill hint.
        pending_token = secrets.token_urlsafe(32)
        pending_social, _ = PendingSocialLogin.objects.update_or_create(
            provider=provider,
            provider_uid=provider_uid,
            defaults={
                'token': pending_token,
                'email': email.lower(),
                'access_token': access_token,
                'refresh_token': refresh_token,
                'extra_data': user_info,
                'verification_code': '',
                'failed_attempts': 0,
                'created_at': timezone.now(),
                # verification_expires_at stays: signing in again must not reset
                # the resend wait. An empty code can never be verified.
            },
        )
        return Response({
            'pendingToken': pending_social.token,
            'email': pending_social.email,
        })


class NicknameSetupView(APIView):
    """POST /api/v1/auth/nickname/ — set nickname after first login."""
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        user = cast(User, request.user)
        serializer = NicknameSetupSerializer(data=request.data, context={'user': user})
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        nickname = serializer.validated_data['nickname']

        profile, _ = UserProfile.objects.get_or_create(
            user=user,
            defaults={'nickname': nickname},
        )
        if profile.nickname != nickname:
            profile.nickname = nickname
            profile.save(update_fields=['nickname', 'updated_at'])

        return Response({
            'success': True,
            'user': UserMeSerializer(profile).data,
        })


class EmailSendView(APIView):
    """POST /api/v1/auth/email/send/ — send verification code email."""
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        # Serialize sends and code checks on the same user. Never expose a new
        # delivery address with the previous address's verification flag.
        with transaction.atomic():
            user = User.objects.select_for_update().get(pk=cast(User, request.user).pk)
            serializer = EmailSendSerializer(data=request.data, context={'user': user})
            if not serializer.is_valid():
                return Response(
                    {'errors': serializer.errors},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            email = serializer.validated_data['email']
            if EmailVerification.objects.filter(
                user=user, created_at__gte=timezone.now() - EMAIL_RESEND_WAIT,
            ).exists():
                return Response(
                    {'error': '1분 후에 다시 시도해주세요.'},
                    status=status.HTTP_429_TOO_MANY_REQUESTS,
                )

            profile, _ = UserProfile.objects.get_or_create(user=user)
            if profile.email_verified:
                profile.email_verified = False
                profile.save(update_fields=['email_verified', 'updated_at'])
            if user.email != email:
                user.email = email
                user.save(update_fields=['email'])

            code = generate_verification_code()
            EmailVerification.objects.create(
                user=user,
                email=email,
                code=code,
                expires_at=timezone.now() + VERIFICATION_CODE_TTL,
            )

            failure = deliver_verification_code(email, code, request)
            if failure:
                return failure

        return Response({
            'success': True,
            'message': f'{email}로 인증 코드를 발송했습니다.',
        })


class PendingSocialEmailSendView(APIView):
    """POST /api/v1/auth/pending/email/send/ — verify email for pending social login."""

    @transaction.atomic
    def post(self, request: Request) -> Response:
        pending_social = get_pending_social_login(request, lock=True)
        if not pending_social:
            return Response(
                {'error': '진행 중인 소셜 로그인 정보를 찾을 수 없습니다. 다시 로그인해주세요.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        serializer = EmailSendSerializer(data=request.data, context={'allow_existing': True})
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        email = serializer.validated_data['email']
        now = timezone.now()
        # A code sent within the last minute still has over nine minutes left.
        # Another social account must not mail the same address in the meantime.
        if PendingSocialLogin.objects.filter(
            Q(pk=pending_social.pk) | Q(email__iexact=email),
            verification_expires_at__gt=now + VERIFICATION_CODE_TTL - EMAIL_RESEND_WAIT,
        ).exists():
            return Response(
                {'error': '1분 후에 다시 시도해주세요.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        code = generate_verification_code()

        pending_social.email = email
        pending_social.verification_code = code
        pending_social.failed_attempts = 0
        pending_social.verification_expires_at = now + VERIFICATION_CODE_TTL
        pending_social.save(update_fields=[
            'email', 'verification_code', 'failed_attempts', 'verification_expires_at', 'updated_at',
        ])

        failure = deliver_verification_code(email, code, request)
        if failure:
            return failure

        return Response({
            'success': True,
            'message': f'{email}로 인증 코드를 발송했습니다.',
        })


class EmailVerifyView(APIView):
    """POST /api/v1/auth/email/verify/ — verify email with code."""
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request: Request) -> Response:
        data = cast(dict[str, Any], request.data)
        code = data.get('code', '').strip()
        email_updates_opt_in = parse_checkbox_value(data.get('email_updates_opt_in'))
        if not code or len(code) != 6:
            return Response(
                {'errors': {'code': ['6자리 인증 코드를 입력해주세요.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        user = User.objects.select_for_update().get(pk=cast(User, request.user).pk)
        issued = EmailVerification.objects.filter(
            user=user,
            email=user.email,
            is_used=False,
            expires_at__gte=timezone.now(),
        ).order_by('-created_at')
        usable = issued.exclude(failed_attempts__gte=MAX_CODE_ATTEMPTS)
        verification = usable.filter(code=code).first()

        if not verification:
            # A miss counts against every code it could have matched.
            usable.order_by().update(failed_attempts=Coalesce('failed_attempts', 0) + 1)
            return rejected_code_response(exhausted=issued.exists() and not usable.exists())

        verification.is_used = True
        verification.save(update_fields=['is_used'])

        # Mark profile as verified
        profile = UserProfile.objects.get(user=user)
        updated_fields = ['updated_at']
        if not profile.email_verified:
            profile.email_verified = True
            updated_fields.append('email_verified')
        if profile.email_updates_opt_in != email_updates_opt_in:
            profile.email_updates_opt_in = email_updates_opt_in
            updated_fields.append('email_updates_opt_in')
        profile.save(update_fields=updated_fields)

        return Response({
            'success': True,
            'message': '이메일 인증이 완료되었습니다.',
            'user': UserMeSerializer(profile).data,
        })


class PendingSocialEmailVerifyView(APIView):
    """POST /api/v1/auth/pending/email/verify/ — finish social signup after email verification."""

    @transaction.atomic
    def post(self, request: Request) -> Response:
        pending_social = get_pending_social_login(request, lock=True)
        data = cast(dict[str, Any], request.data)
        email_updates_opt_in = parse_checkbox_value(data.get('email_updates_opt_in'))
        if not pending_social:
            return Response(
                {'error': '진행 중인 소셜 로그인 정보를 찾을 수 없습니다. 다시 로그인해주세요.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        code = data.get('code', '').strip()
        if not code or len(code) != 6:
            return Response(
                {'errors': {'code': ['6자리 인증 코드를 입력해주세요.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        code_is_live = bool(
            pending_social.verification_code
            and pending_social.verification_expires_at
            and pending_social.verification_expires_at >= timezone.now()
        )
        misses = pending_social.failed_attempts or 0
        if not code_is_live or pending_social.verification_code != code:
            if code_is_live:
                misses += 1
                pending_social.failed_attempts = misses
                if misses >= MAX_CODE_ATTEMPTS:
                    pending_social.verification_code = ''
                pending_social.save(update_fields=['failed_attempts', 'verification_code', 'updated_at'])
            return rejected_code_response(exhausted=misses >= MAX_CODE_ATTEMPTS)

        email = pending_social.email.strip().lower()
        if not email:
            return Response(
                {'errors': {'email': ['이메일을 먼저 입력해주세요.']}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        social_account = SocialAccount.objects.filter(
            provider=pending_social.provider,
            provider_uid=pending_social.provider_uid,
        ).select_related('user').first()
        existing_social = SocialAccount.objects.filter(email__iexact=email).select_related('user').first()
        existing_user = User.objects.filter(email__iexact=email).first()

        # An inbox is not enough to become an administrator: staff connect a social
        # account through another administrator, never by proving the address here.
        if belongs_to_staff(email, social_account.user if social_account else None):
            pending_social.verification_code = ''
            pending_social.save(update_fields=['verification_code', 'updated_at'])
            return Response(
                {'errors': {'email': ['이 이메일에는 새 소셜 계정을 연결할 수 없습니다. 다른 이메일을 사용해주세요.']}},
                status=status.HTTP_403_FORBIDDEN,
            )

        is_new_user = not (social_account or existing_social or existing_user)
        if is_new_user and not (
            parse_checkbox_value(data.get('terms_agreed')) and parse_checkbox_value(data.get('privacy_agreed'))
        ):
            return Response(
                {'errors': {'consent': ['서비스 이용약관과 개인정보 처리방침에 모두 동의해야 가입할 수 있습니다.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        if social_account:
            user = social_account.user
        elif existing_social:
            user = existing_social.user
        elif existing_user:
            user = existing_user
        else:
            user = User.objects.create_user(
                username=f'{pending_social.provider}_{pending_social.provider_uid}',
                email=email,
            )
            UserProfile.objects.create(
                user=user,
                policies_agreed_at=timezone.now(),
                terms_version=TERMS_VERSION,
                privacy_version=PRIVACY_VERSION,
            )

        if user.email != email:
            user.email = email
            user.save(update_fields=['email'])

        if not social_account:
            SocialAccount.objects.create(
                user=user,
                provider=pending_social.provider,
                provider_uid=pending_social.provider_uid,
                email=email,
                access_token=pending_social.access_token,
                refresh_token=pending_social.refresh_token,
                extra_data=pending_social.extra_data,
            )
        else:
            social_account.email = email
            social_account.access_token = pending_social.access_token
            social_account.refresh_token = pending_social.refresh_token
            social_account.extra_data = pending_social.extra_data
            social_account.save(update_fields=[
                'email', 'access_token', 'refresh_token', 'extra_data', 'updated_at',
            ])

        pending_social.delete()

        return build_auth_response(
            request,
            user,
            pending_social.extra_data,
            pending_social.provider,
            is_new_user=is_new_user,
            mark_email_verified=True,
            email_updates_opt_in=email_updates_opt_in,
        )


class MeView(APIView):
    """GET /api/v1/auth/me/ — current user info (optional auth)."""

    def get(self, request: Request) -> Response:
        if not request.user or not request.user.is_authenticated:
            return Response({'user': None})

        try:
            profile = request.user.profile
        except UserProfile.DoesNotExist:
            return Response({'user': None})

        return Response({
            'user': UserMeSerializer(profile).data,
        })


class ProfilePreferencesView(APIView):
    """POST /api/v1/auth/preferences/ — update profile preferences."""
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = ProfilePreferencesSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        try:
            profile = cast(User, request.user).profile
        except UserProfile.DoesNotExist:
            return Response(
                {'errors': {'profile': ['프로필 정보를 찾을 수 없습니다. 다시 로그인해주세요.']}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Older clients submit only the master switch. Preserve their saved choices.
        had_changes = profile.email_updates_opt_in and profile.email_race_changes
        changed = []
        for field, value in serializer.validated_data.items():
            if getattr(profile, field) != value:
                setattr(profile, field, value)
                changed.append(field)
        if not had_changes and profile.email_updates_opt_in and profile.email_race_changes:
            profile.email_changes_since = timezone.now()
            changed.append('email_changes_since')
        if changed:
            profile.save(update_fields=[*changed, 'updated_at'])

        return Response({
            'success': True,
            'message': '알림 설정이 저장되었습니다.',
            'user': UserMeSerializer(profile).data,
        })


class OnboardingView(APIView):
    """POST /api/v1/auth/onboarding/ — save preferences and trigger welcome email."""
    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        serializer = OnboardingSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        try:
            profile = cast(User, request.user).profile
        except UserProfile.DoesNotExist:
            return Response(
                {'errors': {'profile': ['프로필 정보를 찾을 수 없습니다.']}},
                status=status.HTTP_400_BAD_REQUEST,
            )

        preferred_sports = serializer.validated_data.get('preferred_sports') or []
        preferred_regions = serializer.validated_data.get('preferred_regions') or []

        updated_fields = ['onboarding_completed', 'updated_at']
        profile.onboarding_completed = True
        if preferred_sports:
            profile.preferred_sports = preferred_sports
            updated_fields.append('preferred_sports')
        if serializer.validated_data['nationwide']:
            profile.preferred_regions = []
            updated_fields.append('preferred_regions')
        elif preferred_regions:
            profile.preferred_regions = preferred_regions
            updated_fields.append('preferred_regions')

        profile.save(update_fields=updated_fields)

        # Trigger welcome email asynchronously
        if profile.email_verified and not profile.welcome_email_sent:
            try:
                from accounts.tasks import send_welcome_email_task
                send_welcome_email_task.delay(request.user.id)
            except Exception:
                logger.exception('Failed to queue welcome email for user %s', request.user.id)

        return Response({
            'success': True,
            'message': '관심사가 저장되었습니다.',
            'user': UserMeSerializer(profile).data,
        })


class RaceRecordListCreateView(APIView):
    """GET/POST /api/v1/me/records/ — list or add the current user's race records.

    POST accepts a single record object or a list of records (bulk create from
    the onboarding records step).
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from django.db.models import Prefetch
        from races.models import Race
        from races.edition_guides import PUBLIC_COURSE_FIELDS

        user = cast(User, request.user)
        records = RaceRecord.objects.filter(user=user).prefetch_related(
            Prefetch('race', queryset=Race.objects.only(*PUBLIC_COURSE_FIELDS)),
        )
        return Response({'records': RaceRecordSerializer(records, many=True).data})

    def post(self, request: Request) -> Response:
        user = cast(User, request.user)
        payload = request.data
        items = payload if isinstance(payload, list) else [payload]

        created: list[RaceRecord] = []
        first_error: Any = None
        for item in items:
            serializer = RaceRecordCreateSerializer(data=item, context={'user': user})
            if not serializer.is_valid():
                if first_error is None:
                    first_error = serializer.errors
                continue
            created.append(serializer.save())

        if not created:
            return Response(
                {'errors': first_error or {'records': ['저장할 기록이 없습니다.']}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        return Response(
            {'records': RaceRecordSerializer(created, many=True).data},
            status=status.HTTP_201_CREATED,
        )


class RaceRecordDetailView(APIView):
    """Owners can edit free-form records. Linked finishes use the race endpoint."""

    permission_classes = [IsAuthenticated]

    def put(self, request: Request, pk: str) -> Response:
        record = RaceRecord.objects.filter(
            pk=pk, user=cast(User, request.user), race__isnull=True, merge_source_race_id__isnull=True,
        ).first()
        if not record:
            return Response({'error': '직접 입력한 기록을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        serializer = RaceRecordCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response({'errors': serializer.errors}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
        fields = ['sport', 'distance', 'name', 'record_date', 'duration_seconds']
        for field in fields:
            setattr(record, field, serializer.validated_data[field])
        record.save(update_fields=[*fields, 'updated_at'])
        return Response({'record': RaceRecordSerializer(record).data})

    def delete(self, request: Request, pk: str) -> Response:
        deleted, _ = RaceRecord.objects.filter(user=cast(User, request.user), pk=pk).delete()
        if not deleted:
            return Response(
                {'error': '기록을 찾을 수 없습니다.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'success': True})


class LogoutView(APIView):
    """POST /api/v1/auth/logout/ — end the current session only."""

    def post(self, request: Request) -> Response:
        if isinstance(request.auth, str):
            revoke_access_token(request.auth)
        return Response({'success': True, 'message': '로그아웃되었습니다.'})


class MyFavoriteRacesView(APIView):
    """GET /api/v1/me/favorites/races/ — paginated list of current user's favorite races."""

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from core.pagination import StandardPagination
        from races.models import Race, RaceFavorite
        from races.serializers import RaceSerializer

        favorite_race_ids_qs = RaceFavorite.objects.filter(
            user=cast(User, request.user),
        ).order_by('-created_at').values_list('race_id', flat=True)

        favorite_ids = list(favorite_race_ids_qs)
        id_order = {race_id: idx for idx, race_id in enumerate(favorite_ids)}
        races = list(Race.objects.filter(id__in=favorite_ids))
        races.sort(key=lambda r: id_order.get(r.id, 0))

        favorite_set = set(favorite_ids)
        if request.query_params.get('all') == '1':
            # The next deadline and training goal may be on any page.
            from races.serializers import FavoriteScheduleSerializer
            data = FavoriteScheduleSerializer(races, many=True).data
            return Response({'count': len(races), 'results': data})

        paginator = StandardPagination()
        try:
            paginator.page_size = max(1, min(int(request.query_params.get('per_page') or 20), 100))
        except ValueError:
            pass
        page = paginator.paginate_queryset(races, request)
        serializer = RaceSerializer(
            page, many=True,
            context={'favorite_race_ids': favorite_set},
        )
        return paginator.get_paginated_response(serializer.data)


class MySeasonView(APIView):
    """GET /api/v1/me/season/?year=2026 — 내 시즌 타임라인 집계.

    Returns every race in the user's season for the year (관심·참가 예정·완주
    기록의 합집합) with a flat participation/result overlay merged into each
    race, plus aggregate stats. Drives /timeline on the web.
    """

    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        from races.models import Race, RaceFavorite, RaceParticipation
        from races.serializers import RaceSerializer

        today = timezone.localdate()
        try:
            year = int(request.query_params.get('year') or today.year)
        except (TypeError, ValueError):
            year = today.year
        if not 1 <= year <= 9999:
            year = today.year

        user = cast(User, request.user)
        favorite_ids = set(
            RaceFavorite.objects.filter(user=user).values_list('race_id', flat=True)
        )
        parts = {
            p.race_id: p for p in RaceParticipation.objects.filter(user=user).exclude(status=RaceParticipation.STATUS_ARCHIVED)
        }
        records = {
            r.race_id: r
            for r in RaceRecord.objects.filter(
                user=user, race__isnull=False, merge_source_race_id__isnull=True,
            )
        }

        race_ids: set[int] = {
            rid for rid in (favorite_ids | set(parts) | set(records)) if rid is not None
        }
        season = Race.objects.filter(id__in=race_ids)
        latest_date = season.order_by('-race_date').values_list('race_date', flat=True).first()
        latest_year = max(today.year, latest_date.year if latest_date else today.year)
        races = list(season.filter(race_date__year=year).order_by('race_date'))
        payload = RaceSerializer(
            races, many=True, context={'favorite_race_ids': favorite_ids}
        ).data

        out = []
        for race, data in zip(races, payload):
            data.update(self._overlay(race, parts.get(race.id), records.get(race.id), today))
            out.append(data)

        return Response({'year': year, 'latest_year': latest_year, 'races': out, 'stats': self._stats(out, today)})

    # ── overlay helpers ──────────────────────────────────────────────────
    def _overlay(
        self,
        race: "Race",
        part: "RaceParticipation | None",
        record: RaceRecord | None,
        today: date,
    ) -> dict[str, Any]:
        if record is not None:
            course = recorded_course(race, record)
            code = course.code if course else record.course_code
            return {
                'user_status': 'logged',
                'logged_code': code,
                'logged_label': record.distance,
                'course_confirmation_required': needs_course_confirmation(race, record),
                'planned_codes': [code] if code else [],
                'main_goal': part.main_goal if part else False,
                'note': part.note if part else '',
                'result': self._result(race, record),
            }
        if part is not None:
            return {
                'user_status': part.status,  # 'maybe' | 'confirmed_going'
                'planned_codes': [normalize_course_code(race, c) for c in part.planned_codes or [] if isinstance(c, str)],
                'main_goal': part.main_goal,
                'note': part.note,
                'result': None,
            }
        # Favourited only — no declared intent. Future → 관심, past → 미확인.
        return {
            'user_status': 'maybe' if (race.race_end_date or race.race_date) >= today else 'unknown',
            'planned_codes': [],
            'main_goal': False,
            'note': '',
            'result': None,
        }

    def _result(self, race: "Race", record: RaceRecord) -> dict[str, Any]:
        total = record.duration_seconds or 0
        hours, rem = divmod(total, 3600)
        minutes, seconds = divmod(rem, 60)
        time = f'{hours}:{minutes:02d}:{seconds:02d}' if hours else f'{minutes}:{seconds:02d}'
        pace = finish_metric(race, record)
        return {
            'time': time,
            'pace': pace,
            'pb': record.is_personal_best,
            'public': record.is_public,
        }

    def _stats(self, races: list[dict[str, Any]], today: date) -> dict[str, Any]:
        from datetime import date

        iso = today.isoformat()
        upcoming = [
            r for r in races
            if (r.get('race_end_date') or r['race_date']) >= iso
            and not r.get('schedule_under_review') and r.get('status') != 'cancelled'
        ]
        nxt = upcoming[0] if upcoming else None
        goal = next((r for r in upcoming if r.get('main_goal')), None) or (
            upcoming[-1] if upcoming else None
        )

        def dday(r: dict[str, Any]) -> int:
            return max(0, (date.fromisoformat(r['race_date']) - today).days)

        return {
            'total_races': len(races),
            'logged': sum(1 for r in races if r.get('user_status') == 'logged'),
            'confirmed_going': sum(1 for r in races if r.get('user_status') == 'confirmed_going'),
            'maybe': sum(1 for r in races if r.get('user_status') == 'maybe'),
            'next_race_days': dday(nxt) if nxt else None,
            'main_goal_days': dday(goal) if goal else None,
            'main_goal_name': goal['title'] if goal else None,
        }


class RaceParticipationView(APIView):
    """PUT/DELETE /api/v1/me/races/{slug}/participation/ — 관심·참가 예정 설정."""

    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def put(self, request: Request, slug: str) -> Response:
        from races.models import Race, RaceFavorite, RaceParticipation
        from races.resolution import resolve_race
        from races.serializers import RaceParticipationWriteSerializer

        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'error': '대회를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = RaceParticipationWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = cast(User, request.user)
        # The timeline's explicit '관심으로' action must also be visible and
        # removable from favorites. A note-only update is not a subscription.
        if serializer.validated_data.get('status') == RaceParticipation.STATUS_MAYBE:
            RaceFavorite.objects.get_or_create(user=user, race=race)
        part, _ = RaceParticipation.objects.update_or_create(
            user=user, race=race, defaults=serializer.validated_data,
        )
        return Response({
            'success': True,
            'participation': {
                'slug': race.slug,
                'status': part.status,
                'planned_codes': part.planned_codes,
                'main_goal': part.main_goal,
                'note': part.note,
            },
        })

    def delete(self, request: Request, slug: str) -> Response:
        from races.models import Race, RaceParticipation
        from races.resolution import resolve_race

        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'error': '대회를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        deleted, _ = RaceParticipation.objects.filter(
            user=cast(User, request.user), race=race,
        ).delete()
        if not deleted:
            return Response(
                {'error': '참가 정보를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'success': True})


class RaceResultCreateView(APIView):
    """POST/PATCH/DELETE /api/v1/me/races/{slug}/result/ — 완주 기록 등록·비공개·삭제."""

    permission_classes = [IsAuthenticated]

    def patch(self, request: Request, slug: str) -> Response:
        # Always allow withdrawing visibility, even after a schedule correction.
        from races.models import Race
        from races.resolution import resolve_race

        if request.data != {'is_public': False}:
            return Response({'error': '기록 비공개만 요청할 수 있습니다.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'error': '대회를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        updated = RaceRecord.objects.filter(
            user=cast(User, request.user), race=race, merge_source_race_id__isnull=True,
        ).update(is_public=False, updated_at=timezone.now())
        if not updated:
            return Response({'error': '기록을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({'success': True})

    def post(self, request: Request, slug: str) -> Response:
        from races.models import Race
        from races.resolution import resolve_race

        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'error': '대회를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        serializer = RaceResultCreateSerializer(
            data=request.data, context={'race': race, 'user': cast(User, request.user)},
        )
        serializer.is_valid(raise_exception=True)
        record = serializer.save()
        return Response(
            {'success': True, 'record': RaceRecordSerializer(record).data},
            status=status.HTTP_201_CREATED,
        )

    def delete(self, request: Request, slug: str) -> Response:
        from races.models import Race
        from races.resolution import resolve_race

        try:
            race = resolve_race(slug)
        except Race.DoesNotExist:
            return Response({'error': '대회를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        deleted, _ = RaceRecord.objects.filter(
            user=cast(User, request.user), race=race, merge_source_race_id__isnull=True,
        ).delete()
        if not deleted:
            return Response(
                {'error': '기록을 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND,
            )
        return Response({'success': True})
