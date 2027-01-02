from unittest.mock import patch

import httpx
from rest_framework.test import APITestCase

from accounts.models import PendingSocialLogin


class ProviderFailureTests(APITestCase):
    def login(self, provider: str) -> int:
        return self.client.post(f'/api/v1/auth/{provider}/callback/', {
            'code': 'code', 'redirect_uri': f'https://www.endurohub.kr/auth/{provider}/callback', 'state': 'state',
        }, format='json').status_code

    def test_provider_outage_is_a_login_failure_not_a_server_error(self) -> None:
        for provider in ('kakao', 'naver', 'google'):
            with (self.subTest(provider=provider),
                  patch('accounts.providers.httpx.post', side_effect=httpx.ConnectTimeout('slow'))):
                self.assertEqual(self.login(provider), 400)

    def test_malformed_provider_reply_is_a_login_failure(self) -> None:
        with patch('accounts.providers.httpx.post', return_value=httpx.Response(200, text='<html>')):
            self.assertEqual(self.login('google'), 400)

    def test_reply_without_an_account_id_never_becomes_a_shared_identity(self) -> None:
        # Naver reports failures with HTTP 200 and no profile.
        for provider in ('kakao', 'naver', 'google'):
            with (self.subTest(provider=provider),
                  patch('accounts.providers.httpx.post', return_value=httpx.Response(200, json={'access_token': 't'})),
                  patch('accounts.providers.httpx.get', return_value=httpx.Response(200, json={'message': 'error'}))):
                self.assertEqual(self.login(provider), 400)
                self.assertFalse(PendingSocialLogin.objects.exists())
