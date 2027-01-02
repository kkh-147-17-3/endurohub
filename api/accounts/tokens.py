import hashlib
import logging
import secrets
import time

import jwt
from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

JWT_ALGORITHM = 'HS256'
JWT_ACCESS_TOKEN_LIFETIME = 60 * 60 * 24 * 7  # 7 days


def create_access_token(user_id: int) -> str:
    now = int(time.time())
    payload = {
        'user_id': user_id,
        'iat': now,
        'exp': now + JWT_ACCESS_TOKEN_LIFETIME,
        # Two sessions opened in the same second must not share one token.
        'jti': secrets.token_urlsafe(8),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=JWT_ALGORITHM)


def _revocation_key(token: str) -> str:
    return f'revoked_token:{hashlib.sha256(token.encode()).hexdigest()}'


def revoke_access_token(token: str) -> None:
    """Refuse this one session from now on. Other devices stay signed in."""
    payload = decode_access_token(token)
    if not payload:
        return
    try:
        cache.set(_revocation_key(token), True, timeout=max(1, payload['exp'] - int(time.time()) + 1))
    except Exception:
        # The browser cookie is removed either way, so signing out still works.
        logger.exception('Failed to revoke an access token')


def _is_revoked(token: str) -> bool:
    try:
        return bool(cache.get(_revocation_key(token)))
    except Exception:
        # A cache outage must not sign every member out.
        logger.exception('Failed to check access token revocation')
        return False


def decode_access_token(token: str) -> dict | None:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[JWT_ALGORITHM],
        )
    except (jwt.ExpiredSignatureError, jwt.InvalidTokenError):
        return None
    return None if _is_revoked(token) else payload
