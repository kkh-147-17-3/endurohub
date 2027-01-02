from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIRequestFactory, APITestCase, force_authenticate

from accounts.models import EmailVerification, PendingSocialLogin, SocialAccount, UserProfile
from accounts.views import EmailSendView


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class NotificationAddressTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='runner', email='verified@example.com')
        self.profile = UserProfile.objects.create(
            user=self.user, email_verified=True, email_updates_opt_in=True, email_race_changes=True,
        )
        self.social = SocialAccount.objects.create(
            user=self.user, provider='google', provider_uid='example-uid', email=self.user.email,
        )
        self.enterContext(patch('accounts.views.track'))
        self.enterContext(patch('accounts.views.create_access_token', return_value='test-token'))

    def callback(self, email: str) -> dict[str, object]:
        with patch('accounts.views.get_provider') as provider:
            provider.return_value.exchange_code.return_value = {'access_token': 'refreshed'}
            provider.return_value.get_user_info.return_value = {
                'provider_uid': self.social.provider_uid, 'email': email,
            }
            result = self.client.post('/api/v1/auth/google/callback/', {
                'code': 'mock', 'redirect_uri': 'https://www.endurohub.kr/auth/google/callback',
            }, format='json')
        self.assertEqual(result.status_code, 200)
        return dict(result.data)

    def test_verified_sign_in_keeps_selected_address_while_refreshing_tokens(self) -> None:
        for email in ('provider@example.com', ''):
            result = self.callback(email)
            self.assertIn('token', result)
            self.social.refresh_from_db()
            self.user.refresh_from_db()
            self.assertEqual(self.social.access_token, 'refreshed')
            self.assertEqual(self.social.email, 'verified@example.com')
            self.assertEqual(self.user.email, 'verified@example.com')
        self.assertFalse(PendingSocialLogin.objects.exists())

    def test_unverified_social_login_still_uses_provider_address_as_hint(self) -> None:
        self.profile.email_verified = False
        self.profile.save()
        result = self.callback('suggested@example.com')
        self.assertNotIn('token', result)
        self.assertEqual(result['email'], 'suggested@example.com')
        self.assertEqual(PendingSocialLogin.objects.get().email, 'suggested@example.com')
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, 'verified@example.com')

    def test_throttled_send_preserves_address_and_verification(self) -> None:
        self.client.force_authenticate(user=self.user)
        EmailVerification.objects.create(
            user=self.user, email=self.user.email, code='123456',
            expires_at=timezone.now() + timedelta(minutes=10), is_used=True,
        )
        response = self.client.post('/api/v1/auth/email/send/', {'email': 'other@example.com'}, format='json')
        self.assertEqual(response.status_code, 429)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.email, 'verified@example.com')
        self.assertTrue(self.profile.email_verified)
        self.assertFalse(mail.outbox)

    def test_failure_to_save_code_rolls_back_address_and_verification(self) -> None:
        request = APIRequestFactory().post('/api/v1/auth/email/send/', {'email': 'other@example.com'}, format='json')
        force_authenticate(request, user=self.user)
        with patch.object(EmailVerification.objects, 'create', side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):
                EmailSendView.as_view()(request)
        self.user.refresh_from_db()
        self.profile.refresh_from_db()
        self.assertEqual(self.user.email, 'verified@example.com')
        self.assertTrue(self.profile.email_verified)
        self.assertFalse(mail.outbox)

    def test_previous_address_code_cannot_verify_current_address(self) -> None:
        self.client.force_authenticate(user=self.user)
        previous = EmailVerification.objects.create(
            user=self.user, email=self.user.email, code='123456',
            expires_at=timezone.now() + timedelta(minutes=10),
        )
        EmailVerification.objects.filter(pk=previous.pk).update(created_at=timezone.now() - timedelta(minutes=2))
        with patch('accounts.views.generate_verification_code', return_value='654321'):
            response = self.client.post('/api/v1/auth/email/send/', {'email': 'new@example.com'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(mail.outbox[0].to, ['new@example.com'])
        url = '/api/v1/auth/email/verify/'
        self.assertEqual(self.client.post(url, {'code': previous.code}, format='json').status_code, 400)
        self.profile.refresh_from_db()
        self.assertFalse(self.profile.email_verified)
        payload = {'code': '654321', 'email_updates_opt_in': True}
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 200)
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.email_verified)
        self.assertTrue(self.profile.email_race_changes)
        self.assertEqual(self.profile.user.email, 'new@example.com')
