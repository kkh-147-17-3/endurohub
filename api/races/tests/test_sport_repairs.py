from datetime import date
from io import StringIO
import json
from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from races.models import Race, RaceParticipation


@patch('django.utils.timezone.localdate', new=lambda *args: date(2026, 12, 27))
class SportRepairs(TestCase):
    def test_yeosu_preserves_only_confirmed_course_and_prevents_reimport(self) -> None:
        url = 'https://www.speedagency.kr/more.html?game_code=120'
        course = {'name': '메디오폰도 (84.9km)', 'fee': 60000, 'distance_meter': 84900}
        mixed = [course, *[{'name': f'{n}K', 'distance_meter': n * 1000} for n in (16, 27, 40)]]
        race = Race.objects.create(id=788, title='제13회 여수시장배 여자만 메디오폰도', sport='cycling',
                                   race_date=date(2027, 3, 27), region='전남', location='여수', slug='yeosu',
                                   source='official_organizer', source_url=url, official_url=url,
                                   registration_start=date(2026, 12, 10), registration_end=date(2026, 12, 29),
                                   distances=mixed)
        preview = self.invoke(yeosu_courses_only=True)
        race.refresh_from_db()
        self.assertEqual(race.distances, mixed)
        self.assertIsNone(preview['create'])
        self.assertEqual(preview['updates'].get('788'), {'distances': [course]})
        Race.objects.filter(pk=race.pk).update(locked_fields=['distances'])
        with self.assertRaises(CommandError):
            self.invoke(yeosu_courses_only=True, apply=True, expected_preview=preview['fingerprint'])
        Race.objects.filter(pk=race.pk).update(locked_fields=[], distances=mixed + [{'name': '추가'}])
        self.assertFalse(self.invoke(yeosu_courses_only=True)['updates'])
        Race.objects.filter(pk=race.pk).update(distances=mixed)
        plan = RaceParticipation.objects.create(race=race, user=User.objects.create(username='rider'),
                                                planned_codes=['16K'])
        self.assertEqual(self.invoke(yeosu_courses_only=True)['held'], {'788': 'linked_course'})
        with self.assertRaises(CommandError):
            self.invoke(yeosu_courses_only=True, apply=True, expected_preview=preview['fingerprint'])
        self.assertFalse(race.pending_changes.exists())
        RaceParticipation.objects.filter(pk=plan.pk).update(planned_codes=['84.9K'])
        self.invoke(yeosu_courses_only=True, apply=True, expected_preview=preview['fingerprint'])
        race.refresh_from_db()
        self.assertEqual(race.distances, [course])
        self.assertEqual(race.registration_end, date(2026, 12, 29))
        self.assertTrue(race.is_field_locked('distances'))
        self.assertEqual(json.loads(race.pending_changes.get(field_name='distances').old_value or ''), mixed)
        self.assertNotIn('788', self.invoke(yeosu_courses_only=True)['updates'])

    def test_goseong_only_confirmed_fields_and_no_duplicate(self) -> None:
        preview = self.invoke()
        self.assertFalse(Race.objects.exists())
        self.invoke(apply=True, expected_preview=preview['fingerprint'])
        race = Race.objects.get(sport='cycling')
        self.assertEqual((race.race_date, race.region, race.status),
                         (date(2027, 4, 3), '경남', 'registration_closed'))
        self.assertIsNone(race.registration_start)
        self.assertIsNone(race.registration_end)
        self.assertTrue(race.is_field_locked('registration_start'))
        assert race.distances is not None
        self.assertEqual([row['fee'] for row in race.distances], [70000, 70000])
        self.assertIsNone(self.invoke()['create'])
        self.invoke(apply=True, expected_preview=self.invoke()['fingerprint'])
        self.assertEqual(Race.objects.count(), 1)

    def test_yeosu_close_is_derived_from_confirmed_deadline(self) -> None:
        url = 'https://www.speedagency.kr/more.html?game_code=120'
        race = Race.objects.create(id=788, title='제13회 여수시장배 여자만 메디오폰도', sport='cycling',
                                   race_date=date(2027, 3, 27), region='전남', location='여수', slug='yeosu',
                                   source='official_organizer', source_url=url, official_url=url,
                                   registration_start=date(2026, 12, 10), registration_end=date(2026, 12, 15),
                                   status='registration_closed')
        self.invoke(apply=True, expected_preview=self.invoke()['fingerprint'])
        race.refresh_from_db()
        self.assertEqual(race.registration_end, date(2026, 12, 29))
        self.assertIsNone(race.status)
        self.assertEqual(race.computed_status, 'registration_open')
        self.assertNotIn('788', self.invoke()['updates'])

    def invoke(self, **options: Any) -> dict[str, Any]:
        out = StringIO()
        call_command('repair_sport_races', stdout=out, **options)
        return dict(json.loads(out.getvalue()))

    def test_trails_require_reviewed_preview_and_matching_source(self) -> None:
        race = Race.objects.create(id=782, title='장수트레일레이스 Fall with 노스페이스', sport='running',
                                   race_date=date(2027, 9, 25), region='전북', location='장수', slug='fall',
                                   source='crawl', source_url='http://www.roadrun.co.kr/schedule/view.php?no=41998')
        Race.objects.filter(pk=782).update(sport='running')
        preview = self.invoke()
        race.refresh_from_db()
        self.assertEqual(race.sport, 'running')
        self.assertIn('782', preview['updates'])
        Race.objects.filter(pk=782).update(locked_fields=['sport'])
        with self.assertRaises(CommandError):
            self.invoke(apply=True, expected_preview=preview['fingerprint'])
        self.assertNotIn('782', self.invoke()['updates'])
        Race.objects.filter(pk=782).update(locked_fields=[])
        self.invoke(apply=True, expected_preview=self.invoke()['fingerprint'])
        race.refresh_from_db()
        self.assertEqual(race.sport, 'trail_running')
        self.assertNotIn('782', self.invoke()['updates'])
