from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from races.models import Race, RacePendingChange


class RaceEditionTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.today = timezone.localdate()
        self.day = self.today + timedelta(days=45)
        self.previous = self.day.replace(year=self.day.year - 1, day=min(self.day.day, 28))
        self.yesterday = self.today - timedelta(days=1)

    def race(self, slug: str, title: str, **overrides: Any) -> Race:
        fields: dict[str, Any] = {
            'slug': slug, 'title': title, 'sport': 'running', 'region': '경기', 'location': '수원',
            'race_date': self.day, 'registration_start': self.today - timedelta(days=15),
            'registration_end': self.today + timedelta(days=10),
            'distances': [{'name': '하프', 'distance_meter': 21098}],
        }
        fields.update(overrides)
        return Race.objects.create(**fields)

    def archive(self, title: str) -> Race:
        return self.race('archive', title, race_date=self.previous,
                         registration_start=None, registration_end=None)

    def past(self, slug: str, offset: int, **overrides: Any) -> Race:
        fields: dict[str, Any] = {
            'race_date': self.previous + timedelta(days=offset),
            'registration_start': None, 'registration_end': None,
        }
        return self.race(slug, f'수원 달리기 {slug}', **(fields | overrides))

    def detail(self, race: Race) -> dict[str, Any]:
        with patch('races.views.track'):
            response = self.client.get(reverse('race-detail', kwargs={'slug': race.slug}))
        self.assertEqual(response.status_code, 200)
        data: dict[str, Any] = response.json()
        top = ([data['nextEdition']] if data['nextEdition'] else []) + data['nearbyRaces']
        ids = [race.pk, *(row['id'] for row in top)]
        ids.extend(row['id'] for group in data['relatedRaces'] for row in group['races'])
        self.assertEqual(len(ids), len(set(ids)))
        return data

    def test_past_link_is_separate_from_next_edition_nearby_and_related(self) -> None:
        source = self.archive('제1회 수원 호수마라톤')
        edition = self.race('next', '제2회 수원 호수마라톤', status='registration_closed')
        nearby = self.race('near', '광교 하프마라톤')
        related = self.race('away', '제주 하프마라톤', region='제주')
        before = self.detail(source)
        self.assertEqual(before['nextEdition']['id'], edition.pk)
        self.assertEqual([r['id'] for r in before['nearbyRaces']], [nearby.pk])
        self.assertEqual([r['id'] for s in before['relatedRaces'] for r in s['races']], [related.pk])

        other = self.past('한강-달리기', -7)
        after = self.detail(source)
        self.assertEqual(after['pastRaces'], [{
            'id': other.pk, 'slug': other.slug, 'title': other.title, 'raceDate': other.race_date.isoformat(),
        }])
        for key in ('nextEdition', 'nearbyRaces', 'relatedRaces'):
            self.assertEqual(after[key], before[key])

    def test_past_links_match_exact_region_and_sport_within_45_days_of_start(self) -> None:
        source = self.past('source', 0, race_end_date=self.previous + timedelta(days=3))
        previous = self.past('previous', -45)
        following = self.past('following', 45)
        same_day = self.past('same-day', 0)
        self.past('too-early', -46, race_end_date=self.previous - timedelta(days=44))
        self.past('too-late', 46)
        self.past('same-metro', 1, region='서울')
        self.past('other-sport', -1, sport='swimming')
        links = self.detail(source)['pastRaces']
        self.assertCountEqual([r['id'] for r in links], [previous.pk, same_day.pk, following.pk])

    def test_past_links_require_public_confirmed_schedules_on_both_sides(self) -> None:
        from races.services.race_editions import past_races

        source = self.past('source', 0)
        valid = self.past('valid', 3)
        pending = self.past('pending', 1)
        RacePendingChange.objects.create(race=pending, field_name='race_date')
        excluded = [
            pending,
            self.past('cancelled', 1, status='cancelled'),
            self.past('notice', 1, description='대회가 취소되었습니다.'),
            self.past('review', -1, schedule_under_review=True),
            self.past('disputed', 1, organizer_review={'race_date': {}}),
            self.past('invalid', -1, registration_end=self.previous),
        ]
        Race.objects.bulk_create([
            Race(slug='broken/path', title='잘못된 주소', sport='running', region='경기', race_date=self.previous),
            Race(slug='empty', title='...', sport='running', region='경기', race_date=self.previous),
        ])
        self.assertEqual(past_races(source), [valid])
        for race in excluded:
            with self.subTest(slug=race.slug):
                self.assertEqual(past_races(race), [])

    def test_past_links_take_the_nearest_four_without_reserving_either_side(self) -> None:
        source = self.past('source', 0)
        self.past('popular', -45, view_count=99999)
        for offset in (4, 1, 3, 2):
            self.past(f'later-{offset}', offset)
        self.assertEqual([r['slug'] for r in self.detail(source)['pastRaces']],
                         ['later-1', 'later-2', 'later-3', 'later-4'])

        self.past('earlier', -1)
        self.past('same-day-first', 0)
        self.past('same-day-second', 0)
        self.assertEqual([r['slug'] for r in self.detail(source)['pastRaces']],
                         ['same-day-first', 'same-day-second', 'earlier', 'later-1'])

    def test_past_links_skip_unknown_regions_and_sports_without_querying(self) -> None:
        from races.services.race_editions import past_races

        for index, fields in enumerate(({'region': '기타'}, {'region': ''}, {'sport': 'unknown'})):
            source = self.past(f'unknown-{index}', 0, **fields)
            self.past(f'neighbor-{index}', 1, **fields)
            with self.subTest(fields=fields), self.assertNumQueries(0):
                self.assertEqual(past_races(source), [])

    def test_past_links_only_query_for_confirmed_finished_details(self) -> None:
        from races.serializers import PastRaceSerializer
        from races.services.race_editions import past_races

        current = self.race('current', '진행 중인 대회', race_date=self.yesterday, race_end_date=self.today,
                            registration_start=None, registration_end=None)
        future = self.race('future', '접수 중인 대회', race_date=self.today + timedelta(days=14))
        review = self.past('review', 0, schedule_under_review=True)
        finished = self.race('finished', '어제 끝난 대회', race_date=self.yesterday,
                             registration_start=None, registration_end=None)
        with self.assertNumQueries(0):
            for source in (current, future, review):
                self.assertEqual(past_races(source), [])
        self.assertEqual(past_races(finished), [])

        for day in range(2, 32):
            self.race(f'past-{day}', '지난 대회', race_date=self.today - timedelta(days=day),
                      registration_start=None, registration_end=None)
        with self.assertNumQueries(1):
            data = PastRaceSerializer(past_races(finished), many=True).data
            self.assertEqual([r['slug'] for r in data], ['past-2', 'past-3', 'past-4', 'past-5'])

    def test_next_edition_beats_popularity_and_survives_spacing_changes(self) -> None:
        old = self.archive(f'{self.previous.year} 나눔레이스 인 용인')
        self.race('popular', '인기 하프마라톤', registration_end=self.today, view_count=99999)
        match = self.race('next', f'{self.day.year} 나눔 레이스 인 용인')
        data = self.detail(old)
        self.assertEqual(data['nextEdition']['id'], match.pk)
        self.assertEqual(data['nextEdition']['status'], 'registration_open')
        self.assertEqual(data['nearbyRaces'], [])

    def test_optional_event_suffix_preserves_region_and_edition_checks(self) -> None:
        old = self.archive('제11회 김대중 평화 마라톤 대회')
        match = self.race('next', '제12회 김대중 평화 마라톤')
        self.race('other', '제12회 김대중 평화 마라톤 대회', region='부산')
        self.assertEqual(self.detail(old)['nextEdition']['id'], match.pk)

    def test_short_names_need_the_same_official_host_and_region(self) -> None:
        old = self.race('old', '버닝런', race_date=self.previous, official_url='http://www.example.org/')
        self.race('other', '버닝런', official_url='https://other.org')
        self.race('elsewhere', '버닝런', official_url='https://example.org/', region='서울')
        self.assertIsNone(self.detail(old)['nextEdition'])
        match = self.race('match', '버닝런 대회', official_url='https://example.org/event')
        self.assertEqual(self.detail(old)['nextEdition']['id'], match.pk)

    def test_unspecified_new_region_needs_a_distinct_name_and_official_host(self) -> None:
        title = '고성 아이언맨 70.3'
        old = self.race('old', title, race_date=self.previous, region='경남', official_url='https://www.example.org/')
        self.race('different', title, region='기타', official_url='https://example.net/')
        self.race('malformed', title, region='기타', official_url='https://[unclosed')
        self.assertIsNone(self.detail(old)['nextEdition'])
        match = self.race('next', title + ' 대회', region='기타', official_url='https://example.org/schedule')
        self.assertEqual(self.detail(old)['nextEdition']['id'], match.pk)

    def test_upcoming_numbered_edition_is_kept_without_suggesting_registration(self) -> None:
        old = self.archive('제 27 회 이천 도자기 마라톤')
        match = self.race('next', '제28회 이천도자기마라톤', registration_start=self.today + timedelta(days=5))
        self.race('alternative', '접수 중인 다른 마라톤')
        data = self.detail(old)
        self.assertEqual(data['nextEdition']['id'], match.pk)
        self.assertEqual(data['nextEdition']['status'], 'upcoming')
        self.assertEqual(data['nearbyRaces'], [])

    def test_closed_next_edition_stays_visible_with_open_nearby_alternatives(self) -> None:
        old = self.archive(f'{self.previous.year} 경기수원국제하프마라톤')
        match = self.race('next', f'{self.day.year} 경기수원국제하프마라톤', registration_end=self.yesterday)
        self.race('far', '제주 하프마라톤', region='제주', location='제주', view_count=9999)
        self.race('short', '수원 5km', distances=[{'name': '5km', 'distance_meter': 5000}])
        self.race('other-sport', '수원 자전거 대회', sport='cycling')
        nearby = self.race('near', '수원 호수마라톤', registration_end=self.today)
        data = self.detail(old)
        self.assertEqual(data['nextEdition']['id'], match.pk)
        self.assertEqual(data['nextEdition']['status'], 'registration_closed')
        self.assertEqual([r['id'] for r in data['nearbyRaces']], [nearby.pk])
        self.assertEqual(data['nearbyRaces'][0]['status'], 'registration_open')

    def test_different_series_and_disputed_schedules_cannot_be_next_edition(self) -> None:
        old = self.archive('제18회 수원 10km 봄 마라톤')
        title = '제19회 수원 10km 봄 마라톤'
        self.race('season', title.replace('봄', '가을'))
        self.race('distance', title.replace('10km', '20km'))
        self.race('region', title, region='부산')
        self.race('sport', title, sport='swimming')
        self.race('cancelled', title, status='cancelled')
        self.race('review', title, schedule_under_review=True)
        self.race('invalid', title, registration_end=self.day + timedelta(days=1))
        RacePendingChange.objects.create(race=self.race('pending', title), field_name='race_date')
        self.assertIsNone(self.detail(old)['nextEdition'])

    def test_closed_source_without_successor_never_pads_with_unavailable_races(self) -> None:
        source = self.race('source', '수원 봄 하프마라톤', status='registration_closed')
        self.race('closed', '마감 대회', registration_end=self.yesterday)
        self.race('future', '접수 예정 대회', registration_start=self.today + timedelta(days=1))
        self.race('unknown', '접수 미정 대회', registration_start=None, registration_end=None)
        self.race('cancelled', '취소 대회', status='cancelled')
        self.race('review', '검토 대상', schedule_under_review=True)
        self.race('invalid', '날짜 오류', registration_end=self.day + timedelta(days=1))
        RacePendingChange.objects.create(race=self.race('pending', '변경 대기'), field_name='registration_end')
        data = self.detail(source)
        self.assertIsNone(data['nextEdition'])
        self.assertEqual(data['nearbyRaces'], [])

    def test_only_unavailable_source_gets_up_to_three_local_substitutes(self) -> None:
        old = self.archive('수원시민 하프마라톤')
        closed = self.race('closed', '광교 하프마라톤', status='registration_closed')
        cancelled = self.race('cancelled', '수원 호수마라톤', status='cancelled')
        races = [self.race(f'open-{i}', f'경기 마라톤 코스 {i}') for i in range(4)]
        for source in (old, closed, cancelled):
            with self.subTest(source=source.slug):
                ids = [row['id'] for row in self.detail(source)['nearbyRaces']]
                self.assertEqual(len(ids), 3)
                self.assertLessEqual(set(ids), {r.pk for r in races})
        self.assertEqual(self.detail(races[0])['nearbyRaces'], [])

    def test_location_and_course_match_before_popularity_even_for_secondary_courses(self) -> None:
        old = self.archive('수원 겨울 하프마라톤')
        old.distances = ['하프', '5km']
        old.save(update_fields=['distances'])
        short = self.race('short', '수원 5km', distances=['5km'], view_count=99999)
        nearby = self.race('near', '이천 로드레이스', distances=['32km', '21.0975km'])
        metro = self.race('metro', '한강 하프', region='서울', distances=['하프', '5km'])
        self.race('far', '제주 하프', region='제주')
        self.race('unknown', '지역 미확인 하프', region='기타')
        data = self.detail(old)
        self.assertEqual([row['id'] for row in data['nearbyRaces']], [nearby.pk, metro.pk, short.pk])

    def test_coordinates_override_administrative_boundaries(self) -> None:
        source = self.race('source', '수원 하프마라톤', status='registration_closed',
                           latitude='37.2636', longitude='127.0286')
        self.race('far', '경기 북부 하프', latitude='38.10', longitude='127.06')
        across = self.race('across', '천안 하프', region='충남', latitude='36.8151', longitude='127.1139')
        same = self.race('same', '화성 하프', latitude='37.20', longitude='126.99')
        self.assertEqual([row['id'] for row in self.detail(source)['nearbyRaces']], [same.pk, across.pk])

    def test_repeated_number_and_ambiguous_successor_are_not_assumed(self) -> None:
        old = self.archive('제18회 수원 호수마라톤')
        self.race('prior', '제17회 수원 호수마라톤')
        self.race('repeat', '제18회 수원 호수마라톤')
        self.assertIsNone(self.detail(old)['nextEdition'])
        self.race('ambiguous-1', '제19회 수원 호수마라톤')
        self.race('ambiguous-2', '제19회 수원 호수 마라톤')
        self.assertIsNone(self.detail(old)['nextEdition'])

    def test_current_race_never_reappears_as_alternative_to_closed_next_edition(self) -> None:
        source = self.race('one', '제1회 수원 호수마라톤')
        self.race('two', '제2회 수원 호수마라톤', race_date=self.day + timedelta(days=10),
                  status='registration_closed')
        other = self.race('other', '인근 하프마라톤')
        self.assertEqual([row['id'] for row in self.detail(source)['nearbyRaces']], [other.pk])

    def test_many_candidates_do_not_trigger_one_query_per_race(self) -> None:
        from races.services.race_editions import race_options

        old = self.archive(f'{self.previous.year} 경기수원국제하프마라톤')
        match = self.race('next', f'{self.day.year} 경기수원국제하프마라톤', status='registration_closed')
        for index in range(40):
            self.race(f'popular-{index}', f'지역 대회 {index}', view_count=1000, distances=['5km'])
        alternative = self.race('unpopular', '지역 하프 대회', distances=['10km', 'Half'])
        with self.assertNumQueries(4):
            self.assertEqual(race_options(old), (match, [alternative]))

    def test_closed_edition_with_missing_data_uses_previous_course_and_same_venue(self) -> None:
        old = self.race('old', '제4회 호수달리기', race_date=self.previous, latitude='37.26',
                        longitude='127.02', registration_start=None, registration_end=None)
        self.race('next', '제5회 호수달리기', status='registration_closed', distances=None)
        self.race('far', '북부 하프', latitude='38.14', longitude='127.05')
        self.race('short', '인근 단거리', distances=['5km'])
        half = self.race('half', '인근 하프', distances=['하프'])
        self.assertEqual([r['id'] for r in self.detail(old)['nearbyRaces']], [half.pk])
