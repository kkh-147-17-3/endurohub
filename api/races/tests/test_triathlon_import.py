from dataclasses import replace
from datetime import UTC, date, datetime
from io import StringIO
import json
from typing import Any, cast
from unittest.mock import Mock, patch

from bs4 import BeautifulSoup
from django.core.management import call_command
from django.test import TestCase
from django.utils import timezone

from races.models import Race, RacePendingChange
from races.services.triathlon_import import import_confirmed
from races.services.triathlon_preview import compare_events
from races.services.triathlon_source import (
    CollectionIssue, CollectionResult, TriathlonEvent, _inspect, _Listing, _overview_url,
)


class TriathlonImportTests(TestCase):
    def setUp(self) -> None:
        self.enterContext(patch('django.utils.timezone.now', return_value=datetime(2027, 1, 1, 15, tzinfo=UTC)))
        url = _overview_url('2134')
        self.event = TriathlonEvent(
            '2134', '고성 아이언맨 70.3 대회', date(2027, 6, 11), date(2027, 6, 13),
            '고성군 당항포 엑스포 공원', url, url + '&submode=contents&field=tour_item', '생활체육 (Age)',
        )

    def run_collection(self, *events: TriathlonEvent, auto: bool = True,
                       issues: list[CollectionIssue] | None = None) -> dict[str, Any]:
        result = CollectionResult(list(events), issues or [])
        output = StringIO()
        with (
            patch('races.management.commands.preview_triathlon.collect_events', return_value=result),
            patch('races.tasks.notify_race_review.delay') as notify,
        ):
            call_command('preview_triathlon', format='json', stdout=output, notify_admin=True, auto_import=auto)
        report = cast(dict[str, Any], json.loads(output.getvalue()))
        self.assertEqual(notify.call_args.args[0]['new'], report['new'])
        self.assertEqual(notify.call_args.args[0]['changes'], report['changes'])
        return report

    def test_manual_preview_is_read_only_and_daily_import_is_idempotent_without_registration(self) -> None:
        report = self.run_collection(self.event, auto=False)
        self.assertEqual(report['counts']['new'], 1)
        self.assertNotIn('imported', report)
        self.assertFalse(Race.objects.exists())
        report = self.run_collection(self.event)
        self.assertEqual(report['counts']['imported'], 1)
        self.assertEqual(report['new'], [])
        race = Race.objects.get()
        self.assertEqual((race.source, race.external_id, race.region), ('triathlon', 'triathlon:2134', '기타'))
        self.assertEqual((race.source_url, race.official_url), (self.event.source_url, self.event.source_url))
        self.assertEqual((race.registration_start, race.registration_end), (None, None))
        self.assertEqual(race.race_end_date, self.event.race_end_date)
        report = self.run_collection(self.event)
        self.assertEqual((report['counts']['unchanged'], report['counts']['imported']), (1, 0))
        self.assertEqual(Race.objects.count(), 1)

    def test_different_days_of_one_series_and_korean_midnight(self) -> None:
        first = replace(self.event, race_date=date(2027, 1, 1), race_end_date=date(2027, 1, 2),
                        title='익산 챌린지 아쿠아슬론', discipline='aquathlon', location='전북특별자치도 익산시')
        second = replace(first, race_date=date(2027, 1, 3), race_end_date=None, external_id='2135',
                         source_url=_overview_url('2135'), evidence_url=_overview_url('2135'))
        past = replace(first, title='신년 철인3종', race_end_date=None, external_id='1000',
                       source_url=_overview_url('1000'), evidence_url=_overview_url('1000'))
        result = self.run_collection(first, second, past)
        self.assertEqual(result['counts']['imported'], 2)
        self.assertEqual(result['new'][0]['event']['external_id'], '1000')
        self.assertEqual(Race.objects.filter(sport='triathlon', region='전북').count(), 2)

    def test_fills_only_empty_dates_and_never_overwrites(self) -> None:
        self.run_collection(self.event)
        start = replace(self.event, registration_start=date(2027, 1, 3))
        complete = replace(start, registration_end=date(2027, 5, 3))
        for event in (start, complete):
            self.assertEqual(self.run_collection(event)['counts']['imported'], 1)
        changed = replace(complete, registration_start=date(2027, 1, 4))
        report = self.run_collection(changed)
        self.assertEqual((report['counts']['imported'], report['counts']['changes']), (0, 1))
        race = Race.objects.get()
        self.assertEqual((race.registration_start, race.registration_end),
                         (complete.registration_start, complete.registration_end))
        self.assertFalse(RacePendingChange.objects.exists())

    def test_does_not_fill_disputed_or_manually_managed_schedules(self) -> None:
        self.run_collection(self.event)
        race = Race.objects.get()
        update = replace(self.event, registration_start=date(2027, 1, 3), registration_end=date(2027, 5, 3))
        for fields in (
            {'source': 'manual'}, {'auto_update_enabled': False}, {'schedule_under_review': True}, {'locked_fields': ['registration_end']},
            {'verified_at': timezone.now()}, {'registration_phases': [{'phase': 'early'}]},
            {'status': 'cancelled'}, {'status': 'upcoming'}, {'location': '다른 장소'},
            {'source_url': 'https://example.org/'}, {'race_date': date(2027, 6, 12)},
            {'registration_end': date(2027, 5, 4)},
        ):
            with self.subTest(fields=fields):
                Race.objects.update(**fields)
                report = self.run_collection(update)
                self.assertEqual(report['counts']['changes'], 1)
                self.assertIsNone(Race.objects.get().registration_start)
                Race.objects.update(**{name: getattr(race, name) for name in fields})
        for status in ('rejected', 'pending'):
            RacePendingChange.objects.create(
                race=race, field_name='registration_start', new_value='2027-01-03', status=status,
            )
            self.assertEqual(self.run_collection(update)['counts']['changes'], 1)
        self.assertIsNone(Race.objects.get().registration_start)

    def test_uncertain_conflicting_and_untrusted_candidates_stay_in_report(self) -> None:
        for fields in (
            {'source_url': _overview_url('999')}, {'source_url': self.event.source_url.replace('https:', 'http:')},
            {'evidence_url': _overview_url('999')}, {'evidence': '개인 참가 불가'}, {'evidence': ''},
            {'location': '추후 안내'}, {'title': '[연기] 서울 철인3종'}, {'race_end_date': date(2027, 6, 9)},
            {'registration_start': date(2027, 4, 1), 'registration_end': date(2027, 3, 1)},
            {'registration_end': date(2027, 6, 14)}, {'title': '2026 고성 아이언맨 70.3 대회'},
        ):
            with self.subTest(fields=fields):
                self.assertEqual(self.run_collection(replace(self.event, **fields))['counts']['new'], 1)
        duplicate = replace(self.event, external_id='2000', source_url=_overview_url('2000'),
                            evidence_url=_overview_url('2000'))
        self.assertEqual(self.run_collection(self.event, duplicate)['counts']['imported'], 0)
        self.assertEqual(self.run_collection(self.event, self.event)['counts']['imported'], 0)
        issues = [CollectionIssue('uncertain', '연기 확인', self.event.source_url, self.event.external_id)]
        report = self.run_collection(self.event, issues=issues)
        self.assertEqual((report['counts']['uncertain'], report['counts']['new']), (1, 1))
        self.assertFalse(Race.objects.exists())

    def test_duplicate_added_after_preview_is_not_imported(self) -> None:
        collection = CollectionResult([self.event])
        preview = compare_events(collection.events)
        Race.objects.create(title=self.event.title, slug='existing', sport='triathlon',
                            location='고성', region='경남', race_date=date(2027, 6, 13))
        result = import_confirmed(collection, preview)
        self.assertEqual(len(result['duplicates']), 1)
        self.assertFalse(result['imported'])
        self.assertEqual(Race.objects.count(), 1)

    def test_save_failure_preserves_candidate_and_does_not_block_later_events(self) -> None:
        invalid = replace(self.event, race_date=date(2027, 6, 1), race_end_date=None, title='나' * 201,
                          external_id='555', source_url=_overview_url('555'), evidence_url=_overview_url('555'))
        with self.assertLogs('races.services.triathlon_import', level='ERROR'):
            report = self.run_collection(invalid, self.event)
        self.assertEqual((report['counts']['new'], report['counts']['imported']), (1, 1))
        self.assertEqual(report['new'][0]['event']['external_id'], '555')
        self.assertEqual(Race.objects.get().title, self.event.title)

    def test_reversed_registration_is_uncertain_instead_of_two_unknown_dates(self) -> None:
        listing = _Listing('2134', self.event.title, '코스: 동호인', self.event.source_url,
                           'https://triathlon.or.kr/events/tour/?sYear=2027&vType=list&page=1')
        overview = BeautifulSoup('''
            <table class="tbl_view">
                <tr><th>대회명</th><td>고성 아이언맨 70.3 대회</td></tr>
                <tr><th>대회기간</th><td>2027-06-11</td></tr>
                <tr><th>대회장소</th><td>고성군</td></tr>
                <tr><th>접수기간</th><td>2027-03-01 ~ 2026-05-01</td></tr>
            </table>
        ''', 'html.parser')
        with patch('races.services.triathlon_source._fetch', return_value=overview):
            result = _inspect(Mock(), listing, {2027})
        assert isinstance(result, CollectionIssue)
        self.assertEqual(result.kind, 'uncertain')
        self.assertIn('접수 마감일', result.message)
