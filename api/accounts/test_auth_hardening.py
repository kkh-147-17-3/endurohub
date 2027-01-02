"""로그인 감사 항목(AUTH-01~08, 16)의 서버 동작."""
import random
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from django.conf import settings
from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APITestCase

from accounts.emails import send_new_races_alert
from accounts.models import EmailVerification, PendingSocialLogin, SocialAccount, UserProfile
from accounts.providers import GoogleOAuth
from accounts.tasks import send_weekly_digest_task
from accounts.tokens import create_access_token
from accounts.views import generate_verification_code
from races.models import Race

CALLBACK = 'https://www.endurohub.kr/auth/google/callback'


@override_settings(OAUTH_REDIRECT_ORIGINS=['https://www.endurohub.kr', 'http://localhost:3000'])
class AuthHardeningTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='runner', email='verified@example.com')
        self.profile = UserProfile.objects.create(
            user=self.user, nickname='러너', email_verified=True, email_updates_opt_in=True,
        )
        self.enterContext(patch('accounts.views.track'))

    def pending(self, uid: str = 'uid', email: str = 'new@example.com') -> PendingSocialLogin:
        return PendingSocialLogin.objects.create(token=f'token-{uid}', provider='google', provider_uid=uid, email=email)

    def send(self, token: str, email: str = 'new@example.com') -> Response:
        return self.client.post('/api/v1/auth/pending/email/send/', {'pending_token': token, 'email': email}, format='json')

    def sign_in(self, uid: str = 'uid', redirect_uri: str = CALLBACK) -> Response:
        with patch('accounts.views.get_provider') as provider:
            provider.return_value.exchange_code.return_value = {'access_token': 'a'}
            provider.return_value.get_user_info.return_value = {'provider_uid': uid, 'email': 'new@example.com'}
            return self.client.post('/api/v1/auth/google/callback/', {
                'code': 'mock', 'redirect_uri': redirect_uri,
            }, format='json')

    # AUTH-02
    def test_verification_codes_do_not_follow_the_predictable_random_seed(self) -> None:
        codes = set()
        for _ in range(4):
            random.seed(7)
            codes.add(generate_verification_code())
        self.assertGreater(len(codes), 1)
        self.assertTrue(all(len(code) == 6 and code.isdigit() for code in codes))

    # AUTH-04
    def test_failed_delivery_keeps_the_verified_address_and_allows_an_immediate_retry(self) -> None:
        self.client.force_authenticate(user=self.user)
        body = {'email': 'other@example.com'}
        with patch('accounts.views.send_mail', side_effect=OSError('smtp')):
            self.assertEqual(self.client.post('/api/v1/auth/email/send/', body, format='json').status_code, 500)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.email, 'verified@example.com')
        self.assertTrue(self.profile.email_verified)
        self.assertFalse(EmailVerification.objects.exists())
        self.assertEqual(self.client.post('/api/v1/auth/email/send/', body, format='json').status_code, 200)

    def test_failed_sign_up_delivery_restores_the_address_and_allows_an_immediate_retry(self) -> None:
        pending = self.pending(email='hint@example.com')
        with patch('accounts.views.send_mail', side_effect=OSError('smtp')):
            self.assertEqual(self.send(pending.token).status_code, 500)
        pending.refresh_from_db()
        self.assertEqual((pending.email, pending.verification_code), ('hint@example.com', ''))
        self.assertEqual(self.send(pending.token).status_code, 200)

    def test_signing_in_again_does_not_bypass_the_one_minute_wait(self) -> None:
        token = self.sign_in().data['pendingToken']
        self.assertEqual(self.send(token).status_code, 200)
        token = self.sign_in().data['pendingToken']
        self.assertEqual(self.send(token).status_code, 429)
        self.assertEqual(len(mail.outbox), 1)
        PendingSocialLogin.objects.update(verification_expires_at=timezone.now() + timedelta(minutes=8, seconds=59))
        self.assertEqual(self.send(token).status_code, 200)

    def test_another_social_account_cannot_mail_the_same_address_within_a_minute(self) -> None:
        first, second = self.pending('one', ''), self.pending('two', '')
        self.assertEqual(self.send(first.token).status_code, 200)
        self.assertEqual(self.send(second.token, 'NEW@example.com').status_code, 429)
        self.assertEqual(self.send(second.token, 'someone@example.com').status_code, 200)

    def test_resending_a_code_does_not_extend_the_thirty_minute_sign_up(self) -> None:
        pending = self.pending()
        now = timezone.now()
        PendingSocialLogin.objects.update(created_at=now - timedelta(minutes=29))
        self.assertEqual(self.send(pending.token).status_code, 200)
        PendingSocialLogin.objects.update(created_at=now - timedelta(minutes=31), verification_expires_at=None)
        self.assertEqual(self.send(pending.token).status_code, 400)
        token = self.sign_in().data['pendingToken']
        self.assertEqual(self.send(token).status_code, 200)

    # AUTH-05
    def test_only_our_own_callback_address_is_accepted(self) -> None:
        allowed = [CALLBACK, 'http://localhost:3000/auth/google/callback']
        refused = [
            'https://evil.example/auth/google/callback', 'https://www.endurohub.kr.evil.example/auth/google/callback',
            'https://www.endurohub.kr/auth/kakao/callback', CALLBACK + '/../x', CALLBACK + '?next=x',
            'http://www.endurohub.kr/auth/google/callback', ['x'],
        ]
        for uri, expected in [*((u, 200) for u in allowed), *((u, 400) for u in refused)]:
            with self.subTest(uri=uri):
                login = self.client.post('/api/v1/auth/google/login/', {'redirect_uri': uri}, format='json')
                self.assertEqual(login.status_code, expected)
                if isinstance(uri, str):
                    self.assertEqual(self.sign_in(redirect_uri=uri).status_code, expected)

    # AUTH-06
    def test_cleanup_removes_only_finished_codes_and_sign_ups(self) -> None:
        now = timezone.now()

        def code(number: str, *, expires: int, used: bool, age: int) -> None:
            row = EmailVerification.objects.create(
                user=self.user, email='a@example.com', code=number, is_used=used, expires_at=now + timedelta(minutes=expires),
            )
            EmailVerification.objects.filter(pk=row.pk).update(created_at=now - timedelta(seconds=age))

        code('000001', expires=-1, used=False, age=660)
        code('000002', expires=5, used=True, age=300)
        code('000003', expires=5, used=False, age=300)
        code('000004', expires=9, used=True, age=30)  # still holds the one-minute wait
        self.pending('old')
        PendingSocialLogin.objects.update(created_at=now - timedelta(minutes=31))
        self.pending('active')

        from accounts.tasks import cleanup_expired_auth_task
        cleanup_expired_auth_task()
        self.assertEqual(set(EmailVerification.objects.values_list('code', flat=True)), {'000003', '000004'})
        self.assertEqual(list(PendingSocialLogin.objects.values_list('provider_uid', flat=True)), ['active'])
        self.assertIn('accounts.tasks.cleanup_expired_auth_task',
                      [entry['task'] for entry in settings.CELERY_BEAT_SCHEDULE.values()])

    def test_staff_pages_never_show_codes_or_sign_in_tokens(self) -> None:
        staff = User.objects.create_superuser(username='admin', email='admin@example.com')
        self.client.force_login(staff)
        code = EmailVerification.objects.create(
            user=self.user, email='a@example.com', code='918273', expires_at=timezone.now() + timedelta(minutes=5),
        )
        pending = self.pending('secret')
        social = SocialAccount.objects.create(
            user=self.user, provider='google', provider_uid='s', email='a@example.com',
            access_token='access-secret', refresh_token='refresh-secret',
        )
        PendingSocialLogin.objects.update(
            token='pending-secret', access_token='access-secret', refresh_token='refresh-secret', verification_code='918273',
        )
        for path in (
            reverse('admin:accounts_emailverification_changelist'),
            reverse('admin:accounts_emailverification_change', args=[code.pk]),
            reverse('admin:accounts_socialaccount_change', args=[social.pk]),
            reverse('admin:accounts_pendingsociallogin_changelist'),
            reverse('admin:accounts_pendingsociallogin_change', args=[pending.pk]),
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                for secret in ('918273', 'pending-secret', 'access-secret', 'refresh-secret'):
                    self.assertNotContains(response, secret)

    # AUTH-07
    def test_a_suspended_member_loses_access_immediately(self) -> None:
        auth = f'Bearer {create_access_token(self.user.pk)}'
        self.assertEqual(self.client.get('/api/v1/me/records/', HTTP_AUTHORIZATION=auth).status_code, 200)
        User.objects.update(is_active=False)
        self.assertIn(self.client.get('/api/v1/me/records/', HTTP_AUTHORIZATION=auth).status_code, (401, 403))
        self.assertIsNone(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=auth).json()['user'])

    def test_a_suspended_member_gets_no_race_mail(self) -> None:
        race = Race.objects.create(
            title='봄 마라톤', slug='spring', sport='running', race_date=timezone.localdate() + timedelta(days=30),
        )
        self.assertEqual(send_new_races_alert([race]), 1)
        send_weekly_digest_task()
        self.assertEqual(len(mail.outbox), 2)
        User.objects.update(is_active=False)
        self.assertEqual(send_new_races_alert([race]), 0)
        send_weekly_digest_task()
        self.assertEqual(len(mail.outbox), 2)

    # AUTH-08
    def test_signing_out_ends_only_the_current_session(self) -> None:
        current, other = (f'Bearer {create_access_token(self.user.pk)}' for _ in range(2))
        self.assertNotEqual(current, other)
        self.assertEqual(self.client.post('/api/v1/auth/logout/', HTTP_AUTHORIZATION=current).status_code, 200)
        self.assertIsNone(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=current).json()['user'])
        self.assertIsNotNone(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=other).json()['user'])
        self.assertEqual(self.client.post('/api/v1/auth/logout/').status_code, 200)

    def test_an_unavailable_cache_does_not_sign_everyone_out(self) -> None:
        auth = f'Bearer {create_access_token(self.user.pk)}'
        with patch('accounts.tokens.cache') as broken:
            broken.get.side_effect = broken.set.side_effect = ConnectionError('redis')
            self.assertIsNotNone(self.client.get('/api/v1/auth/me/', HTTP_AUTHORIZATION=auth).json()['user'])
            self.assertEqual(self.client.post('/api/v1/auth/logout/', HTTP_AUTHORIZATION=auth).status_code, 200)

    # AUTH-16
    def test_google_asks_for_an_account_but_not_for_consent_every_time(self) -> None:
        query = parse_qs(urlsplit(GoogleOAuth.get_authorize_url(redirect_uri=CALLBACK)).query)
        self.assertEqual(query['prompt'], ['select_account'])
        self.assertNotIn('access_type', query)
        self.assertEqual(query['scope'], ['email profile'])

    def test_known_member_still_signs_in(self) -> None:
        SocialAccount.objects.create(user=self.user, provider='google', provider_uid='known', email=self.user.email)
        self.assertIn('token', self.sign_in('known').data)
