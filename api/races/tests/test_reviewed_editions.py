from datetime import UTC, date, datetime, time, timedelta
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.courses import race_course_options
from accounts.serializers import RaceResultInputSerializer
from races.edition_guides import GEUMSAN, GOHEUNG, MUJU
from races.models import Race
from races.serializers import RaceListSerializer, RaceSerializer


class ReviewedEditionTests(TestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            title='2027 전마협 고흥 누리호 마라톤대회', slug='2027-전마협-고흥-누리호-마라톤대회',
            race_date=date(2027, 2, 13), region='전남', location='고흥만 수변노을공원', sport='running',
            official_url='https://mara1080.com/event/c0c0a4a4-eb54-4f93-a0b8-f21d9b2bd168',
            distances=[{'name': '10km'}, {'name': '5km'}],
        )

    def test_half_is_searchable_and_recordable_without_replacing_existing_codes(self) -> None:
        expected = [('10K', '10km'), ('5K', '5km'), ('21098M', '21.0975km')]
        self.assertEqual(race_course_options(self.race), expected)
        self.assertTrue(Race.objects.by_distance_category('running', 'half').filter(pk=self.race.pk).exists())
        for serializer in (RaceListSerializer, RaceSerializer):
            self.assertEqual([row['name'] for row in serializer(self.race).data['distances']],
                             [label for _, label in expected])
        with patch('accounts.serializers.timezone.localdate', return_value=date(2027, 2, 14)):
            result = RaceResultInputSerializer(data={'course_code': '21098M', 'hours': 2}, context={'race': self.race})
            self.assertTrue(result.is_valid(), result.errors)
        self.assertEqual(len(RaceSerializer(self.race, context={'admin': True}).data['distances']), 2)
        self.race.refresh_from_db()
        self.assertEqual(len(self.race.distances or []), 2)

    def test_legacy_rows_retain_their_original_codes(self) -> None:
        for rows in (['10km', '5km'], [{'name': '10km', 'fee': None}, {'name': '5km'}]):
            with patch.object(self.race, 'distances', rows):
                with patch.object(self.race, 'slug', 'unrelated'):
                    old = race_course_options(self.race)
                self.assertEqual(race_course_options(self.race), [*old, ('21098M', '21.0975km')])
        for details in ({'fee': 35000}, {'start_time': '09:10'}, {'distance_meter': 12000}):
            self.race.distances = [{'name': '10km', **details}, {'name': '5km'}]
            self.assertEqual(len(race_course_options(self.race)), 2)

    def test_changed_edition_or_source_takes_precedence(self) -> None:
        for field, value in [('official_url', 'https://example.org'), ('race_date', date(2028, 2, 13)),
                             ('schedule_under_review', True), ('status', 'cancelled'), ('location', '변경')]:
            with self.subTest(field=field), patch.object(self.race, field, value):
                self.assertEqual(len(race_course_options(self.race)), 2)
        assert isinstance(self.race.distances, list)
        self.race.distances.append({'name': '하프', 'distance_meter': 21098})
        self.assertEqual(race_course_options(self.race)[-1], ('21098M', '하프'))

    def test_geumsan_host_is_separate_from_registration_provider(self) -> None:
        race = Race(
            title='2027 금산 인삼 웰빙 마라톤대회', slug='2027-금산-인삼-웰빙-마라톤대회',
            race_date=date(2027, 3, 13), region='충남', location='금산인삼엑스포주차장', sport='running',
            official_url='https://mara1080.com/event/6397382b-be8d-4aee-b724-68f9fad03f29',
            organizer='전국마라톤협회',
        )
        self.assertEqual(RaceSerializer(race).data['organizer'], '금산군육상연맹')
        self.assertEqual(RaceSerializer(race, context={'admin': True}).data['organizer'], '전국마라톤협회')
        with patch.object(race, 'schedule_under_review', True):
            self.assertEqual(RaceSerializer(race).data['organizer'], '전국마라톤협회')
        race.organizer = '변경된 주최'
        self.assertEqual(RaceSerializer(race).data['organizer'], '변경된 주최')

    def test_cancelled_or_invalid_imports_cannot_gain_courses(self) -> None:
        for field, value in (('description', '대회가 취소되었습니다.'), ('title', '취소'),
                             ('registration_end', date(2028, 1, 1))):
            with self.subTest(field=field), patch.object(self.race, field, value):
                self.assertEqual(len(race_course_options(self.race)), 2)

    def test_deadline_closes_detail_and_search_at_six_kst_only_for_the_reviewed_window(self) -> None:
        self.race.registration_start = date(2026, 10, 16)
        self.race.registration_end = date(2027, 1, 1)
        self.race.save()
        # The day changes in UTC while the organizer uses KST.
        for minute, expected in [(59, 'registration_open'), (60, 'registration_closed')]:
            moment = datetime(2026, 12, 31, 20, 0, tzinfo=UTC) + timedelta(minutes=minute)
            with patch('django.utils.timezone.now', return_value=moment):
                self.assertEqual(self.race.computed_status, expected)
                self.assertTrue(Race.objects.by_status(expected).filter(pk=self.race.pk).exists())
                self.assertEqual(Race.objects.registration_open().filter(pk=self.race.pk).exists(),
                                 expected == 'registration_open')
                with patch.object(self.race, 'registration_end', date(2027, 1, 2)):
                    self.assertEqual(self.race.computed_status, 'registration_open')
                with patch.object(self.race, 'official_url', 'https://example.org/updated'):
                    self.assertEqual(self.race.computed_status, 'registration_open')

    def test_partial_feed_prices_preserve_the_reviewed_choices_and_record_codes(self) -> None:
        # Public import shapes observed on 2026-12-17. A 5 km price can
        # describe just one option, even when it matches perfectly.
        for edition, five in ((GOHEUNG, 35000), (GEUMSAN, 15000)):
            rows = [{'name': '10km', 'distance_meter': 10000, 'fee': 50000},
                    {'name': '5km', 'distance_meter': 5000, 'fee': five}]
            if edition is GEUMSAN:
                rows.insert(0, {'name': '21.0975km', 'distance_meter': 21098})
            for order in (rows, list(reversed(rows))):
                with self.subTest(slug=edition.slug, first=order[0]['name']):
                    race = Race(**edition.identity(), title='대회', start_time=time(9), organizer=edition.organizer,
                                registration_end=edition.deadline, distances=order)
                    detail = RaceSerializer(race).data
                    listing = RaceListSerializer(race).data
                    self.assertEqual(len(detail['distances']), 3)
                    self.assertIn(('21098M', '21.0975km'), race_course_options(race))
                    self.assertEqual(listing['entry_fee'], detail['entry_fee'])
                    self.assertEqual(len(listing['entry_fee']), 4)
                    self.assertEqual(detail['entry_guide']['cutoff'], '06:00:00')
                    self.assertEqual(RaceSerializer(race, context={'admin': True}).data['distances'], order)
                    choices = {row['distance']: row['fee'] for row in listing['entry_fee']}
                    if edition is GEUMSAN:
                        self.assertEqual(choices['5km 금산군민'], '15000')
                        self.assertEqual(choices['5km 타지역'], '40000')
                        self.assertIn('금산군민', listing['minimum_condition'])
                    else:
                        self.assertEqual(choices['10km 짝꿍런'], '50000')
                        self.assertEqual(choices['하프'], '50000')

    def test_partial_import_uses_revision_only_when_the_public_guide_still_matches(self) -> None:
        rows = [{'name': '10km', 'distance_meter': 10000, 'fee': 50000},
                {'name': '5km', 'distance_meter': 5000, 'fee': 35000}]
        Race.objects.filter(pk=self.race.pk).update(
            start_time=time(9), registration_end=GOHEUNG.deadline, organizer=GOHEUNG.organizer,
            distances=rows, updated_at=datetime(2026, 12, 13, 1, tzinfo=UTC),
        )
        result = self.client.get(reverse('sitemap')).json()
        self.assertEqual(result['races'][0]['lastmod'], '2026-12-17')
        self.assertEqual(result['calendarLastmod']['2027'], '2026-12-17')
        rows[1]['fee'] = 60000
        Race.objects.filter(pk=self.race.pk).update(distances=rows)
        result = self.client.get(reverse('sitemap')).json()
        self.assertNotIn('lastmod', result['races'][0])
        self.assertEqual(result['calendarLastmod']['2027'], '2026-12-13')

    def test_changed_fees_win_even_if_the_price_belongs_to_another_course(self) -> None:
        for edition in (GOHEUNG, GEUMSAN):
            for fee in (0, 35000, 60000):
                with self.subTest(edition=edition.slug, fee=fee):
                    rows = [{'name': '10km', 'distance_meter': 10000, 'fee': fee},
                            {'name': '5km', 'distance_meter': 5000}]
                    if edition is GEUMSAN:
                        rows.append({'name': '21.0975km', 'distance_meter': 21098})
                    race = Race(**edition.identity(), title='대회', start_time=time(9), organizer=edition.organizer,
                                registration_end=edition.deadline, distances=rows)
                    public = RaceSerializer(race).data
                    self.assertNotIn('entry_guide', public)
                    self.assertEqual(public['distances'], rows)
                    self.assertEqual(public['entry_fee'], [{'distance': '10km', 'fee': str(fee)}])

    def test_reviewed_prices_and_options_are_shared_without_inventing_result_categories(self) -> None:
        for edition, amounts in [(MUJU, [50000, 70000]), (GOHEUNG, [35000, 50000, 50000, 50000]),
                                 (GEUMSAN, [15000, 40000, 50000, 50000])]:
            with self.subTest(slug=edition.slug):
                rows = [{'name': f'{m}m', 'distance_meter': m} for m in edition.meters]
                if edition is GOHEUNG:
                    rows = [{'name': '10km', 'distance_meter': 10000}, {'name': '5km', 'distance_meter': 5000}]
                race = Race(**edition.identity(), title='대회', region='전남', start_time=time(9),
                            registration_end=edition.deadline, distances=rows,
                            organizer='전국마라톤협회' if edition is GEUMSAN else edition.organizer)
                public = RaceSerializer(race).data
                listing = RaceListSerializer(race).data
                self.assertEqual(public['organizer'], edition.organizer)
                self.assertEqual(len(public['distances']), len(edition.meters))
                self.assertEqual([row['price'] for row in public['entry_guide']['entries']], amounts)
                self.assertEqual(public['entry_fee'], listing['entry_fee'])
                self.assertNotIn('entry_guide', listing)
                if edition is GEUMSAN:
                    self.assertIn('금산군민', listing['minimum_condition'])
                self.assertNotIn('entry_guide', RaceSerializer(race, context={'admin': True}).data)
                for field, value in [('registration_end', None), ('schedule_under_review', True),
                                     ('status', 'cancelled'), ('official_url', ''), ('organizer', '새 주최')]:
                    with patch.object(race, field, value):
                        self.assertNotIn('entry_guide', RaceSerializer(race).data)
                rows[0]['fee'] = 60000
                self.assertNotIn('entry_guide', RaceSerializer(race).data)
