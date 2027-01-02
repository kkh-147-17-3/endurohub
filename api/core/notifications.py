import html
import http.client
import json
import logging
import re
import socket
import ssl
import traceback
import urllib.error
import urllib.request
from threading import Thread
from typing import Any

from django.conf import settings
from django.http import HttpRequest

logger = logging.getLogger(__name__)

_MAX_MESSAGE_LENGTH = 4000
_BOT_TOKEN_RE = re.compile(r'/bot[^/\s]+')


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    """Connect over IPv4 while preserving TLS hostname verification and SNI."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        *args: Any,
        context: ssl.SSLContext | None = None,
        **kwargs: Any,
    ) -> None:
        self._ssl_context = context if context is not None else ssl.create_default_context()
        super().__init__(host, port, *args, context=self._ssl_context, **kwargs)

    def connect(self) -> None:
        infos = socket.getaddrinfo(self.host, self.port, socket.AF_INET, socket.SOCK_STREAM)
        last_error: OSError | None = None
        for family, socktype, proto, _, sockaddr in infos:
            sock = socket.socket(family, socktype, proto)
            if isinstance(self.timeout, (int, float)):
                sock.settimeout(self.timeout)
            try:
                sock.connect(sockaddr)
                break
            except OSError as exc:
                sock.close()
                last_error = exc
        else:
            raise last_error or OSError(f'No IPv4 address for {self.host}')
        self.sock = self._ssl_context.wrap_socket(sock, server_hostname=self.host)


class _IPv4HTTPSHandler(urllib.request.HTTPSHandler):
    def __init__(self, context: ssl.SSLContext | None = None) -> None:
        self._ssl_context = context if context is not None else ssl.create_default_context()
        super().__init__(context=self._ssl_context)

    def https_open(self, req: urllib.request.Request) -> http.client.HTTPResponse:
        return self.do_open(_IPv4HTTPSConnection, req, context=self._ssl_context)


# Containers without IPv6 routing fail intermittently with ENETUNREACH when
# api.telegram.org resolves to IPv6 first.
_TELEGRAM_OPENER = urllib.request.build_opener(_IPv4HTTPSHandler())


def _redact(text: str, bot_token: str) -> str:
    sanitized = _BOT_TOKEN_RE.sub('/bot<REDACTED>', text)
    if bot_token:
        sanitized = sanitized.replace(bot_token, '<REDACTED>')
    return sanitized


def _extract_description(raw_body: bytes) -> str:
    text = raw_body.decode('utf-8', errors='replace').strip()
    if not text:
        return ''
    try:
        parsed: Any = json.loads(text)
    except ValueError:
        return text[:500]
    if isinstance(parsed, dict) and parsed.get('description'):
        return str(parsed['description'])[:500]
    return text[:500]


def _truncate_escaped(text: str, limit: int) -> str:
    if limit <= 0:
        return ''
    if len(text) <= limit:
        return text
    clipped = text[:limit]
    amp = clipped.rfind('&')
    if amp != -1 and ';' not in clipped[amp:]:
        clipped = clipped[:amp]
    return clipped


def _truncate_escaped_tail(text: str, limit: int) -> str:
    if limit <= 0:
        return ''
    if len(text) <= limit:
        return text
    clipped = text[-limit:]
    semi = clipped.find(';')
    amp = clipped.find('&')
    if semi != -1 and (amp == -1 or semi < amp):
        clipped = clipped[semi + 1:]
    return clipped


def send_telegram(message: str) -> None:
    """Telegram Bot API로 메시지를 전송한다. 별도 스레드에서 비동기 실행."""
    bot_token = getattr(settings, 'TELEGRAM_BOT_TOKEN', '')
    chat_id = getattr(settings, 'TELEGRAM_CHAT_ID', '')

    if not bot_token or not chat_id:
        return

    def _send() -> None:
        url = f'https://api.telegram.org/bot{bot_token}/sendMessage'
        # Telegram 메시지 최대 4096자
        truncated = message[:_MAX_MESSAGE_LENGTH]
        payload = json.dumps({
            'chat_id': chat_id,
            'text': truncated,
            'parse_mode': 'HTML',
            'disable_web_page_preview': True,
        }).encode('utf-8')

        req = urllib.request.Request(
            url,
            data=payload,
            headers={'Content-Type': 'application/json'},
        )
        try:
            with _TELEGRAM_OPENER.open(req, timeout=5) as resp:
                raw_body = resp.read()
            parsed: Any = json.loads(raw_body.decode('utf-8', errors='replace'))
            if not isinstance(parsed, dict) or parsed.get('ok') is not True:
                desc = _redact(_extract_description(raw_body), bot_token)
                logger.warning('Telegram 알림 전송 실패: %s', desc or 'ok is not true')
        except urllib.error.HTTPError as exc:
            with exc:
                desc = _redact(_extract_description(exc.read()), bot_token)
            logger.warning(
                'Telegram 알림 전송 실패 (HTTP %s): %s',
                exc.code,
                desc or _redact(str(exc.reason), bot_token),
            )
        except Exception as exc:
            logger.warning(
                'Telegram 알림 전송 실패 (%s): %s',
                type(exc).__name__,
                _redact(str(exc), bot_token),
            )

    Thread(target=_send, daemon=True).start()


def notify_server_error(request: HttpRequest, exception: Exception) -> None:
    """500 에러 발생 시 Telegram으로 알림을 보낸다."""
    method = html.escape(request.method or '')
    path = _truncate_escaped(html.escape(request.get_full_path()), 400)
    exc_type = _truncate_escaped(html.escape(type(exception).__name__), 200)
    exc_msg = _truncate_escaped(html.escape(str(exception)), 800)

    header = (
        f'<b>500 Server Error</b>\n'
        f'<b>Method:</b> {method}\n'
        f'<b>Path:</b> <code>{path}</code>\n'
        f'<b>Exception:</b> {exc_type}: {exc_msg}\n\n'
    )
    prefix = f'{header}<pre>'
    suffix = '</pre>'
    raw_tb = traceback.format_exc()
    if len(raw_tb) > 1500:
        raw_tb = '...\n' + raw_tb[-1500:]
    tb_budget = max(_MAX_MESSAGE_LENGTH - len(prefix) - len(suffix), 0)
    escaped_tb = html.escape(raw_tb)
    if len(escaped_tb) > tb_budget:
        ellipsis = '...\n'
        tail_budget = max(tb_budget - len(ellipsis), 0)
        escaped_tb = (ellipsis + _truncate_escaped_tail(escaped_tb, tail_budget))[:tb_budget]

    send_telegram(f'{prefix}{escaped_tb}{suffix}')
