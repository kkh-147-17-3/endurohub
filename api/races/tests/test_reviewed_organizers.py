from datetime import date
from io import StringIO
import json
from typing import Any
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from races.models import Race


@patch('django.utils.timezone.localdate', new=lambda *args: date(2026, 12, 27))
class ReviewedOrganizers(TestCase):
    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        out = StringIO()
        call_command('publish_reviewed_organizers', stdout=out, **kwargs)
        return dict(json.loads(out.getvalue()))

    def test_add_only_missing_verified_races_after_preview(self) -> None:
        first = self.invoke()
        self.assertEqual(len(first['create']), 3)
        self.assertFalse(Race.objects.exists())
        existing = Race.objects.create(title='2027 울릉도 국제 트레일러닝 대회', slug='ulleung', sport='trail_running',
                                       race_date=date(2027, 7, 18), region='경북', location='울릉군', locked_fields=['title'])
        with self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=first['fingerprint'])
        self.assertEqual(Race.objects.count(), 1)
        second = self.invoke()
        self.assertEqual(len(second['create']), 2)
        self.invoke(apply=True, expected_preview=second['fingerprint'])
        existing.refresh_from_db()
        self.assertEqual(existing.location, '울릉군')
        xc = Race.objects.get(sport='cycling')
        self.assertEqual(xc.registration_start, date(2026, 11, 9))
        self.assertIsNone(xc.registration_end)
        self.assertEqual(xc.status, 'registration_closed')
        jeju = Race.objects.get(region='제주')
        self.assertEqual((jeju.race_date, jeju.race_end_date), (date(2027, 4, 8), date(2027, 4, 11)))
        self.assertFalse(self.invoke()['create'])
        self.assertEqual(Race.objects.count(), 3)
