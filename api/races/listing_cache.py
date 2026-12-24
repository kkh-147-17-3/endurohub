"""Invalidate all permutations of cached race lists without flushing unrelated keys."""

from collections.abc import Collection, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from uuid import uuid4

from django.core.cache import cache
from django.db import transaction

_GENERATION = 'public-race-list-version'
# A detail page hit must not evict every listing. Displayed view counts can
# age until the normal TTL. Edit locks and crawler flags are private.
_SKIP_FIELDS = {'view_count', 'updated_at', 'locked_fields', 'auto_update_enabled', 'field_sources'}
_batch_dirty: ContextVar[bool | None] = ContextVar('listing_batch_dirty', default=None)


def listing_key(key: str) -> str:
    generation = cache.get_or_set(_GENERATION, lambda: uuid4().hex, timeout=None)
    return f'published-v3:{generation}:{key}'


def invalidate_listings() -> None:
    cache.set(_GENERATION, uuid4().hex, timeout=None)


def _committed_change() -> None:
    if _batch_dirty.get() is None:
        invalidate_listings()
    else:
        _batch_dirty.set(True)


def listings_changed(using: str, fields: Collection[str] | None = None) -> None:
    if fields is not None and _SKIP_FIELDS.issuperset(fields):
        return
    # Django removes callbacks belonging to rolled-back savepoints. Use the
    # actual queue rather than a flag that could survive a rollback.
    connection = transaction.get_connection(using)
    if not any(callback is _committed_change for _, callback, _ in connection.run_on_commit):
        transaction.on_commit(_committed_change, using=using, robust=True)


@contextmanager
def batch_listing_changes() -> Iterator[None]:
    """Coalesce independent row commits without holding a transaction over a crawl."""
    if _batch_dirty.get() is not None:
        yield
        return
    token = _batch_dirty.set(False)
    try:
        yield
    finally:
        # Earlier rows may have committed even if a later import failed.
        dirty = _batch_dirty.get()
        _batch_dirty.reset(token)
        if dirty:
            transaction.on_commit(invalidate_listings, robust=True)
