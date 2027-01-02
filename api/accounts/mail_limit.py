"""Verification mail allowance: 20 delivered mails per address in any one hour."""
import hashlib
import ipaddress
import logging

from django.conf import settings
from django.core.cache import cache
from django.http import HttpRequest

logger = logging.getLogger(__name__)
MAILS_PER_HOUR = 20
WINDOW_SECONDS = 60 * 60


class MailLimitReached(Exception):
    pass


def _client_network(request: HttpRequest) -> str:
    """The visitor's address as written by our proxies, '' when none reported it.

    Behind the Cloudflare tunnel X-Real-IP is the tunnel itself, so Cloudflare's own
    header wins. X-Forwarded-For is never used: a visitor can put anything in it.
    """
    value = request.META.get('HTTP_CF_CONNECTING_IP') or request.META.get('HTTP_X_REAL_IP') or ''
    try:
        address = ipaddress.ip_address(value.strip())
    except ValueError:
        return ''
    if address.version == 6:
        # One subscriber owns a whole /64 and could use a new address for every mail.
        return str(ipaddress.ip_network((address, 64), strict=False))
    return str(address)


def reserve_mail_slot(request: HttpRequest) -> str:
    """Take one slot and return its key, or '' when no limit can be applied."""
    network = _client_network(request)
    if not network:
        return ''
    digest = hashlib.sha256(f'{network}{settings.SECRET_KEY}'.encode()).hexdigest()
    try:
        # Each slot frees itself an hour after its own mail; add() is atomic.
        for number in range(MAILS_PER_HOUR):
            key = f'verification_mail:{digest}:{number}'
            if cache.add(key, True, timeout=WINDOW_SECONDS):
                return key
    except Exception:
        logger.exception('Failed to check the verification mail limit')
        return ''
    raise MailLimitReached


def release_mail_slot(key: str) -> None:
    """Give the slot back when the mail could not be delivered."""
    if not key:
        return
    try:
        cache.delete(key)
    except Exception:
        logger.exception('Failed to release a verification mail slot')
