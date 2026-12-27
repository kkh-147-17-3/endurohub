import json
from datetime import date, time
from io import StringIO
from typing import Any

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from races.models import Race, RacePendingChange


class ReviewDetailsTests(TestCase):
    def run_review(self, **options: Any) -> dict[str, Any]:
        result = call_command('repair_reviewed_details', stdout=StringIO(), **options)
        assert result is not None
        data: dict[str, Any] = json.loads(result.removeprefix('REVIEW_PLAN '))
        return data

    def setUp(self) -> None:
        self.race = Race.objects.create(
            pk=47, title='2026 예천군민 마스터즈', slug='2026-예천군민-마스터즈', race_date=date(2026, 3, 8),
            source='crawl', sport='running', region='경북', start_time=time(11, 30), location='예천청소년수련관',
        )

    def test_preview_masters_start_and_preserve_other_divisions(self) -> None:
        plan = self.run_review()
        self.assertIn('47', plan['updates'])
        self.assertEqual(plan['updates']['47']['after'], {'start_time': '11:35:00'})
        self.race.refresh_from_db()
        self.assertEqual(self.race.start_time, time(11, 30))
        self.assertFalse(RacePendingChange.objects.exists())

    def test_sport_reclassification_holds_if_a_member_has_a_linked_result(self) -> None:
        from django.contrib.auth.models import User
        from races.management.commands.repair_reviewed_details import REVIEW

        identity, before, _, _ = REVIEW[709]
        race = Race.objects.create(pk=709, region='전북', **identity, **before)
        Race.objects.filter(pk=race.pk).update(sport='running')
        race.records.create(user=User.objects.create_user(username='finisher'), sport='running',
                            distance='18km', duration_seconds=7200)
        self.assertNotIn('709', self.run_review()['updates'])

    def test_first_trail_day_is_not_the_sunday_edition(self) -> None:
        race = Race.objects.create(pk=709, slug='2026-쿨밸리트레일레이스-2', sport='trail_running',
                                   race_date=date(2026, 7, 18), title='2026 쿨밸리트레일레이스',
                                   distances=[{'name': '18km', 'distance_meter': 18000}],
                                   region='전북', location='장수종합경기장', source='crawl')
        Race.objects.filter(pk=race.pk).update(sport='running')
        self.run_review(apply=True, expected_preview=self.run_review()['fingerprint'])
        race.refresh_from_db()
        self.assertEqual(race.sport, 'trail_running')
        self.assertEqual(race.distances, [{'name': '18km', 'fee': 90000, 'distance_meter': 18600}])
        self.assertEqual(race.race_date, date(2026, 7, 18))

    def test_linked_course_code_prevents_replacing_the_course_list(self) -> None:
        from django.contrib.auth.models import User
        from races.management.commands.repair_reviewed_details import REVIEW

        identity, before, _, _ = REVIEW[333]
        race = Race.objects.create(pk=333, region='부산', **identity, **before)
        race.records.create(user=User.objects.create_user(username='runner'), sport='running',
                            distance='10km', course_code='10K', duration_seconds=3600)
        self.assertNotIn('333', self.run_review()['updates'])

    def test_removed_pins_do_not_keep_the_previous_venue_forecast(self) -> None:
        from races.management.commands.repair_reviewed_details import REVIEW

        identity, before, _, _ = REVIEW[708]
        race = Race.objects.create(pk=708, region='충남', weather_forecast={'temp': 7}, **identity, **before)
        self.run_review(apply=True, expected_preview=self.run_review()['fingerprint'])
        race.refresh_from_db()
        self.assertIsNone(race.weather_forecast)
        self.assertEqual(race.location, '금산세계인삼엑스포주차장')

    def test_fixed_review_only_uses_matching_editions_and_preserves_course_details(self) -> None:
        from races.management.commands.repair_reviewed_details import REVIEW

        self.assertEqual(set(REVIEW), {33, 41, 47, 86, 96, 147, 212, 283, 333, 359, 427, 437, 706, 708, 709, 799})
        for pk, (identity, before, _, _) in REVIEW.items():
            if pk != 47:
                Race.objects.create(pk=pk, region='기타', **identity, **before)
                if pk == 709:
                    # Recreate the imported classification before the title-based auto-correction.
                    Race.objects.filter(pk=pk).update(sport='running')
        plan = self.run_review()
        self.assertEqual(len(plan['updates']), len(REVIEW))
        Race.objects.filter(pk=427).update(start_time=time(8))
        self.run_review(apply=True, expected_preview=plan['fingerprint'])
        races = Race.objects.in_bulk()
        self.assertEqual(races[147].start_time, time(7, 30))
        self.assertEqual(races[147].gathering_time, time(6, 30))
        self.assertIn('광화문', races[147].location)
        self.assertIn('상암', races[147].location)
        for pk in (147, 283, 708, 41, 96):
            self.assertEqual((races[pk].latitude, races[pk].longitude, races[pk].address), (None, None, None))
        self.assertIn('구좌', races[283].location)
        self.assertIn('일출고성', races[283].location)
        jeju = races[283].distances
        assert jeju is not None
        self.assertEqual([d['start_time'] for d in jeju], ['07:30', '07:30', '08:00'])
        self.assertEqual(jeju[-1]['fee'], 40000)
        self.assertEqual(races[427].start_time, time(8))
        self.assertEqual([d['fee'] for d in (races[427].distances or [])], [70000, 70000])
        self.assertEqual([d['distance_meter'] for d in (races[427].distances or [])], [152500, 107600])
        self.assertEqual([d['distance_meter'] for d in (races[333].distances or [])], [21000, 14000, 7000])
        self.assertEqual([d['distance_meter'] for d in (races[359].distances or [])], [21098, 11000])
        self.assertIn('전문체육', races[437].title)
        self.assertIn('생활체육', races[437].slug)
        self.assertTrue((races[799].official_url or '').startswith('https://mara1080.com/event/'))
        self.assertEqual(self.run_review()['updates'], {})

    def test_review_hold_invalidates_preview_without_writes(self) -> None:
        plan = self.run_review()
        self.race.schedule_under_review = True
        self.race.save()
        with self.assertRaises(CommandError):
            self.run_review(apply=True, expected_preview=plan['fingerprint'])
        self.assertEqual(self.run_review()['updates'], {})
        self.assertFalse(self.race.pending_changes.exists())

    def test_only_the_previewed_values_are_written_once_with_evidence(self) -> None:
        plan = self.run_review()
        self.run_review(apply=True, expected_preview=plan['fingerprint'])
        self.race.refresh_from_db()
        self.assertEqual(self.race.start_time, time(11, 35))
        self.assertIsNone(self.race.gathering_time)
        assert self.race.field_sources is not None
        self.assertEqual(self.race.field_sources['start_time']['source'], 'official')
        self.assertIn('ycg.kr', self.race.field_sources['start_time']['url'])
        self.assertNotIn('47', self.run_review()['updates'])
        self.assertEqual(self.race.pending_changes.get().status, 'approved')
