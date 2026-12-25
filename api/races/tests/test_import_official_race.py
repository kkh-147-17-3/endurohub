from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from typing import Any
from unittest import skipUnless
from unittest.mock import patch

from django.core.management import call_command, CommandError
from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from races.models import Race, RaceAlias
from races.services.official_import import import_scheduled
from races.tasks import notify_race_review, process_official_races


class OfficialRaceImportTests(TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'preview.json'
        self.day = timezone.localdate() + timedelta(days=30)
        self.url = 'https://www.kjaq.kr/41/123'
        self.item: dict[str, Any] = {
            'organizer': '수영연맹', 'source_url': self.url, 'sources': [self.url],
            'event': {
                'title': '제주 마스터즈 수영대회', 'discipline': 'swimming',
                'event_date': self.day.isoformat(), 'region': '제주', 'location': '제주수영장',
                'event_evidence': '대회 일자', 'amateur_evidence': '일반부 누구나',
                'distances': [{'name': '1km', 'fee': 10000}],
                'registration_status': 'sold_out', 'registration_status_evidence': '접수 마감',
            },
            'matches': [], 'changes': {},
        }

    def write(self, bucket: str = 'new', status: str = 'ok') -> str:
        data = json.dumps([bucket, self.item], sort_keys=True, ensure_ascii=False).encode()
        approval = sha256(data).hexdigest()[:20]
        report = {
            'source': 'official_organizers', 'db_write': False, 'checked_at': timezone.now().isoformat(),
            'status': status, 'new': [], 'changes': [], bucket: [dict(self.item, approval_id=approval)],
        }
        self.path.write_text(json.dumps(report, ensure_ascii=False), encoding='utf-8')
        return approval

    def run_command(self, approval: str, apply: bool = False) -> str:
        out = StringIO()
        call_command('import_official_race', str(self.path), approve=approval, apply=apply, stdout=out)
        return out.getvalue()

    def existing(self) -> Race:
        race = Race.objects.create(
            title=self.item['event']['title'], slug='keep', sport='swimming', source='crawl',
            official_url=self.url + '/?utm_source=foo', race_date=self.day, region='제주', location='기존',
        )
        self.item['matches'] = [{
            'id': race.pk, 'title': race.title, 'slug': race.slug,
            'raceDate': race.race_date.isoformat(), 'sport': race.sport,
        }]
        self.item['changes'] = {
            'location': {'old': race.location, 'new': '제주수영장'},
            'status': {'old': 'upcoming', 'new': 'registration_closed'},
            'distances': {'old': None, 'new': self.item['event']['distances']},
        }
        return race

    def test_create_needs_apply_and_replay_does_not_create_a_second_race(self) -> None:
        approval = self.write(status='partial')
        self.assertIn('dry-run', self.run_command(approval))
        self.assertFalse(Race.objects.exists())
        self.run_command(approval, True)
        self.assertIn('already applied', self.run_command(approval, True))
        race = Race.objects.get()
        self.assertEqual(race.source_url, self.url)
        assert race.field_sources is not None
        self.assertEqual(race.field_sources['official_url']['source'], 'official')
        self.assertEqual(race.field_sources['distances']['url'], self.url)
        self.assertEqual(race.sport, 'swimming')
        self.assertEqual(race.status, 'registration_closed')
        assert race.distances is not None
        self.assertEqual(race.distances[0]['distance_meter'], 1000)

    def test_rejects_other_buckets_failed_report_and_tampering(self) -> None:
        for bucket in ('duplicates', 'unchanged', 'review', 'excluded'):
            with self.assertRaises(CommandError):
                self.run_command(self.write(bucket), True)
        with self.assertRaises(CommandError):
            self.run_command(self.write(status='failed'), True)
        approval = self.write()
        self.path.write_text(self.path.read_text().replace('제주수영장', '서울수영장'))
        with self.assertRaises(CommandError):
            self.run_command(approval, True)
        self.assertFalse(Race.objects.exists())

    def test_disallows_untrusted_source_and_invalid_dates(self) -> None:
        for source in ('https://www.kjaq.kr.evil.org/', 'https://rocknrun.kr/race', 'http://www.kjaq.kr/'):
            self.item.update(source_url=source, sources=[source])
            with self.assertRaises(CommandError):
                self.run_command(self.write(), True)
        self.item.update(source_url=self.url, sources=[self.url])
        self.item['event']['registration_end'] = (self.day + timedelta(days=1)).isoformat()
        with self.assertRaises(CommandError):
            self.run_command(self.write(), True)
        self.assertFalse(Race.objects.exists())

    def test_recent_duplicate_and_merged_source_block_creation(self) -> None:
        approval = self.write()
        race = self.existing()
        Race.objects.update(official_url=None)
        with self.assertRaises(CommandError):
            self.run_command(approval, True)
        Race.objects.update(title='다른 제목')
        RaceAlias.objects.create(alias='old', source_race_id=999, race=race, source_url=self.url + '/')
        with self.assertRaises(CommandError):
            self.run_command(approval, True)
        self.assertEqual(Race.objects.count(), 1)

    def test_changes_preserve_identity_and_replay_is_a_no_op(self) -> None:
        race = self.existing()
        self.item['event']['event_date'] = (self.day + timedelta(days=1)).isoformat()
        self.item['changes']['raceDate'] = {'old': self.day.isoformat(), 'new': self.item['event']['event_date']}
        approval = self.write('changes')
        self.run_command(approval)
        race.refresh_from_db()
        self.assertEqual(race.location, '기존')
        self.run_command(approval, True)
        self.assertIn('already applied', self.run_command(approval, True))
        race.refresh_from_db()
        self.assertEqual((race.slug, race.location, race.source), ('keep', '제주수영장', 'crawl'))
        self.assertEqual(race.race_date, self.day + timedelta(days=1))
        self.assertEqual(race.status, 'registration_closed')

    def test_manual_lock_status_and_stale_value_block_whole_proposal(self) -> None:
        race = self.existing()
        for protection in (
            {'source': 'manual'}, {'auto_update_enabled': False}, {'verified_at': timezone.now()},
            {'locked_fields': ['location']}, {'status': 'cancelled'}, {'location': '변경된 장소'},
            {'official_url': None}, {'updated_at': timezone.now() + timedelta(days=1)},
        ):
            with self.subTest(protection=protection):
                Race.objects.update(**protection)
                with self.assertRaises(CommandError):
                    self.run_command(self.write('changes'), True)
                self.assertIsNone(Race.objects.get().distances)
                Race.objects.update(**{k: getattr(race, k) for k in protection})

    def test_new_duplicate_after_preview_prevents_update(self) -> None:
        race = self.existing()
        approval = self.write('changes')
        Race.objects.create(title=race.title, slug='similar', sport=race.sport, race_date=self.day)
        with self.assertRaises(CommandError):
            self.run_command(approval, True)
        race.refresh_from_db()
        self.assertEqual(race.location, '기존')

    def test_cannot_change_unapproved_fields_or_disagree_with_event(self) -> None:
        self.existing()
        for name in ('slug', 'location'):
            self.item['changes'][name] = {'old': '기존', 'new': '위조'}
            with self.assertRaises(CommandError):
                self.run_command(self.write('changes'), True)
            del self.item['changes'][name]
        self.assertEqual(Race.objects.get().location, '기존')


    def test_verified_running_and_trail_require_manual_apply(self) -> None:
        for url, title, discipline, sport in (
            ('https://www.hugrun.kr/', '허그런', 'marathon', 'running'),
            ('https://www.jejuoreumtrailrunning.com/', '제주오름트레일런', 'trail_running', 'trail_running'),
        ):
            with self.subTest(url=url):
                self.item.update(source_url=url, sources=[url])
                self.item['event'].update(title=title, discipline=discipline, registration_phase='general')
                approval = self.write()
                self.assertIn('dry-run', self.run_command(approval))
                self.assertFalse(Race.objects.filter(official_url=url).exists())
                self.run_command(approval, True)
                self.assertIn('already applied', self.run_command(approval, True))
                self.assertEqual(Race.objects.get(official_url=url).sport, sport)

    def test_rejects_social_only_wrong_event_routes_and_additional_registration(self) -> None:
        valid = 'https://www.hugrun.kr/'
        social = 'https://www.instagram.com/p/abc/'
        self.item['event'].update(title='허그런', discipline='marathon')
        for url in (social, 'https://www.jejuoreumtrailrunning.com/', valid + 'apply', valid + '?user=123',
                    'https://fest.kakaopay.com/esg/longrun/online', 'https://www.hugrun.kr.invalid/'):
            self.item.update(source_url=url, sources=[url])
            with self.subTest(url=url), self.assertRaises(CommandError):
                self.run_command(self.write(), True)
        self.item.update(source_url=valid, sources=[social])
        with self.assertRaises(CommandError):
            self.run_command(self.write(), True)
        self.item.update(sources=[valid])
        self.item['event']['registration_phase'] = 'additional'
        with self.assertRaises(CommandError):
            self.run_command(self.write(), True)
        self.assertFalse(Race.objects.exists())
        self.item['event']['registration_phase'] = 'general'
        self.item['registration_updates'] = [{'phase': 'additional', 'source_url': social}]
        with self.assertRaises(CommandError):
            self.run_command(self.write(), True)
        self.item.pop('registration_updates')
        self.item['event']['amateur_evidence'] = '참가 자격 미확인'
        with self.assertRaises(CommandError):
            self.run_command(self.write(), True)
        self.assertFalse(Race.objects.exists())

    def snapshot(self, bucket: str = 'new') -> dict[str, Any]:
        self.write(bucket, 'partial')
        report: dict[str, Any] = json.loads(self.path.read_text(encoding='utf-8'))
        report['issues'] = [{'message': '인스타그램 조회 실패'}]
        return report

    def test_clock_or_unit_is_not_an_importable_course(self) -> None:
        for name in ('37:', '20:11', 'km'):
            with self.subTest(name=name):
                self.item['event']['distances'] = [{'name': name, 'fee': None}]
                report = self.snapshot()
                self.assertEqual(import_scheduled(report)['new'], report['new'])
                self.assertFalse(Race.objects.exists())

    def test_conflicting_title_year_requires_review(self) -> None:
        self.item['event']['title'] = f'{self.day.year + 1} 제주 마스터즈 수영대회'
        report = self.snapshot()
        self.assertEqual(import_scheduled(report)['new'], report['new'])
        self.assertFalse(Race.objects.exists())

    def test_only_daily_task_imports_and_replaying_cannot_change_the_preview(self) -> None:
        self.item['event'].update(registration_status='unknown', registration_status_evidence=None)
        report = self.snapshot()
        original = deepcopy(report)
        # CI uses the real Celery configuration. Deliver each report locally
        # so this assertion cannot read an earlier call or enqueue real mail.
        with (
            patch('races.tasks.send_review_report') as send,
            patch.object(notify_race_review, 'delay', side_effect=notify_race_review.run),
            self.settings(RACE_AUTO_IMPORT_ENABLED=True),
        ):
            notify_race_review.run(report)
            self.assertFalse(Race.objects.exists())
            with self.settings(RACE_AUTO_IMPORT_ENABLED=False):
                process_official_races.run(report)
            self.assertFalse(Race.objects.exists())
            self.assertEqual(send.call_args.args[0]['new'], report['new'])
            for _ in range(2):
                process_official_races.run(report)
                remaining = send.call_args.args[0]
                self.assertEqual(remaining['new'], [])
                self.assertEqual(remaining['issues'], report['issues'])
                self.assertEqual(report, original)
            self.assertEqual(send.call_count, 4)
        race = Race.objects.get()
        self.assertEqual((race.registration_start, race.registration_end), (None, None))
        self.assertEqual(race.source, 'official_organizer')

    def test_automatic_fill_leaves_changed_or_protected_dates_for_review(self) -> None:
        race = self.existing()
        close = (self.day - timedelta(days=2)).isoformat()
        self.item['event'].update(location=race.location, registration_end=close, registration_status='unknown')
        self.item['changes'] = {'registrationEnd': {'old': None, 'new': close}}
        protection: dict[str, Any]
        for protection in ({'schedule_under_review': True}, {'locked_fields': ['registration_end']}, {'registration_phases': [{}]},
                           {'source': 'manual'}, {'verified_at': timezone.now()}, {'auto_update_enabled': False}):
            with self.subTest(protection=protection):
                Race.objects.update(**protection)
                report = self.snapshot('changes')
                self.assertEqual(import_scheduled(report)['changes'], report['changes'])
                self.assertIsNone(Race.objects.get().registration_end)
                Race.objects.update(**{k: getattr(race, k) for k in protection})
        report = self.snapshot('changes')
        self.assertEqual(import_scheduled(report)['changes'], [])
        self.assertEqual(import_scheduled(report)['changes'], [])
        new_close = (self.day - timedelta(days=1)).isoformat()
        self.item['event']['registration_end'] = new_close
        self.item['changes'] = {'registrationEnd': {'old': close, 'new': new_close}}
        report = self.snapshot('changes')
        self.assertEqual(import_scheduled(report)['changes'], report['changes'])
        race.refresh_from_db()
        self.assertEqual(str(race.registration_end), close)

    def test_disputed_stale_or_untrusted_new_proposals_are_not_published(self) -> None:
        for override in (
            {'status': 'failed'}, {'db_write': True}, {'source': 'instagram_business_discovery'},
            {'checked_at': (timezone.now() - timedelta(days=2)).isoformat()},
            {'review': [{'source_url': self.url, 'reason': '일정 확인 중'}]},
            {'duplicates': [{'event': self.item['event']}]},
        ):
            with self.subTest(override=override):
                report = {**self.snapshot(), **override}
                self.assertEqual(import_scheduled(report)['new'], report['new'])
        for fields in (
            {'registration_phase': 'additional'}, {'registration_start': self.day.isoformat(),
                                                   'registration_end': (self.day - timedelta(days=1)).isoformat()},
            {'event_date': (timezone.localdate() - timedelta(days=1)).isoformat()},
            {'amateur_evidence': '참가 자격 미확인'}, {'title': '대회 연기'},
        ):
            with self.subTest(fields=fields), patch.dict(self.item['event'], fields):
                report = self.snapshot()
                self.assertEqual(import_scheduled(report)['new'], report['new'])
        report = self.snapshot()
        report['new'][0]['event']['title'] = '변조'
        self.assertEqual(import_scheduled(report)['new'], report['new'])
        self.assertFalse(Race.objects.exists())

    def test_same_year_title_match_on_a_different_date_needs_review(self) -> None:
        report = self.snapshot()
        Race.objects.create(
            title=self.item['event']['title'], sport='swimming', slug='existing', region='제주',
            location='제주', race_date=self.day.replace(day=1 if self.day.day != 1 else 2),
        )
        self.assertEqual(import_scheduled(report)['new'], report['new'])
        self.assertEqual(Race.objects.count(), 1)


@skipUnless(connection.vendor == 'postgresql', 'Requires PostgreSQL advisory locks.')
class ConcurrentImportTests(TransactionTestCase):
    def test_two_workers_resolve_one_organizer_entry_once(self) -> None:
        day = timezone.localdate() + timedelta(days=30)
        url = 'https://www.kjaq.kr/41/234'
        item = {
            'organizer': '수영연맹', 'source_url': url, 'sources': [url], 'matches': [], 'changes': {},
            'event': {
                'title': '제주 마스터즈 수영대회', 'discipline': 'swimming', 'registration_status': 'unknown',
                'event_date': day.isoformat(), 'region': '제주', 'location': '제주수영장',
                'event_evidence': day.isoformat(), 'amateur_evidence': '일반부 누구나',
            },
        }
        approval = sha256(json.dumps(['new', item], sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:20]
        report = {
            'source': 'official_organizers', 'db_write': False, 'checked_at': timezone.now().isoformat(),
            'status': 'ok', 'new': [dict(item, approval_id=approval)], 'changes': [],
        }
        start = Barrier(2)

        def run() -> int:
            try:
                start.wait(timeout=10)
                return len(import_scheduled(report)['new'])
            finally:
                connections['default'].close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(run) for _ in range(2)]
            self.assertEqual([job.result(timeout=15) for job in jobs], [0, 0])
        self.assertEqual(Race.objects.count(), 1)
