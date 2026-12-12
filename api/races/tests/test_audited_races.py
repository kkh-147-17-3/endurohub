import json
from datetime import date, time
from io import StringIO
from typing import Any

from django.contrib.auth.models import User
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from accounts.courses import race_course_options
from races.management.commands.repair_audited_races import (
    DAEGU, DUPLICATE, GOLD, GYEONGJU, POHANG, ROMANTIC, SEOUL, SIGNATURES,
)
from races.models import Race, RaceFavorite, RaceMergeLog, Review
from races.resolution import resolve_race


class AuditedRaceTests(TestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='runner')

    @staticmethod
    def run_command(**kwargs: Any) -> dict[str, Any]:
        output = StringIO()
        call_command('repair_audited_races', stdout=output, **kwargs)
        changes: dict[str, Any] = json.loads(output.getvalue())['changes']
        return changes

    @staticmethod
    def create(slug: str, region: str, **data: Any) -> Race:
        title, day, venue = SIGNATURES[slug]
        return Race.objects.create(slug=slug, title=title, location=venue, race_date=day,
                                   region=region, sport='running', source='crawl', **data)

    def test_identity_conflicts_are_held_and_auditable(self) -> None:
        daegu = Race.objects.create(title='2027 대구 붕어빵트레일', race_date=date(2026, 12, 6),
                                    slug='2026-여수낭도트레일', sport='running', location='오월드 주차장',
                                    region='대구', source='crawl', registration_end=date(2026, 12, 5),
                                    start_time=time(9), distances=[{'name': '22km'}])
        gyeongju = self.create(GYEONGJU, '경기')
        self.assertEqual(self.run_command().keys(), {DAEGU, GYEONGJU})
        self.assertFalse(Race.objects.filter(schedule_under_review=True).exists())
        self.run_command(apply=True)
        daegu.refresh_from_db()
        gyeongju.refresh_from_db()
        self.assertEqual(daegu.sport, 'trail_running')
        self.assertEqual(daegu.race_date, date(2027, 2, 14))
        self.assertEqual(daegu.pending_changes.get(field_name='race_date').old_value, '2026-12-06')
        self.assertEqual(gyeongju.region, '경북')
        self.assertEqual(Race.objects.filter(schedule_under_review=True).count(), 2)
        self.assertFalse(Race.objects.registration_open().exists())
        self.assertEqual(self.run_command(apply=True), {})

    def test_no_reassignment_of_members_and_no_overwrite_of_manual_changes(self) -> None:
        daegu = self.create(DAEGU, '대구')
        RaceFavorite.objects.create(race=daegu, user=self.user)
        self.create(GYEONGJU, '경기', verified_at=timezone.now())
        self.create(GOLD, '경기', distances=['10km', '08:00', '11:00'], locked_fields=['distances'])
        renamed = self.create(SEOUL, '서울', distances=['37:', '20:11'])
        Race.objects.filter(pk=renamed.pk).update(title='편집한 대회')
        self.run_command(apply=True)
        daegu.refresh_from_db()
        self.assertTrue(daegu.schedule_under_review)
        self.assertEqual(daegu.race_date, date(2026, 12, 6))
        self.assertEqual(Race.objects.get(slug=GYEONGJU).region, '경기')
        self.assertEqual(Race.objects.get(slug=GOLD).distances, ['10km', '08:00', '11:00'])
        renamed.refresh_from_db()
        self.assertEqual(renamed.distances, ['37:', '20:11'])

    def test_modified_courses_and_manual_sources_are_not_replaced(self) -> None:
        manual = self.create(GYEONGJU, '경기')
        Race.objects.filter(pk=manual.pk).update(source='manual')
        self.create(SEOUL, '서울', distances=[{'name': '37:', 'fee': 78000}, {'name': '20:11'}])
        self.create(GOLD, '경기', distances=[{'name': '10km', 'start_time': '09:15'}, '08:00', '11:00'])
        self.create(ROMANTIC, '서울', distances=['21.0975km', '10km', '5km', '32', {'name': 'km', 'cutoff': '5h'}])
        self.assertEqual(self.run_command(apply=True), {})
        manual.refresh_from_db()
        self.assertEqual(manual.region, '경기')

    def test_course_repairs_preserve_fees_and_keep_both_waves_selectable(self) -> None:
        seoul = self.create(SEOUL, '서울', distances=[{'name': '37:'}, {'name': '20:11'}])
        gold = self.create(GOLD, '경기', distances=[{'name': '10km', 'fee': 30000}, '08:00', '11:00'])
        other = self.create(ROMANTIC, '서울', distances=[
            {'name': '21.0975km'}, {'name': '10km'}, {'name': '5km'}, {'name': '32', 'fee': 50000}, {'name': 'km'}])
        self.assertEqual(set(self.run_command(apply=True)), {SEOUL, GOLD, ROMANTIC})
        for race in [seoul, gold, other]:
            race.refresh_from_db()
        self.assertEqual(Race.distance_names(seoul.distances), ['37km', '20km', '11km', '5km', '3km'])
        self.assertEqual([d['start_time'] for d in gold.distances or []], ['08:00', '11:00'])
        self.assertEqual([d['fee'] for d in gold.distances or []], [30000, 30000])
        self.assertEqual(len({code for code, _ in race_course_options(gold)}), 2)
        self.assertEqual((other.distances or [])[-1], {'name': '32km', 'distance_meter': 32000, 'fee': 50000})
        self.assertEqual(self.run_command(apply=True), {})

    def pohang(self, slug: str) -> Race:
        return self.create(slug, '경북', start_time=time(8), official_url='https://www.energyrun.co.kr/',
                           registration_end=date(2026, 7, 20) if slug == POHANG else date(2026, 8, 31),
                           organizer='매일신사' if slug == DUPLICATE else '매일신문사',
                           distances=[{'name': n, 'fee': 35000} for n in ['21.0975km', '10km', '5km']])

    def test_merge_keeps_bookmarks_reviews_old_slug_and_both_source_dates(self) -> None:
        canonical = self.pohang(POHANG)
        duplicate = self.pohang(DUPLICATE)
        favorite = RaceFavorite.objects.create(user=self.user, race=duplicate)
        review = Review.objects.create(user=self.user, race=duplicate, comment='즐거운 대회였습니다', rating=5)
        self.run_command(apply=True)
        self.run_command(merge_pohang=True)
        self.assertEqual(Race.objects.count(), 2)
        self.run_command(merge_pohang=True, apply=True)
        canonical.refresh_from_db()
        review.refresh_from_db()
        favorite.refresh_from_db()
        self.assertIsNone(canonical.registration_end)
        self.assertEqual(Race.objects.count(), 1)
        self.assertEqual(favorite.race_id, canonical.pk)
        self.assertEqual(review.race_id, canonical.pk)
        self.assertEqual(resolve_race(DUPLICATE), canonical)
        snapshot = RaceMergeLog.objects.get().snapshot
        self.assertEqual(snapshot['source']['registration_end'], '2026-08-31')
        self.assertEqual(snapshot['target']['registration_end'], '2026-07-20')
        self.assertEqual(self.run_command(merge_pohang=True, apply=True), {})

    def test_merge_rejects_stale_preview_and_rolls_back_other_edits(self) -> None:
        self.pohang(POHANG)
        self.pohang(DUPLICATE)
        self.create(GYEONGJU, '경기')
        Race.objects.filter(slug=DUPLICATE).update(official_url='https://example.org/')
        with self.assertRaises(CommandError):
            self.run_command(merge_pohang=True, apply=True)
        self.assertEqual(Race.objects.count(), 3)
        self.assertEqual(Race.objects.get(slug=GYEONGJU).region, '경기')
