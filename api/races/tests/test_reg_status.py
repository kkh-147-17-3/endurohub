from datetime import date
from io import StringIO
import json
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from races.models import Race, RacePendingChange
from races.services.reg_status import update_registration_status


@override_settings(LLM_PROVIDER='openai')
class RegistrationStatusTests(TestCase):
    evidence = '정원 초과로 접수가 마감되었습니다.'
    previous = date(2027, 1, 5)

    def setUp(self) -> None:
        self.enterContext(patch('django.utils.timezone.localdate', return_value=date(2026, 12, 12)))
        self.fetch = self.enterContext(patch('races.services.reg_status.fetch_page_text'))
        self.judge = self.enterContext(patch('races.services.reg_status._call_openai'))
        self.notify = self.enterContext(patch('races.tasks.notify_race_review.delay'))
        self.race = Race.objects.create(
            title='겨울 마라톤', slug='winter', sport='running', race_date=date(2027, 2, 1),
            registration_start=date(2026, 12, 1), registration_end=self.previous,
            region='서울', location='서울', source='crawl', official_url='https://example.com/winter',
        )

    def check_page(self, close: str | None, *, dry_run: bool = False, text: str | None = None) -> dict[str, int]:
        if text is None:
            text = self.evidence + (f' 접수 마감일: {close}' if close else '')
        self.fetch.return_value = '행사 안내 ' * 50 + text
        self.judge.return_value = json.dumps({'closed': True, 'reg_close': close, 'evidence': self.evidence})
        result = update_registration_status(dry_run=dry_run)
        self.race.refresh_from_db()
        return result

    def test_date_conflict_requests_one_review_and_respects_rejection(self) -> None:
        self.assertEqual(self.check_page('2026-12-11')['pending'], 1)
        first = RacePendingChange.objects.get()
        self.assertEqual((first.source, first.field_name), ('reg_status', 'registration_end'))
        self.assertEqual((first.old_value, first.new_value), ('2027-01-05', '2026-12-11'))
        self.assertEqual(self.check_page('2026-12-11')['pending'], 0)
        self.assertEqual(RacePendingChange.objects.get().pk, first.pk)
        self.check_page('2026-12-12')
        first.refresh_from_db()
        self.assertEqual((first.status, first.reviewed_by), ('superseded', 'system'))
        current = RacePendingChange.objects.get(status='pending')
        self.assertEqual(current.new_value, '2026-12-12')
        current.reject('admin')
        self.assertEqual(self.check_page('2026-12-12')['pending'], 0)
        self.assertFalse(RacePendingChange.objects.filter(status='pending').exists())
        self.assertEqual(self.race.registration_end, self.previous)
        self.assertIsNone(self.race.status)
        self.notify.assert_not_called()

    def test_status_task_does_not_treat_roadrun_as_an_official_closure(self) -> None:
        Race.objects.update(official_url=None, source_url='http://www.roadrun.co.kr/schedule/view.php?no=1')
        self.assertEqual(self.check_page(None)['closed'], 0)
        self.assertIsNone(self.race.status)
        self.fetch.assert_not_called()

    def test_official_deadline_replaces_pending_roadrun_deadline_after_validation(self) -> None:
        road = self.race.pending_changes.create(
            field_name='registration_end', source='roadrun', old_value='2027-01-05', new_value='2026-12-10',
        )
        self.assertEqual(self.check_page('2026-12-11', dry_run=True)['pending'], 1)
        self.assertEqual(self.race.pending_changes.get().status, 'pending')
        self.assertEqual(self.check_page('2026-12-11')['pending'], 1)
        self.assertFalse(road.approve())
        self.assertEqual(self.race.pending_changes.get(status='pending').new_value, '2026-12-11')
        self.assertEqual(self.race.registration_end, self.previous)

    def test_other_sources_requests_and_rejections_are_not_duplicated(self) -> None:
        change = RacePendingChange.objects.create(
            race=self.race, field_name='registration_end', source='crawler',
            old_value='2027-01-05', new_value='2026-12-11',
        )
        for close in ('2026-12-11', '2026-12-12', None):
            self.assertEqual(self.check_page(close)['skipped_locked'], 1)
            self.assertEqual(RacePendingChange.objects.get().new_value, '2026-12-11')
        change.reject('admin')
        self.assertEqual(self.check_page('2026-12-11')['pending'], 0)
        self.assertIsNone(self.race.status)
        self.assertEqual(self.check_page('2026-12-12')['pending'], 1)

    def test_invalid_dates_only_notify_and_preserve_previous_proposal(self) -> None:
        self.check_page('2026-12-11')
        for value in ('2026-11-30', '2027-02-02', '2027-02-29', '2030-01-01'):
            with self.subTest(value=value):
                self.notify.reset_mock()
                self.assertEqual(self.check_page(value)['invalid'], 1)
                self.notify.assert_called_once()
                [notice] = self.notify.call_args.args[0]['review']
                self.assertEqual(notice['source_url'], self.race.official_url)
                proposal = RacePendingChange.objects.get()
                self.assertEqual((proposal.status, proposal.new_value), ('pending', '2026-12-11'))
                self.assertIsNone(self.race.status)
                self.assertEqual(self.race.registration_end, self.previous)

    def test_deadline_must_be_confirmed_separately_from_early_closure(self) -> None:
        Race.objects.update(registration_end=None)
        for text in (
            '', '대회일 2026-12-12', '신청 마감 12월 12일', '접수 마감일 2025-12-12',
            '환불 신청 마감일 2026-12-12', '추가 접수기간 2026-12-11 ~ 2026-12-12',
            '접수 기간 2026-12-12 ~ 2026-12-21', '접수 기간 2026-12-13 ~ 2026-12-12',
            '접수 마감 2026-12-12, 신청 마감 2026-12-13',
        ):
            with self.subTest(text=text):
                self.notify.reset_mock()
                self.assertEqual(self.check_page('2026-12-12', text=f'{self.evidence} {text}')['invalid'], 1)
                self.notify.assert_called_once()
                self.assertIsNone(self.race.registration_end)
                self.assertIsNone(self.race.status)
        self.assertFalse(RacePendingChange.objects.exists())

    def test_unverified_date_preserves_previous_pending_change(self) -> None:
        self.check_page('2026-12-11')
        self.assertEqual(self.check_page('2027-01-05', text=self.evidence)['invalid'], 1)
        self.assertEqual(RacePendingChange.objects.get().status, 'pending')
        self.assertIsNone(self.race.status)
        self.notify.assert_called_once()

    def test_explicit_deadline_and_registration_window_formats(self) -> None:
        for text in (
            '참가 신청 마감일 2026년 12월 12일', '접수 종료: 2026.12.12',
            '접수기간 2026-12-01(화) 10:00 ~ 2026-12-12(토) 18:00',
            '신청 기간: 2026년 12월 1일부터 2026년 12월 12일까지',
            'Registration deadline: 2026/12/12',
        ):
            with self.subTest(text=text):
                Race.objects.update(registration_end=None, status=None)
                self.assertEqual(self.check_page('2026-12-12', text=f'{self.evidence} {text}')['closed'], 1)
                self.assertEqual(self.race.registration_end, date(2026, 12, 12))
                self.assertEqual(self.race.status, 'registration_closed')
        self.notify.assert_not_called()

    def test_fills_missing_date_only_when_allowed(self) -> None:
        Race.objects.update(registration_end=None)
        RacePendingChange.objects.create(
            race=self.race, field_name='registration_end', status='rejected', new_value='2026-12-11',
        )
        self.assertEqual(self.check_page('2026-12-11')['closed'], 0)
        self.assertIsNone(self.race.registration_end)
        self.assertIsNone(self.race.status)
        self.assertEqual(self.check_page('2026-12-12')['closed'], 1)
        self.assertEqual(self.race.registration_end, date(2026, 12, 12))
        self.assertEqual(self.race.status, 'registration_closed')
        assert self.race.field_sources is not None
        self.assertEqual(self.race.field_sources['registration_end']['source'], 'official')
        self.assertEqual(self.race.field_sources['status']['source'], 'official')

    def test_confirmed_early_closure_preserves_the_planned_date(self) -> None:
        self.check_page('2026-12-11')
        self.assertEqual(self.check_page('2027-01-05')['closed'], 1)
        self.assertEqual(RacePendingChange.objects.get().status, 'superseded')
        self.assertEqual(self.race.status, 'registration_closed')
        self.assertEqual(self.race.registration_end, self.previous)
        Race.objects.update(status=None)
        self.assertEqual(self.check_page(None)['closed'], 1)
        self.assertEqual(self.race.registration_end, self.previous)

    def test_manual_management_and_disputed_schedule_block_automatic_closure(self) -> None:
        for protection in (
            {'auto_update_enabled': False}, {'verified_at': timezone.now()}, {'source': 'manual'},
            {'locked_fields': ['status']}, {'locked_fields': ['registration_end']},
            {'registration_phases': [{'name': '1차'}]}, {'status': 'cancelled'}, {'status': 'registration_open'},
        ):
            with self.subTest(protection=protection):
                initial = {key: getattr(self.race, key) for key in protection}
                Race.objects.update(**protection)
                self.assertEqual(self.check_page('2026-12-11')['pending'], 0)
                self.assertEqual(self.check_page(None)['closed'], 0)
                self.assertEqual(self.race.status, protection.get('status'))
                self.assertEqual(self.race.registration_end, self.previous)
                Race.objects.update(**initial)
                self.race.refresh_from_db()
        self.assertFalse(RacePendingChange.objects.exists())
        RacePendingChange.objects.create(race=self.race, field_name='race_date', new_value='2027-02-03')
        self.assertEqual(self.check_page(None)['closed'], 0)
        self.assertIsNone(self.race.status)

    def test_manual_schedule_review_skips_the_page_check(self) -> None:
        Race.objects.update(schedule_under_review=True)
        self.assertEqual(self.check_page('2026-12-11')['checked'], 0)
        self.fetch.assert_not_called()

    def test_stale_page_or_unverified_quote_cannot_change_a_race(self) -> None:
        self.assertEqual(self.check_page('2026-12-11', text='접수 예정')['rejected_evidence'], 1)

        def change_url(url: str) -> str:
            Race.objects.update(official_url=url + '/new')
            return '대회 안내 ' * 50 + self.evidence

        self.fetch.side_effect = change_url
        self.assertEqual(self.check_page('2026-12-11')['skipped_locked'], 1)
        self.assertIsNone(self.race.status)
        self.assertFalse(RacePendingChange.objects.exists())

    def test_dry_run_counts_without_writing_or_sending_mail(self) -> None:
        self.assertEqual(self.check_page(None, dry_run=True)['closed'], 1)
        self.assertEqual(self.check_page('2026-12-11', dry_run=True)['pending'], 1)
        output = StringIO()
        call_command('update_registration_status', '--dry-run', stdout=output)
        self.assertIn('변경 검토 1건', output.getvalue())
        self.assertFalse(RacePendingChange.objects.exists())
        self.check_page('2026-12-11')
        self.assertEqual(self.check_page('2026-11-30', dry_run=True)['invalid'], 1)
        self.assertEqual(RacePendingChange.objects.get().status, 'pending')
        self.assertIsNone(self.race.status)
        self.assertEqual(self.race.registration_end, self.previous)
        self.notify.assert_not_called()
