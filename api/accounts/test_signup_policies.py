"""가입 정책: 코드 오입력 5회, IP당 시간당 20통, 관리자 계정 보호, 약관 동의 기록."""
import time
from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APITestCase

from accounts.models import EmailVerification, PendingSocialLogin, SocialAccount, UserProfile
from accounts.policies import PRIVACY_VERSION, TERMS_VERSION

AGREED: dict[str, Any] = {'terms_agreed': True, 'privacy_agreed': True}
SIGN_UP_SEND = '/api/v1/auth/pending/email/send/'
SIGN_UP_VERIFY = '/api/v1/auth/pending/email/verify/'


# These tests move the in-memory cache's clock, so they need it even where CI provides Redis.
@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class SignUpPolicyTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.enterContext(patch('accounts.views.track'))

    def pending(self, uid: str = 'uid', email: str = 'new@example.com', code: str = '123456') -> PendingSocialLogin:
        return PendingSocialLogin.objects.create(
            token=f'token-{uid}', provider='google', provider_uid=uid, email=email, verification_code=code,
            verification_expires_at=timezone.now() + timedelta(minutes=8) if code else None,
        )

    def verify(self, pending: PendingSocialLogin, code: str = '123456', **body: Any) -> Response:
        return self.client.post(SIGN_UP_VERIFY, {'pending_token': pending.token, 'code': code, **body}, format='json')

    def send(self, number: int, ip: str = '203.0.113.7', **headers: Any) -> Response:
        pending = self.pending(f'send-{number}-{ip}', '', '')
        return self.client.post(
            SIGN_UP_SEND, {'pending_token': pending.token, 'email': f'{pending.pk}@example.com'}, format='json',
            **{'HTTP_CF_CONNECTING_IP': ip, **headers},
        )

    # 코드 오입력
    def test_sign_up_code_survives_four_misses(self) -> None:
        pending = self.pending()
        for _ in range(4):
            self.assertEqual(self.verify(pending, '000000', **AGREED).status_code, 400)
        self.assertIn('token', self.verify(pending, **AGREED).data)

    def test_sign_up_code_is_discarded_on_the_fifth_miss_until_resent(self) -> None:
        pending = self.pending()
        for _ in range(5):
            response = self.verify(pending, '000000', **AGREED)
        self.assertIn('5번', response.data['errors']['code'][0])
        response = self.verify(pending, **AGREED)
        self.assertEqual(response.status_code, 400)
        self.assertIn('5번', response.data['errors']['code'][0])
        self.assertFalse(User.objects.exists())
        with patch('accounts.views.generate_verification_code', return_value='654321'):
            body = {'pending_token': pending.token, 'email': 'new@example.com'}
            self.assertEqual(self.client.post(SIGN_UP_SEND, body, format='json').status_code, 200)
        self.assertEqual(self.verify(pending, '000000', **AGREED).status_code, 400)
        self.assertIn('token', self.verify(pending, '654321', **AGREED).data)

    def test_incomplete_codes_do_not_count_as_misses(self) -> None:
        pending = self.pending()
        for _ in range(6):
            self.assertEqual(self.verify(pending, '123', **AGREED).status_code, 422)
        self.assertIn('token', self.verify(pending, **AGREED).data)

    def test_member_email_code_follows_the_same_limit(self) -> None:
        for misses, expected in ((4, 200), (5, 400)):
            with self.subTest(misses=misses):
                user = User.objects.create_user(username=f'm{misses}', email=f'm{misses}@example.com')
                UserProfile.objects.create(user=user, nickname=f'회원{misses}')
                EmailVerification.objects.create(
                    user=user, email=user.email, code='123456', expires_at=timezone.now() + timedelta(minutes=8),
                )
                self.client.force_authenticate(user=user)
                for _ in range(misses):
                    self.client.post('/api/v1/auth/email/verify/', {'code': '000000'}, format='json')
                response = self.client.post('/api/v1/auth/email/verify/', {'code': '123456'}, format='json')
                self.assertEqual(response.status_code, expected)
                if expected == 400:
                    self.assertIn('5번', response.data['errors']['code'][0])

    # 발송 제한
    def test_twentieth_mail_is_sent_and_the_twenty_first_is_refused(self) -> None:
        for number in range(20):
            # A forged X-Forwarded-For must not open a new allowance.
            self.assertEqual(self.send(number, HTTP_X_FORWARDED_FOR=f'198.51.100.{number}').status_code, 200)
        refused = self.send(20)
        self.assertEqual(refused.status_code, 429)
        self.assertIn('1시간', refused.data['error'])
        self.assertEqual(len(mail.outbox), 20)
        self.assertEqual(PendingSocialLogin.objects.latest('pk').verification_code, '')
        self.assertEqual(self.send(21, ip='203.0.113.8').status_code, 200)
        with patch('django.core.cache.backends.locmem.time.time', return_value=time.time() + 3601):
            self.assertEqual(self.send(22).status_code, 200)

    def test_member_mail_shares_the_allowance_and_keeps_the_address_when_refused(self) -> None:
        for number in range(20):
            self.send(number)
        user = User.objects.create_user(username='member', email='member@example.com')
        profile = UserProfile.objects.create(user=user, email_verified=True)
        self.client.force_authenticate(user=user)
        response = self.client.post(
            '/api/v1/auth/email/send/', {'email': 'other@example.com'}, format='json', HTTP_CF_CONNECTING_IP='203.0.113.7',
        )
        self.assertEqual(response.status_code, 429)
        user.refresh_from_db()
        profile.refresh_from_db()
        self.assertEqual((user.email, profile.email_verified), ('member@example.com', True))
        self.assertFalse(EmailVerification.objects.exists())

    def test_failed_mail_does_not_use_the_allowance(self) -> None:
        with patch('accounts.views.send_mail', side_effect=OSError('smtp')):
            for number in range(3):
                self.assertEqual(self.send(number).status_code, 500)
        for number in range(3, 23):
            self.assertEqual(self.send(number).status_code, 200)
        self.assertEqual(self.send(23).status_code, 429)

    def test_one_ipv6_household_shares_an_allowance(self) -> None:
        for number in range(20):
            self.assertEqual(self.send(number, ip=f'2001:db8:1:2::{number + 1:x}').status_code, 200)
        self.assertEqual(self.send(20, ip='2001:db8:1:2:ffff::1').status_code, 429)
        self.assertEqual(self.send(21, ip='2001:db8:1:3::1').status_code, 200)

    def test_proxy_address_is_used_without_cloudflare_and_no_address_means_no_shared_limit(self) -> None:
        for number in range(20):
            self.assertEqual(self.send(number, ip='', HTTP_X_REAL_IP='203.0.113.9').status_code, 200)
        self.assertEqual(self.send(20, ip='', HTTP_X_REAL_IP='203.0.113.9').status_code, 429)
        for number in range(21, 43):
            self.assertEqual(self.send(number, ip='').status_code, 200)

    def test_mail_is_still_sent_while_the_cache_is_down(self) -> None:
        with patch('accounts.mail_limit.cache') as broken:
            broken.add.side_effect = ConnectionError('redis')
            self.assertEqual(self.send(1).status_code, 200)

    # 관리자 계정
    def test_a_new_social_account_never_attaches_to_a_staff_account(self) -> None:
        roles: dict[str, dict[str, Any]] = {'staff': {'is_staff': True}, 'root': {'is_superuser': True}}
        for name, flags in roles.items():
            with self.subTest(name=name):
                staff = User.objects.create_user(username=name, email=f'{name}@example.com', **flags)
                pending = self.pending(name, f'{name.upper()}@example.com')
                response = self.verify(pending, **AGREED)
                self.assertEqual(response.status_code, 403)
                self.assertIn('email', response.data['errors'])
                self.assertNotIn('token', response.data)
                self.assertFalse(staff.social_accounts.exists())
                self.assertEqual(self.verify(pending, **AGREED).status_code, 400)

    def test_staff_address_known_only_from_a_linked_social_account_is_protected_too(self) -> None:
        staff = User.objects.create_user(username='staff', email='staff@example.com', is_staff=True)
        SocialAccount.objects.create(user=staff, provider='kakao', provider_uid='k', email='old@example.com')
        self.assertEqual(self.verify(self.pending('x', 'old@example.com'), **AGREED).status_code, 403)

    def test_a_member_cannot_take_over_a_staff_address(self) -> None:
        User.objects.create_user(username='staff', email='staff@example.com', is_staff=True)
        member = User.objects.create_user(username='member', email='member@example.com')
        SocialAccount.objects.create(user=member, provider='google', provider_uid='m', email=member.email)
        self.assertEqual(self.verify(self.pending('m', 'staff@example.com'), **AGREED).status_code, 403)
        member.refresh_from_db()
        self.assertEqual(member.email, 'member@example.com')

    def test_already_linked_staff_and_ordinary_members_still_connect(self) -> None:
        staff = User.objects.create_user(username='staff', email='staff@example.com', is_staff=True)
        SocialAccount.objects.create(user=staff, provider='google', provider_uid='s', email=staff.email)
        self.assertIn('token', self.verify(self.pending('s', 'staff@example.com')).data)
        member = User.objects.create_user(username='member', email='member@example.com')
        self.assertIn('token', self.verify(self.pending('n', 'member@example.com')).data)
        self.assertTrue(member.social_accounts.filter(provider_uid='n').exists())

    # 약관 동의
    def test_a_new_account_records_when_and_which_policies_were_accepted(self) -> None:
        before = timezone.now()
        self.assertIn('token', self.verify(self.pending(), **AGREED).data)
        profile = UserProfile.objects.get()
        assert profile.policies_agreed_at is not None
        self.assertTrue(before <= profile.policies_agreed_at <= timezone.now())
        self.assertEqual((profile.terms_version, profile.privacy_version), (TERMS_VERSION, PRIVACY_VERSION))

    def test_a_new_account_needs_both_agreements_but_keeps_the_code(self) -> None:
        pending = self.pending()
        for body in ({}, {'terms_agreed': True}, {'privacy_agreed': True}, {**AGREED, 'terms_agreed': 'false'}):
            for _ in range(2):
                with self.subTest(body=body):
                    response = self.verify(pending, **body)
                    self.assertEqual(response.status_code, 422)
                    self.assertIn('consent', response.data['errors'])
                    self.assertFalse(User.objects.exists())
        self.assertIn('token', self.verify(pending, **AGREED).data)

    def test_existing_members_continue_without_a_record(self) -> None:
        member = User.objects.create_user(username='member', email='new@example.com')
        self.assertIn('token', self.verify(self.pending()).data)
        profile = UserProfile.objects.get(user=member)
        self.assertIsNone(profile.policies_agreed_at)
        self.assertEqual((profile.terms_version, profile.privacy_version), (None, None))

    # 배포 전환 중에는 이전 버전이 새 컬럼을 비워 둔 채 저장한다.
    def test_codes_issued_by_the_previous_release_follow_the_same_limit(self) -> None:
        pending = self.pending()
        PendingSocialLogin.objects.update(failed_attempts=None)
        for _ in range(4):
            self.verify(pending, '000000', **AGREED)
        pending.refresh_from_db()
        self.assertEqual(pending.failed_attempts, 4)
        self.assertIn('token', self.verify(pending, **AGREED).data)

        for misses, expected in ((4, 200), (5, 400)):
            with self.subTest(misses=misses):
                user = User.objects.create_user(username=f'old{misses}', email=f'old{misses}@example.com')
                UserProfile.objects.create(user=user, nickname=f'이전{misses}')
                EmailVerification.objects.create(
                    user=user, email=user.email, code='123456', failed_attempts=None,
                    expires_at=timezone.now() + timedelta(minutes=8),
                )
                self.client.force_authenticate(user=user)
                for _ in range(misses):
                    self.client.post('/api/v1/auth/email/verify/', {'code': '000000'}, format='json')
                response = self.client.post('/api/v1/auth/email/verify/', {'code': '123456'}, format='json')
                self.assertEqual(response.status_code, expected)
