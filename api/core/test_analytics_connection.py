import threading
from unittest.mock import patch

from django.test import RequestFactory, SimpleTestCase

from core.analytics import track


class AnalyticsConnectionTests(SimpleTestCase):
    def test_background_save_closes_its_database_connection(self) -> None:
        request = RequestFactory().get('/', HTTP_USER_AGENT='Mozilla/5.0')
        for failure in (None, RuntimeError('database unavailable')):
            with (
                self.subTest(failure=failure),
                patch('core.analytics.connection') as connection,
                patch('core.analytics.AnalyticsEvent.objects.create', side_effect=failure) as create,
            ):
                before = set(threading.enumerate())
                track('race_view', request)
                for thread in set(threading.enumerate()) - before:
                    thread.join(5)
                create.assert_called_once()
                connection.close.assert_called_once_with()
