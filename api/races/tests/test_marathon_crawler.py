import json
from datetime import UTC, date, datetime, timedelta
from io import StringIO
from typing import Any
from unittest.mock import call, patch

import httpx
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase
from django.utils import timezone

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
        self.assertEqual(service.save_detailed_race(notice)['status'], 'pending')
        race.refresh_from_db()
        self.assertNotEqual(race.computed_status, 'cancelled')
        self.assertEqual(race.title, '청주 마라톤')
        self.assertEqual(race.location, '청주 무심천')
        self.assertEqual(race.organizer_contact, '043-123-4567')
        self.assertEqual(race.official_url, 'https://example.org/')
        self.assertEqual(service.save_race(notice)['status'], 'skipped')
        proposal = race.pending_changes.get()
        self.assertEqual((proposal.field_name, proposal.new_value), ('status', 'cancelled'))
        self.assertTrue(proposal.approve())
        race.refresh_from_db()
        self.assertEqual(race.computed_status, 'cancelled')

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


class MarathonApprovalTests(TestCase):
    start = date(2099, 1, 5)
    end = date(2099, 1, 20)

    def setUp(self) -> None:
        self.service = MarathonCrawlerService()
        self.row = self.service.parse_html(listing_row(42, '2/20'), 2099)[0]
        self.race = self.save(description='대회 안내', official_url='https://example.org/')['race']
        self.pending = RacePendingChange.objects.filter(race=self.race, status='pending')

    def save(self, **fields: Any) -> dict[str, Any]:
        return self.service.save_detailed_race({**self.row, **fields})

    def test_missing_values_and_whitespace_do_not_overwrite_or_request_approval(self) -> None:
        self.save(
            title=' 청주   마라톤 ', location='청주\n 무심천', organizer='  ', description='',
            official_url=None, region='기타', distances=[],
        )
        self.race.refresh_from_db()
        for field in ('title', 'location', 'organizer', 'region', 'distances'):
            self.assertEqual(getattr(self.race, field), self.row[field])
        self.assertEqual(self.race.description, '대회 안내')
        self.assertEqual(self.race.official_url, 'https://example.org/')
        self.assertFalse(self.pending.exists())

    def test_fills_missing_dates_but_queues_a_changed_deadline_only_once(self) -> None:
        self.save(registration_start=self.start, registration_end=self.end)
        self.race.refresh_from_db()
        self.assertEqual((self.race.registration_start, self.race.registration_end), (self.start, self.end))
        self.assertFalse(self.pending.exists())
        for _ in range(2):
            self.save(registration_start=self.start, registration_end=date(2099, 1, 22))
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end, self.end)
        item = self.pending.get()
        self.assertEqual((item.field_name, item.old_value, item.new_value),
                         ('registration_end', '2099-01-20', '2099-01-22'))

    def test_partial_period_uses_the_stored_boundary_to_validate_new_dates(self) -> None:
        self.save(registration_start=self.start)
        self.save(registration_end=self.end)
        self.race.refresh_from_db()
        self.assertEqual((self.race.registration_start, self.race.registration_end), (self.start, self.end))
        self.assertFalse(self.pending.exists())
        for partial in ({'registration_end': date(2099, 1, 1)}, {'registration_start': date(2099, 1, 25)}):
            with self.subTest(partial=partial):
                self.assertIn('review', self.save(**partial))
                self.race.refresh_from_db()
                self.assertEqual((self.race.registration_start, self.race.registration_end), (self.start, self.end))
                self.assertFalse(self.pending.exists())

    def test_protected_registration_dates_are_never_filled_automatically(self) -> None:
        protections: tuple[dict[str, Any], ...] = (
            {'schedule_under_review': True}, {'locked_fields': ['registration_end']},
            {'verified_at': datetime(2098, 12, 1, tzinfo=UTC)},
            {'registration_phases': [{'name': '우선접수'}, {'name': '일반접수'}]},
            {'source': 'manual', 'external_id': None, 'source_url': None},
        )
        for number, protection in enumerate(protections, 1):
            with self.subTest(protection=protection):
                row = self.service.parse_html(listing_row(number, '2/20', title=f'대회 {number}'), 2099)[0]
                race = self.service.save_detailed_race(row)['race']
                Race.objects.filter(pk=race.pk).update(**protection)
                self.service.save_detailed_race({**row, 'registration_end': self.end})
                race.refresh_from_db()
                self.assertIsNone(race.registration_end)
                self.assertEqual(race.pending_changes.get(status='pending').field_name, 'registration_end')

    def test_reversion_leaves_review_and_unrelated_images_untouched(self) -> None:
        image = RacePendingChange.objects.create(race=self.race, field_name='image_path', new_value='race.jpg')
        self.save(location='청주 종합운동장')
        proposal = self.pending.get(field_name='location')
        self.save()
        self.save(location='청주 시민공원')
        self.assertCountEqual(self.pending, [image, proposal])
        Race.objects.filter(pk=self.race.pk).update(location='청주 시민공원')
        self.assertFalse(proposal.approve())
        self.assertEqual(self.pending.get(), image)

    def test_missing_or_invalid_source_does_not_withdraw_a_valid_proposal(self) -> None:
        self.save(registration_start=self.start, registration_end=self.end)
        self.save(registration_end=date(2099, 1, 22))
        item = self.pending.get()
        self.save()
        self.assertEqual(self.pending.get(), item)
        self.assertIn('review', self.save(registration_start=self.start, registration_end=date(2099, 1, 1)))
        self.assertEqual(self.pending.get(), item)
        self.assertEqual(self.pending.get().new_value, '2099-01-22')

    def test_rejection_survives_thirty_days_but_a_different_proposal_needs_review(self) -> None:
        self.save(location='청주 종합운동장')
        self.pending.get().reject()
        with patch('django.utils.timezone.now', return_value=timezone.now() + timedelta(days=31)):
            self.save(location='청주 종합운동장')
            self.assertFalse(self.pending.exists())
            self.save(location='청주 시민공원')
            self.assertEqual(self.pending.get().new_value, '청주 시민공원')

    def test_partial_or_invalid_registration_text_cannot_create_a_guessed_date(self) -> None:
        def read(value: str) -> dict[str, Any]:
            return self.service.parse_detail_html(f'<td>접수기간</td><td>{value}</td>', 42)

        close_only = read('~ 2099년 1월 20일')
        self.assertNotIn('registration_start', close_only)
        self.assertEqual(close_only['registration_end'], self.end)
        for text in ('2099년 1월 5일 ~ 2099년 2월 29일', '2099년 1월 5일'):
            self.assertIn('review', self.save(**read(text)))
        self.race.refresh_from_db()
        self.assertIsNone(self.race.registration_start)
        self.assertIsNone(self.race.registration_end)
        self.assertIn('review', self.save(registration_end=date(2099, 12, 31)))
        self.assertFalse(self.pending.exists())

    def test_official_site_and_roadrun_cannot_duplicate_the_same_request(self) -> None:
        self.save(registration_end=self.end)
        item = RacePendingChange.objects.create(
            race=self.race, source='reg_status', field_name='registration_end',
            old_value=self.end.isoformat(), new_value='2099-01-21',
        )
        self.save(registration_end=date(2099, 1, 21))
        self.assertEqual(self.pending.get(), item)
        item.reject()
        self.save(registration_end=date(2099, 1, 21))
        self.assertFalse(self.pending.exists())

    def test_name_and_day_match_cannot_overwrite_an_organizer_listing(self) -> None:
        Race.objects.filter(pk=self.race.pk).update(
            source='official_organizer', external_id=None, source_url='https://example.org/',
        )
        self.save(official_url='https://example.org/other', distances=[{'name': '21km'}],
                  registration_start=self.start)
        self.race.refresh_from_db()
        self.assertEqual(self.race.official_url, 'https://example.org/')
        self.assertEqual(self.race.distances, self.row['distances'])
        self.assertIsNone(self.race.registration_start)
        self.assertEqual(self.pending.get().field_name, 'registration_start')

    def test_later_roadrun_value_does_not_retarget_the_approval_link(self) -> None:
        self.save(registration_end=self.end)
        self.save(registration_end=date(2099, 1, 21))
        previous = self.pending.get()
        self.save(registration_end=date(2099, 1, 22))
        self.assertEqual(self.pending.get(), previous)
        self.assertTrue(previous.approve())
        self.assertFalse(previous.reject())
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end, date(2099, 1, 21))
        self.assertFalse(self.pending.exists())

    def test_approval_cannot_undo_a_newer_admin_edit(self) -> None:
        self.save(registration_end=self.end)
        self.save(registration_end=date(2099, 1, 21))
        proposal = self.pending.get()
        edited = date(2099, 1, 25)
        Race.objects.filter(pk=self.race.pk).update(registration_end=edited)
        self.assertFalse(proposal.approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end, edited)
        self.save(registration_end=date(2099, 1, 21))
        self.assertEqual(self.pending.get().old_value, edited.isoformat())


class RoadrunParserTests(SimpleTestCase):
    def test_regions_use_province_and_place_boundaries(self) -> None:
        crawler = MarathonCrawlerService()
        for place, region in {
            '경주남산 통일전주차장': '경북', '경주 축구경기장': '경북',
            '부산 아시아드 주경기장': '부산', '대구 월드컵경기장': '대구',
            '전주월드컵경기장': '전북', '경기도 광주시': '경기', '경상북도 경주시': '경북',
            '주경기장': '기타', '경기장': '기타', '통일전주차장': '기타',
            '서울랜드 경기 과천시': '경기', '서울대공원 과천시': '경기',
            '부산대학교 양산시': '경남', '부산대학교 양산캠퍼스': '경남',
            '서울숲': '서울', '서울대공원': '기타', '서울랜드': '기타',
        }.items():
            with self.subTest(place=place):
                self.assertEqual(crawler.detect_region(place), region)

    def test_courses_keep_units_and_starts_separate(self) -> None:
        parse = MarathonCrawlerService().parse_distances
        self.assertEqual([row['distance_meter'] for row in parse('풀/하프/10km/5km')], [42195, 21098, 10000, 5000])
        self.assertEqual(parse('10 km, 5 Km'), parse('10km/5km'))
        self.assertEqual(parse('32 ㎞, 1,800m'), [
            {'name': '32km', 'distance_meter': 32000}, {'name': '1800m', 'distance_meter': 1800},
        ])
        for raw in (
            '10K 08:00 11:00', '10km(8:00/11:00)', '10 km 오전 8시·11시 출발', '10km: 8시, 11시',
            '10km 08:00 (1차) / 11:00 (2차)', '10K 1차:08:00 / 2차:11:00', '10km(1조 8시, 2조 11시)',
        ):
            with self.subTest(raw=raw):
                self.assertEqual(parse(raw), [
                    {'name': '10km', 'distance_meter': 10000, 'start_time': '08:00'},
                    {'name': '10km', 'distance_meter': 10000, 'start_time': '11:00'},
                ])
        self.assertEqual(parse('37: 20:11'), [])
        self.assertEqual(parse('10 km / 5 km (참가비 30,000원)'), parse('10km/5km'))


class RoadrunIdentityAndFeeTests(TestCase):
    def setUp(self) -> None:
        self.crawler = MarathonCrawlerService()
        self.course = {'name': '22km', 'distance_meter': 22000, 'start_time': '08:15', 'fee': 30000}
        self.row = {
            'title': '기존 경기 A', 'region': '경기', 'race_date': date(2099, 1, 1), 'location': '기존 장소',
            'external_id': '600', 'distances': [self.course],
        }
        self.race: Race = self.crawler.save_detailed_race(self.row)['race']
        self.pending = RacePendingChange.objects.filter(race=self.race, status='pending')

    def save(self, **values: Any) -> dict[str, Any]:
        return self.crawler.save_detailed_race({**self.row, **values})

    def test_compound_trail_race_name_is_classified_on_creation(self) -> None:
        for number, title in enumerate(('장수트레일레이스 Fall', '태백트레일런', '광주 트레일러닝', 'K TrailRun'), 610):
            race = self.save(external_id=str(number), title=title, race_date=date(2099, 2, number - 609))['race']
            self.assertEqual(race.sport, 'trail_running', title)
        road = self.save(external_id='620', title='트레일러와 함께 달리기')['race']
        self.assertEqual(road.sport, 'running')

    def test_timed_labels_do_not_gain_two_fee_less_duplicates(self) -> None:
        original = [{'name': '10km (오전 8시 출발)', 'fee': 60000},
                    {'name': '10km (오전 11시 출발)', 'fee': 50000}]
        Race.objects.filter(pk=self.race.pk).update(distances=original, locked_fields=['distances'])
        for text in ('10km 11:00 08:00', '10km', '10km 08:00'):
            self.save(distances=self.crawler.parse_distances(text))
            self.assertFalse(self.pending.exists(), text)
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, original)
        self.save(distances=[{'name': '10km', 'start_time': '11:00', 'fee': 55000},
                             {'name': '10km', 'start_time': '08:00'}])
        self.assertEqual(json.loads(self.pending.get().new_value or ''), [original[0], {**original[1], 'fee': 55000}])
        self.assertTrue(self.pending.get().approve())

    def test_identity_change_cannot_apply_only_the_title_or_region(self) -> None:
        for fields in ({'title': '2098 다른 대회'}, {'title': '다른 대회', 'region': '대구'}):
            with self.subTest(fields=fields):
                result = self.save(**fields, organizer='다른 주최사')
                self.assertEqual(result['status'], 'pending')
                self.assertEqual(result['applied_changes'], {})
                self.race.refresh_from_db()
                self.assertTrue(self.race.schedule_under_review)
                self.assertEqual((self.race.title, self.race.region, self.race.organizer), ('기존 경기 A', '경기', None))

    def test_inconsistent_new_year_or_venue_is_held_for_review(self) -> None:
        for changes in ({'title': '2098 다른 대회'}, {'location': '경주남산 통일전주차장'}):
            with self.subTest(changes=changes):
                result = self.save(external_id='601', **{'title': '다른 대회', **changes})
                self.assertIn('review', result)
        self.assertEqual(Race.objects.count(), 1)
        race = self.save(external_id='602', title='2099 한강트레일')['race']
        self.assertEqual(race.sport, 'trail_running')

    def test_possible_duplicate_with_new_id_cannot_create_another_deadline(self) -> None:
        self.race.title = '2099포항이차전지전국마라톤'
        self.race.registration_end = date(2098, 12, 1)
        self.race.save()
        result = self.save(external_id='601', title='포항 이차전지 전국 마라톤대회', registration_end=date(2098, 12, 10))
        self.assertEqual(result['reason'], 'possible_duplicate')
        self.race.refresh_from_db()
        self.assertEqual(self.race.registration_end, date(2098, 12, 1))
        self.assertEqual(Race.objects.count(), 1)
        self.assertFalse(self.pending.exists())

    def test_id_only_reversion_keeps_pending_schedule_until_decision(self) -> None:
        self.save(race_date=date(2099, 1, 2))
        proposal = self.pending.get()
        self.save()
        self.assertEqual(self.pending.get(), proposal)
        self.assertTrue(proposal.reject())
        self.assertFalse(proposal.approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.race_date, self.row['race_date'])

    def test_partial_course_proposal_retains_omitted_attributes_and_checks_latest_values(self) -> None:
        self.save(distances=[{'name': '22km', 'fee': 50000, 'start_time': None}])
        proposal = self.pending.get()
        self.assertEqual(proposal.field_name, 'distances')
        self.assertEqual(json.loads(proposal.new_value or ''), [{**self.course, 'fee': 50000}])
        self.save(distances=[{'name': '22km', 'fee': None}])
        self.assertEqual(self.pending.get(), proposal)
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [self.course])
        self.save()
        self.assertEqual(self.pending.get(), proposal)
        self.assertTrue(proposal.reject())
        self.assertFalse(proposal.approve())
        self.save(distances=[{'name': '22km', 'fee': 0}])
        self.assertTrue(self.pending.get().approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [{**self.course, 'fee': 0}])

    def test_malformed_detail_and_summary_do_not_discard_corrected_waves(self) -> None:
        self.assertNotIn('distances', self.crawler.parse_detail_html('<td>대회종목</td><td>37: 20:11</td>', 600))
        first = {**self.course, 'start_time': '08:00'}
        second = {**self.course, 'start_time': '11:00', 'fee': 40000}
        Race.objects.filter(pk=self.race.pk).update(distances=[first, second])
        for raw in ('37: 20:11', '22 km', '22km 11:00 08:00'):
            self.save(distances=self.crawler.parse_distances(raw))
            self.assertFalse(self.pending.exists())
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [first, second])
        self.save(distances=self.crawler.parse_distances('22km 10:00 08:00'))
        self.assertEqual(json.loads(self.pending.get().new_value or ''), [{**second, 'start_time': '10:00'}, first])

    def test_course_proposal_cannot_replace_a_newer_manual_edit(self) -> None:
        self.race.locked_fields = ['distances']
        self.race.save()
        self.save(distances=[{'name': '22km', 'distance_meter': 22400, 'start_time': '09:00'}])
        proposal = self.pending.get()
        Race.objects.filter(pk=self.race.pk).update(distances=[{**self.course, 'fee': 60000}])
        self.assertFalse(proposal.approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [{**self.course, 'fee': 60000}])

    def test_reused_number_cannot_merge_a_new_name_or_organizer_into_old_venue(self) -> None:
        row = self.crawler.parse_html(listing_row(601, '2/20'), 2099)[0]
        race = self.crawler.save_detailed_race(row)['race']
        detail = self.crawler.parse_detail_html(
            '<td>대회명</td><td><B>2099 대구 트레일</B></td><td>주최단체</td><td><p>대구시</p></td>', 601,
        )
        result = self.crawler.save_detailed_race({**row, **detail})
        self.assertEqual(result['status'], 'pending')
        self.assertEqual(set(result['pending_changes']), {'title', 'organizer'})
        self.assertEqual(result['applied_changes'], {})
        race.refresh_from_db()
        self.assertTrue(race.schedule_under_review)
        self.assertEqual((race.title, race.organizer, race.location), (row['title'], row['organizer'], row['location']))

    def test_cancellation_suffix_is_safe_only_on_the_same_race_name(self) -> None:
        result = self.save(title='기존 경기 A (대회 취소)')
        self.assertNotEqual(result['race'].computed_status, 'cancelled')
        self.assertEqual(result['race'].title, self.row['title'])
        self.assertEqual(self.pending.get().new_value, 'cancelled')
        self.assertFalse(result['race'].schedule_under_review)
        result = self.save(title='부산 마라톤 [대회 취소 공지]', region='부산')
        self.assertEqual(result['applied_changes'], {})
        self.assertTrue(result['race'].schedule_under_review)

    def test_unconfirmed_cancellation_preserves_existing_date_reviews(self) -> None:
        self.save(race_date=date(2099, 1, 2))
        proposal = self.pending.get(field_name='race_date')
        for title, day in (('대회 취소', 1), ('대회 취소', 2), ('기존 경기 A (대회 취소)', 1)):
            with self.subTest(title=title, day=day):
                self.save(title=title, race_date=date(2099, 1, day))
                self.assertEqual(self.pending.get(field_name='race_date'), proposal)
                self.race.refresh_from_db()
                self.assertEqual(self.race.race_date, self.row['race_date'])
        self.assertTrue(self.pending.get(field_name='status').approve())
        self.assertFalse(proposal.approve())
        proposal.refresh_from_db()
        self.assertEqual(proposal.status, 'superseded')

    def test_approval_rechecks_cancellation_even_without_another_scrape(self) -> None:
        self.save(race_date=date(2099, 1, 2))
        change = self.pending.get()
        Race.objects.filter(pk=self.race.pk).update(status='cancelled')
        self.assertFalse(change.approve())
        self.assertFalse(self.pending.exists())
        self.race.refresh_from_db()
        self.assertEqual(self.race.race_date, self.row['race_date'])

    def test_multiline_detail_or_missing_row_cannot_delete_a_locked_course(self) -> None:
        other = {'name': '10km', 'distance_meter': 10000, 'fee': 20000}
        original = [self.course, other]
        Race.objects.filter(pk=self.race.pk).update(distances=original, locked_fields=['distances'])
        row = listing_row(600, '1/1').replace('10km', '22km<br>10km')
        self.assertEqual(Race.distance_names(self.crawler.parse_html(row, 2099)[0]['distances']), ['22km', '10km'])
        for markup in ('22km<br>10km', '<b>22km</b><BR /><b>10km</b>'):
            detail = self.crawler.parse_detail_html(f'<td>대회종목</td><td>{markup}</td><td>5km</td>', 600)
            self.assertEqual(Race.distance_names(detail['distances']), ['22km', '10km'])
            self.save(**detail)
        self.save(distances=[{'name': '22km'}])
        self.assertFalse(self.pending.exists())
        self.save(distances=[{'name': '22km', 'fee': 55000}])
        self.assertTrue(self.pending.get().approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [{**self.course, 'fee': 55000}, other])

    def test_legacy_truncated_proposal_is_blocked_and_a_single_wave_fee_change_is_safe(self) -> None:
        second = {**self.course, 'start_time': '11:00', 'fee': 20000}
        original = [self.course, second]
        Race.objects.filter(pk=self.race.pk).update(distances=original, locked_fields=['distances'])
        previous = RacePendingChange.objects.create(
            race=self.race, field_name='distances', old_value=json.dumps(original), new_value=json.dumps([self.course]),
        )
        self.assertFalse(previous.approve())
        self.assertFalse(self.pending.exists())
        self.save(distances=[{'name': '22km', 'start_time': '11:00', 'fee': 50000}])
        self.assertTrue(self.pending.get().approve())
        self.race.refresh_from_db()
        self.assertEqual(self.race.distances, [self.course, {**second, 'fee': 50000}])
