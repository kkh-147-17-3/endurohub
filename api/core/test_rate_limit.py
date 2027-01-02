import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.core.cache.backends.locmem import LocMemCache
from django.test import SimpleTestCase

from core.utils import check_rate_limit


class RateLimitTests(SimpleTestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)

    def test_attempts_up_to_the_limit_are_allowed_then_blocked(self) -> None:
        results = [check_rate_limit('ip', 'post', 2, 60) for _ in range(3)]
        self.assertEqual(results, [(True, 1), (True, 0), (False, 0)])
        self.assertEqual(check_rate_limit('other', 'post', 2, 60), (True, 1))

    def test_simultaneous_attempts_cannot_exceed_the_limit(self) -> None:
        read = LocMemCache.get

        def slow_read(*args: Any, **kwargs: Any) -> Any:
            value = read(*args, **kwargs)
            time.sleep(0.05)
            return value

        with patch.object(LocMemCache, 'get', slow_read), ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lambda _: check_rate_limit('ip', 'post', 3, 60)[0], range(8)))
        self.assertEqual(results.count(True), 3)
