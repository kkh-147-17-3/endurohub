from datetime import UTC, date, datetime
from io import StringIO
from unittest.mock import call, patch

import httpx
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from races.models import Race, RacePendingChange
from races.services import MarathonCrawlerService
from races.tasks import crawl_marathon_task


def listing_row(number: int, day: str, prefix: str = '', title: str = '청주 마라톤') -> str:
    return f'''
        <tr>
            <td><div align="center">{prefix}<b><font>{day}</font></b><br><font>(토)</font></div></td>
            <td><b><font><a href="view.php?no={number}">{title}</a><br><font>10km</font></font></b></td>
            <td><div>청주 무심천</div></td>
            <td><div>주최 단체<BR>공동 주최<br> ☎000<br></div></td>
        </tr>
    '''


class MarathonScheduleTests(SimpleTestCase):
    def test_year_window_changes_at_korean_midnight(self) -> None:
        for now, expected in (
            (datetime(2026, 8, 31, 14, 59, tzinfo=UTC), (2026,)),
            (datetime(2026, 8, 31, 15, tzinfo=UTC), (2026, 2027)),
            (datetime(2026, 12, 31, 14, 59, tzinfo=UTC), (2026, 2027)),
            (datetime(2026, 12, 31, 15, tzinfo=UTC), (2027,)),
            (datetime(2027, 10, 1, tzinfo=UTC), (2027, 2028)),
        ):
            with self.subTest(now=now), patch('django.utils.timezone.now', return_value=now):
                self.assertEqual(MarathonCrawlerService.target_years(), expected)

    def test_dry_run_posts_both_years_and_preserves_month_filter(self) -> None:
        pages = [listing_row(1, '2/21'), listing_row(2, '2/20', '2027<br>')]
        responses = [httpx.Response(200, content=page.encode('cp949')) for page in pages]
        output = StringIO()
        with (
            patch('django.utils.timezone.localdate', return_value=date(2026, 9, 1)),
            patch('races.services.marathon_crawler.httpx.post', side_effect=responses) as post,
        ):
            call_command('crawl_marathon', month=2, dry_run=True, stdout=output)
        forms = [request.kwargs['data'] for request in post.call_args_list]
        self.assertEqual([(form['syear_key'], form['smonth_key']) for form in forms], [(2026, 2), (2027, 2)])
        self.assertIn('2026-02-21', output.getvalue())
        self.assertIn('2027-02-20', output.getvalue())

    def test_explicit_year_only_fetches_that_year(self) -> None:
        with (
            patch('django.utils.timezone.localdate', return_value=date(2026, 12, 12)),
            patch.object(MarathonCrawlerService, '_fetch_list_html', return_value='') as fetch,
        ):
            call_command('crawl_marathon', year=2027, dry_run=True, stdout=StringIO())
        fetch.assert_called_once_with(2027, None)

    def test_invalid_row_cannot_supply_date_for_the_following_race(self) -> None:
        html = (
            listing_row(1, '2/13').replace('☎', '') +
            listing_row(2, '2/20', '2027 <BR />') +
            listing_row(3, '2/27', '2028<br>')
        )
        rows = MarathonCrawlerService().parse_html(html, 2027)
        self.assertEqual([(r['race_no'], r['race_date']) for r in rows], [('2', date(2027, 2, 20))])
        self.assertEqual(rows[0]['organizer'], '주최 단체 공동 주최')

    def test_same_day_same_title_keeps_last_listing_only(self) -> None:
        html = listing_row(1, '2/20') + listing_row(2, '2/20', title='청주마라톤')
        self.assertEqual([r['race_no'] for r in MarathonCrawlerService().parse_html(html, 2027)], ['2'])

    def test_rejects_fallback_to_the_current_year(self) -> None:
        html = 'mSelect("syear_key","2026");' + listing_row(1, '2/21')
        with self.assertRaisesRegex(ValueError, '2026.*2027'):
            MarathonCrawlerService().parse_html(html, 2027)


class MarathonCollectionTests(TestCase):
    def test_invalid_registration_period_cannot_close_a_new_race_or_overwrite_existing_dates(self) -> None:
        service = MarathonCrawlerService()
        row = service.parse_html(listing_row(1, '2/20', '2027<br>'), 2027)[0]
        row.update(registration_start=date(2026, 12, 8), registration_end=date(2026, 1, 22))
        with self.assertLogs('races.services.marathon_crawler', level='WARNING'):
            race = service.save_detailed_race(row)['race']
            self.assertIsNone(race.registration_start)
            self.assertIsNone(race.registration_end)
            race.registration_start = date(2026, 12, 8)
            race.registration_end = date(2027, 1, 22)
            race.save()
            self.assertEqual(service.save_detailed_race(row)['status'], 'skipped')
        self.assertFalse(RacePendingChange.objects.exists())

    def test_hourly_task_persists_both_years_once_and_sends_one_combined_report(self) -> None:
        pages = [
            listing_row(1, '2/21'),
            listing_row(2, '2/20', '2027<br>') + listing_row(3, '2/21', '2027<br>'),
        ]
        with (
            patch('django.utils.timezone.localdate', return_value=date(2026, 12, 12)),
            patch.object(MarathonCrawlerService, '_fetch_list_html', side_effect=pages * 2) as fetch,
            patch.object(MarathonCrawlerService, 'crawl_detail', return_value={'description': '상세'}),
            patch('races.services.marathon_crawler.time.sleep'),
            patch('races.tasks.send_crawl_report_email') as report,
        ):
            crawl_marathon_task()
            report.assert_called_once()
            self.assertEqual(report.call_args.kwargs['crawl_type'], 'detailed')
            first = report.call_args.args[0]
            self.assertEqual((first['total'], first['created'], len(first['createdRaces'])), (3, 3, 3))
            crawl_marathon_task()
            self.assertEqual(fetch.call_args_list, [call(2026, None), call(2027, None)] * 2)
            second = report.call_args.args[0]
            self.assertEqual((second['created'], second['updated'], second['skipped']), (0, 0, 3))
        self.assertEqual(list(Race.objects.values_list('external_id', 'race_date')), [
            ('1', date(2026, 2, 21)), ('2', date(2027, 2, 20)), ('3', date(2027, 2, 21)),
        ])
        self.assertFalse(RacePendingChange.objects.exists())

    def test_basic_crawl_matches_title_only_on_same_day_and_keeps_source_date_protection(self) -> None:
        service = MarathonCrawlerService()
        original = service.parse_html(listing_row(1, '2/21'), 2026)[0]
        existing = service.save_race(original)['race']
        same_day = service.parse_html(listing_row(2, '2/21', title='청주마라톤'), 2026)[0]
        self.assertEqual(service.save_race(same_day)['race'].pk, existing.pk)
        next_year = service.parse_html(listing_row(3, '2/21', '2027<br>'), 2027)[0]
        self.assertEqual(service.save_race(next_year)['status'], 'created')
        service.save_race({**original, 'race_date': date(2026, 2, 22)})
        self.assertTrue(RacePendingChange.objects.filter(race=existing, field_name='race_date').exists())
        self.assertEqual(Race.objects.count(), 2)

    def test_cancellation_notice_does_not_replace_race_identity_or_source_details(self) -> None:
        service = MarathonCrawlerService()
        row = service.parse_html(listing_row(10, '2/20'), 2027)[0]
        row.update(organizer='청주', organizer_contact='043-123-4567', official_url='https://example.org/')
        race = service.save_detailed_race(row)['race']
        notice = {**row, 'title': '대회취소', 'location': '대회취소', 'organizer': '대회취소',
                  'organizer_contact': '02-0000-0000', 'official_url': None, 'region': '기타'}
        self.assertEqual(service.save_detailed_race(notice)['status'], 'updated')
        race.refresh_from_db()
        self.assertEqual(race.status, 'cancelled')
        self.assertEqual(race.title, '청주 마라톤')
        self.assertEqual(race.location, '청주 무심천')
        self.assertEqual(race.organizer_contact, '043-123-4567')
        self.assertEqual(race.official_url, 'https://example.org/')
        self.assertEqual(service.save_race(notice)['status'], 'skipped')
        self.assertFalse(RacePendingChange.objects.exists())

    def test_missing_identity_never_matches_an_unrelated_race_on_the_same_day(self) -> None:
        service = MarathonCrawlerService()
        rows = service.parse_html(listing_row(1, '2/20', title='대회취소') +
                                  listing_row(2, '2/20', title='대회취소'), 2027)
        self.assertEqual(len(rows), 2)
        self.assertEqual(service.save_race(rows[0])['reason'], 'missing_identity')
        self.assertIn('review', service.save_detailed_race(rows[1]))
        self.assertFalse(Race.objects.exists())

    def test_locked_cancellation_is_reviewed_and_reused_feed_id_cannot_mix_schedules(self) -> None:
        service = MarathonCrawlerService()
        row = service.parse_html(listing_row(11, '2/20'), 2027)[0]
        race = service.save_detailed_race(row)['race']
        race.locked_fields = ['title']
        race.save()
        self.assertEqual(service.save_race({**row, 'title': '대회 취소'})['status'], 'pending')
        pending = RacePendingChange.objects.get()
        self.assertEqual((pending.field_name, pending.new_value), ('status', 'cancelled'))
        race.locked_fields = []
        race.save()
        result = service.save_detailed_race({**row, 'title': '다른 대회', 'race_date': date(2027, 3, 10),
                                            'location': '다른 장소', 'region': '부산'})
        self.assertEqual(result['status'], 'pending')
        race.refresh_from_db()
        self.assertEqual((race.title, race.location, race.region), ('청주 마라톤', '청주 무심천', '충북'))

    def test_failed_year_does_not_block_other_year_or_hide_the_error(self) -> None:
        with (
            patch('django.utils.timezone.localdate', return_value=date(2026, 9, 1)),
            patch.object(MarathonCrawlerService, '_fetch_list_html', side_effect=[
                httpx.ReadTimeout('timeout'), listing_row(2, '2/20', '2027<br>'),
            ]),
            patch('races.tasks.send_crawl_report_email') as report,
            self.assertLogs('races.tasks', level='ERROR'),
            self.assertRaises(httpx.ReadTimeout),
        ):
            crawl_marathon_task(with_details=False)
        self.assertEqual(Race.objects.get().race_date, date(2027, 2, 20))
        report.assert_called_once()
        self.assertEqual(report.call_args.args[0]['created'], 1)
