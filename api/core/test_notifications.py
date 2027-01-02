import http.client
import io
import json
import socket
import urllib.error
from typing import Any
from unittest.mock import MagicMock, patch

from django.test import RequestFactory, SimpleTestCase, override_settings

from core import notifications


class _ImmediateThread:
    def __init__(self, target: Any, daemon: bool = False) -> None:
        self._target = target

    def start(self) -> None:
        self._target()


@override_settings(TELEGRAM_BOT_TOKEN='123456:SECRET_TOKEN', TELEGRAM_CHAT_ID='999')
class TelegramNotificationTests(SimpleTestCase):
    def setUp(self) -> None:
        self.factory = RequestFactory()

    def test_notify_server_error_escapes_html_and_preserves_closing_tags(self) -> None:
        request = self.factory.get('/api/v1/races/?q=a&page=2')
        captured: list[str] = []
        with patch.object(request, 'get_full_path', return_value='/api/v1/races/?q=<script>&page=2'), \
             patch.object(notifications, 'send_telegram', side_effect=captured.append):
            try:
                raise ValueError('<QuerySet [bad]> & "x" ' + ('a' * 5000))
            except ValueError as exc:
                notifications.notify_server_error(request, exc)

        self.assertEqual(len(captured), 1)
        message = captured[0]
        self.assertLessEqual(len(message), 4000)
        self.assertIn('/api/v1/races/?q=&lt;script&gt;&amp;page=2', message)
        self.assertIn('&lt;QuerySet [bad]&gt; &amp;', message)
        self.assertNotIn('<script>', message)
        self.assertNotIn('<QuerySet', message)
        self.assertTrue(message.endswith('</pre>'))
        self.assertEqual(message.count('<pre>'), 1)
        self.assertEqual(message.count('</pre>'), 1)

    def test_send_telegram_logs_http_error_description_and_redacts_token(self) -> None:
        body = json.dumps({
            'ok': False,
            'error_code': 400,
            'description': "Bad Request: can't parse entities",
        }).encode('utf-8')
        http_err = urllib.error.HTTPError(
            url='https://api.telegram.org/bot123456:SECRET_TOKEN/sendMessage',
            code=400,
            msg='Bad Request',
            hdrs=http.client.HTTPMessage(),
            fp=io.BytesIO(body),
        )
        with patch.object(notifications, 'Thread', _ImmediateThread), \
             patch.object(notifications._TELEGRAM_OPENER, 'open', side_effect=http_err), \
             self.assertLogs('core.notifications', level='WARNING') as logs:
            notifications.send_telegram('<b>test</b>')

        output = '\n'.join(logs.output)
        self.assertIn('400', output)
        self.assertIn("can't parse entities", output)
        self.assertNotIn('SECRET_TOKEN', output)

    def test_send_telegram_warns_when_ok_is_false_on_http_200(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({
            'ok': False,
            'description': 'chat not found',
        }).encode('utf-8')
        with patch.object(notifications, 'Thread', _ImmediateThread), \
             patch.object(notifications._TELEGRAM_OPENER, 'open', return_value=response), \
             self.assertLogs('core.notifications', level='WARNING') as logs:
            notifications.send_telegram('<b>test</b>')

        output = '\n'.join(logs.output)
        self.assertIn('chat not found', output)

    def test_send_telegram_succeeds_without_warning_when_ok_is_true(self) -> None:
        response = MagicMock()
        response.__enter__.return_value = response
        response.read.return_value = json.dumps({
            'ok': True,
            'result': {'message_id': 42},
        }).encode('utf-8')
        with patch.object(notifications, 'Thread', _ImmediateThread), \
             patch.object(notifications._TELEGRAM_OPENER, 'open', return_value=response) as mock_open, \
             self.assertNoLogs('core.notifications', level='WARNING'):
            notifications.send_telegram('<b>test</b>')

        mock_open.assert_called_once()
        payload = json.loads(mock_open.call_args.args[0].data.decode('utf-8'))
        self.assertEqual(payload['chat_id'], '999')
        self.assertEqual(payload['parse_mode'], 'HTML')

    def test_ipv4_https_connection_resolves_af_inet_with_sni(self) -> None:
        mock_sock = MagicMock()
        mock_wrapped = MagicMock()
        mock_context = MagicMock()
        mock_context.wrap_socket.return_value = mock_wrapped
        conn = notifications._IPv4HTTPSConnection('api.telegram.org', 443, timeout=5, context=mock_context)
        with patch('core.notifications.socket.getaddrinfo', return_value=[
            (socket.AF_INET, socket.SOCK_STREAM, 6, '', ('149.154.166.110', 443)),
        ]) as mock_addrinfo, patch('core.notifications.socket.socket', return_value=mock_sock):
            conn.connect()

        mock_addrinfo.assert_called_once_with('api.telegram.org', 443, socket.AF_INET, socket.SOCK_STREAM)
        mock_sock.connect.assert_called_once_with(('149.154.166.110', 443))
        mock_context.wrap_socket.assert_called_once_with(mock_sock, server_hostname='api.telegram.org')
        self.assertIs(conn.sock, mock_wrapped)
