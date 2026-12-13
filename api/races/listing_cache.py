"""Invalidate all permutations of cached race lists without flushing unrelated keys."""

from uuid import uuid4

from django.core.cache import cache

_GENERATION = 'public-race-list-version'


def listing_key(key: str) -> str:
    generation = cache.get_or_set(_GENERATION, lambda: uuid4().hex, timeout=None)
    return f'published-v2:{generation}:{key}'


def invalidate_listings() -> None:
    cache.set(_GENERATION, uuid4().hex, timeout=None)
