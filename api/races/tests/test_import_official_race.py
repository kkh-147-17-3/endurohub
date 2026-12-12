from datetime import timedelta
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from django.core.management import call_command, CommandError
from django.test import TestCase
from django.utils import timezone

from races.models import Race, RaceAlias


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
            title=self.item['event']['title'], slug='keep', sport='swimming', source='crawler',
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
        self.assertEqual((race.slug, race.location, race.source), ('keep', '제주수영장', 'crawler'))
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
                self.item.update(source_url=url, sources=[url, 'https://www.instagram.com/p/abc/'])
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
