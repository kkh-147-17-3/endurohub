"""Which finished race pages stay in Google's index.

The races, dates and boundaries are the examples approved on 2027-01-02.
"""

from datetime import date, datetime, time
from typing import Any
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from races.models import Race, Review
from races.services.google_index import google_excluded

KST = ZoneInfo('Asia/Seoul')
FEE: dict[str, Any] = {'distances': [{'name': '하프', 'fee': 50000}, {'name': '10km'}]}
MAP: dict[str, Any] = {'course_images': ['courses/map.webp']}
START: dict[str, Any] = {'start_time': time(9)}


def text(syllable: str) -> dict[str, Any]:
    return {'description': syllable * 150}


@override_settings(PAST_RACE_NOINDEX_ENABLED=True)
class GoogleIndexTests(TestCase):
    def race(self, title: str, day: str, **fields: Any) -> Race:
        values: dict[str, Any] = {
            'slug': f'race-{Race.objects.count()}', 'sport': 'running', 'region': '서울', 'location': '서울',
        }
        return Race.objects.create(title=title, race_date=date.fromisoformat(day), **(values | fields))

    def review(self, race: Race, comment: str) -> None:
        Review.objects.create(race=race, rating=5, comment=comment)

    def excluded(self, *races: Race, at: str = '2027-01-02 12:00') -> set[int]:
        now = datetime.fromisoformat(at).replace(tzinfo=KST)
        with patch('django.utils.timezone.now', return_value=now):
            return google_excluded(races)

    def test_a_page_stays_through_day_60_in_korean_time(self) -> None:
        race = self.race('평화의섬 2026 국무총리기 생활체육구간마라톤', '2026-11-07')
        self.assertEqual(self.excluded(race, at='2027-01-06 23:59'), set())
        self.assertEqual(self.excluded(race, at='2027-01-07 00:00'), {race.pk})

    def test_the_60_days_start_after_the_last_day_of_a_longer_race(self) -> None:
        race = self.race('이틀간 열린 대회', '2026-11-14', race_end_date=date(2026, 11, 15))
        self.assertEqual(self.excluded(race, at='2027-01-14 12:00'), set())
        self.assertEqual(self.excluded(race, at='2027-01-15 12:00'), {race.pk})

    def test_races_that_have_not_finished_are_never_excluded(self) -> None:
        today = self.race('오늘 열리는 대회', '2027-01-02')
        ongoing = self.race('오래 열리는 대회', '2026-10-01', race_end_date=date(2027, 1, 2))
        cancelled = self.race('열리기 전에 취소된 대회', '2027-03-01', status='cancelled')
        self.assertEqual(self.excluded(today, ongoing, cancelled), set())

    def test_public_reviews_keep_a_page_once_they_reach_50_characters_together(self) -> None:
        brief = self.race('2026 선양 맨몸마라톤', '2026-01-01')
        self.review(brief, '좋았습니다 다음에도')
        short = self.race('49자 리뷰', '2026-01-01')
        self.review(short, '가' * 49)
        enough = self.race('두 리뷰를 합쳐 50자', '2026-01-01')
        self.review(enough, '가' * 20)
        self.review(enough, '나' * 30)
        self.assertEqual(self.excluded(brief, short, enough), {brief.pk, short.pk})

    def test_a_recap_link_added_by_an_operator_keeps_a_page(self) -> None:
        recap = self.race('후기 링크가 있는 대회', '2026-01-01', recap_url='https://blog.endurohub.kr/recap')
        blank = self.race('빈 후기 링크', '2026-01-01', recap_url='')
        self.assertEqual(self.excluded(recap, blank), {blank.pk})

    def test_three_of_the_four_preparation_items_keep_a_page(self) -> None:
        kept = [
            self.race('코스 지도만 없는 대회', '2026-10-17', **FEE, **START, **text('가')),
            self.race('참가비만 없는 대회', '2026-10-17', **MAP, **START, **text('나')),
            self.race('출발 시각만 없는 대회', '2026-10-17', **FEE, **MAP, **text('다')),
            self.race('소개만 없는 대회', '2026-10-17', **FEE, **MAP, **START),
        ]
        dropped = [
            self.race('2026 JTBC 마라톤', '2026-11-01', **FEE, **START),
            self.race('지도와 소개만 있는 대회', '2026-10-17', **MAP, **text('라')),
            self.race('정보가 없는 대회', '2026-10-17'),
        ]
        self.assertEqual(self.excluded(*kept, *dropped), {race.pk for race in dropped})

    def test_preparation_items_count_what_the_public_page_shows(self) -> None:
        kept = [
            self.race('무료 대회', '2026-10-17', distances=[{'name': '6.1km', 'fee': 0}], **MAP, **START),
            self.race('코스별 출발 시각', '2026-10-17', distances=[{'name': '하프', 'fee': 50000, 'start_time': '09:00'}], **MAP),
            self.race('직접 올린 지도', '2026-10-17', course_image_uploads=['races/map.png'], **FEE, **START),
            self.race('서식이 섞인 소개', '2026-10-17', description=f'<p>{"가" * 150}</p>', **FEE, **START),
        ]
        dropped = [
            self.race('금액이 없는 코스', '2026-10-17', distances=[{'name': '하프', 'fee': None}], **MAP, **START),
            self.race('확인 중인 출발 시각', '2026-10-17', organizer_review={'start_time': {}}, **FEE, **MAP, **START),
            self.race('149자와 공백, 기호', '2026-10-17', description='가' * 149 + ' .,!_\n' * 20, **FEE, **START),
            self.race('제목을 반복한 소개', '2026-10-17', description='제목을 반복한 소개', **FEE, **START),
        ]
        self.assertEqual(self.excluded(*kept, *dropped), {race.pk for race in dropped})

    def test_preparation_details_expire_425_days_after_the_last_day(self) -> None:
        race = self.race('2026 경주국제마라톤', '2026-10-17', **FEE, **START, **text('가'))
        self.assertEqual(self.excluded(race, at='2027-12-16 23:59'), set())
        self.assertEqual(self.excluded(race, at='2027-12-17 00:00'), {race.pk})

    def test_a_description_shared_with_another_race_is_not_its_own_introduction(self) -> None:
        shared = {'description': '같은 주최사가 두 대회에 똑같이 쓴 안내문입니다. ' * 8}
        half = self.race('2026대구세계마스터즈 하프마라톤대회', '2026-10-17', **FEE, **START, **shared)
        self.assertEqual(self.excluded(half), set())
        short = self.race('2026대구세계마스터즈 10km대회', '2026-10-17', **FEE, **START, **shared)
        self.assertEqual(self.excluded(half, short), {half.pk, short.pk})
        self.assertEqual(self.excluded(half), {half.pk})

    def test_a_hidden_duplicate_neither_shares_its_text_nor_replaces_an_older_edition(self) -> None:
        official = {'official_url': 'http://www.kksports.kr/'}
        listed = self.race('소외계층돕기 제15회 행복한가게 마라톤', '2026-04-11', slug='소외계층돕기-제15회-행복한가게-마라톤',
                           **official, **FEE, **START, **text('가'))
        self.race('제15회 행복한가게마라톤', '2026-04-11', slug='제15회-행복한가게마라톤', **official, **text('가'))
        older = self.race('제14회 행복한가게마라톤', '2026-03-01', **FEE, **MAP, **START)
        self.assertEqual(self.excluded(listed, older), set())

    def test_a_cancelled_race_is_excluded_even_with_every_detail(self) -> None:
        complete = {**FEE, **MAP, **START}
        confirmed = self.race('제7회 휴먼레이스(취소)', '2026-10-17', **complete)
        status_only = self.race('공식 취소된 대회', '2026-10-17', status='cancelled', **complete)
        announced = self.race('공지로 취소된 대회', '2026-10-17', description='대회가 취소되었습니다.', **complete)
        held = self.race('예정대로 열린 대회', '2026-10-17', description='우천 시 대회를 취소합니다.', **complete)
        self.assertEqual(self.excluded(confirmed, status_only, announced, held),
                         {confirmed.pk, status_only.pk, announced.pk})

    def test_an_older_edition_gives_way_to_a_newer_page_even_after_that_one_finished(self) -> None:
        complete = {**FEE, **MAP, **START}
        old = self.race('제15회 양천마라톤', '2026-04-11', **complete)
        self.race('제16회 양천마라톤대회', '2027-04-10')
        ridge = self.race('제37회 지리산 화대종주UTMB', '2026-05-24', sport='trail_running', region='경남', **complete)
        self.race('제38회 지리산화대종주 UTMB', '2026-08-15', sport='trail_running', region='경남')
        alone = self.race('제9회 다음 회차가 없는 대회', '2026-04-11', **complete)
        self.assertEqual(self.excluded(old, ridge, alone), {old.pk, ridge.pk})

    def test_only_a_listed_edition_that_was_not_cancelled_replaces_an_older_page(self) -> None:
        complete = {**FEE, **MAP, **START}
        seaside = self.race('2026 제 1회 경기신문 씨사이드 마라톤대회', '2026-05-16', region='경기', **complete)
        self.race('제2회 경기신문 씨사이드 마라톤(대회취소)', '2026-09-12', region='경기')
        disputed = self.race('제3회 일정 확인 마라톤', '2026-04-11', **complete)
        self.race('제4회 일정 확인 마라톤', '2027-04-10', schedule_under_review=True)
        elsewhere = self.race('제5회 한마음 달리기', '2026-04-11', **complete)
        self.race('제6회 한마음 달리기', '2027-04-10', region='제주')
        self.assertEqual(self.excluded(seaside, disputed, elsewhere), set())

    def test_reviews_keep_an_older_edition_that_already_has_a_newer_page(self) -> None:
        race = self.race('2026 경기수원국제하프마라톤', '2026-02-22', region='경기')
        self.race('2027 경기수원국제하프마라톤', '2027-02-28', region='경기')
        self.assertEqual(self.excluded(race), {race.pk})
        self.review(race, '가' * 75)
        self.assertEqual(self.excluded(race), set())

    def test_a_reviewed_rename_counts_as_a_newer_edition(self) -> None:
        complete = {**FEE, **MAP, **START}
        old = self.race('2026 금강울트라마라톤', '2026-03-28', pk=65, region='세종', **complete)
        self.assertEqual(self.excluded(old), set())
        new = self.race('충청권 4개 시도 순회 2027 금강울트라마라톤', '2027-05-22', pk=774, region='세종')
        self.assertEqual(self.excluded(old), {old.pk})
        Race.objects.filter(pk=new.pk).update(status='cancelled')
        self.assertEqual(self.excluded(old), set())
        Race.objects.filter(pk=new.pk).update(status=None, race_date=old.race_date)
        self.assertEqual(self.excluded(old), set())

    def test_a_reviewed_introduction_counts_only_for_the_edition_it_was_written_for(self) -> None:
        race = self.race('제24회 청원생명쌀대청호마라톤', '2026-10-17', pk=145, region='충북', **FEE, **START)
        self.assertEqual(self.excluded(race), set())
        Race.objects.filter(pk=race.pk).update(title='제25회 청원생명쌀대청호마라톤')
        self.assertEqual(self.excluded(race), {race.pk})

    def test_a_page_with_google_clicks_can_be_kept_on_its_own(self) -> None:
        clicked = self.race('클릭이 확인된 취소 대회', '2026-04-11', status='cancelled')
        other = self.race('클릭이 없는 취소 대회', '2026-04-11', status='cancelled')
        with patch('races.services.google_index.KEPT', {clicked.pk}):
            self.assertEqual(self.excluded(clicked, other), {other.pk})

    def test_a_larger_catalog_needs_no_more_queries(self) -> None:
        recent = self.race('아직 60일이 안 된 대회', '2026-12-20')
        old = [self.race(f'{name} 한강 노을 달리기', '2026-04-11', **FEE, **text(name)) for name in '가나다']
        with self.assertNumQueries(0):
            self.excluded(recent)
        with self.assertNumQueries(3):
            self.excluded(*old[:1])
        with self.assertNumQueries(3):
            self.excluded(*old)


class GoogleIndexApiTests(APITestCase):
    def setUp(self) -> None:
        now = datetime(2027, 1, 2, 12, tzinfo=KST)
        clock = patch('django.utils.timezone.now', return_value=now)
        clock.start()
        self.addCleanup(clock.stop)
        self.old = self.race('지난-봄-대회', '2026-04-11')
        self.race('다음-봄-대회', '2027-04-10')

    def race(self, slug: str, day: str, **fields: Any) -> Race:
        return Race.objects.create(slug=slug, title=slug.replace('-', ' '), race_date=date.fromisoformat(day),
                                   sport='running', region='서울', location='서울', **fields)

    def listed(self) -> set[str]:
        return {race['slug'] for race in self.client.get(reverse('sitemap')).json()['races']}

    @override_settings(PAST_RACE_NOINDEX_ENABLED=True)
    def test_the_sitemap_drops_an_excluded_page_but_keeps_its_month(self) -> None:
        sitemap = self.client.get(reverse('sitemap')).json()
        self.assertEqual([race['slug'] for race in sitemap['races']], ['다음-봄-대회'])
        self.assertEqual(sitemap['calendarMonths'], [{'year': 2026, 'month': 4}, {'year': 2027, 'month': 4}])
        self.assertEqual(set(sitemap['calendarLastmod']), {'2026', '2026-04', '2027', '2027-04'})

    def test_nothing_is_excluded_until_an_operator_turns_it_on(self) -> None:
        self.assertEqual(self.listed(), {'지난-봄-대회', '다음-봄-대회'})
        with override_settings(PAST_RACE_NOINDEX_ENABLED=True):
            self.assertEqual(self.listed(), {'다음-봄-대회'})

    def detail(self, slug: str) -> dict[str, Any]:
        with patch('races.views.track'):
            response = self.client.get(reverse('race-detail', kwargs={'slug': slug}))
        self.assertEqual(response.status_code, 200)
        data: dict[str, Any] = response.json()
        return data

    def test_only_the_detail_of_an_excluded_race_says_so(self) -> None:
        before = self.detail('지난-봄-대회')
        self.assertNotIn('googleNoindex', before)
        with override_settings(PAST_RACE_NOINDEX_ENABLED=True):
            excluded = self.detail('지난-봄-대회')
            self.assertIs(excluded.pop('googleNoindex'), True)
            self.assertNotIn('googleNoindex', self.detail('다음-봄-대회'))
        for page in (before, excluded):
            page['race'].pop('viewCount')
        self.assertEqual(excluded, before)

    @override_settings(PAST_RACE_NOINDEX_ENABLED=True)
    def test_pages_that_were_never_listed_keep_their_own_signals(self) -> None:
        official = 'http://www.kksports.kr/'
        self.race('소외계층돕기-제15회-행복한가게-마라톤', '2026-04-11', official_url=official)
        self.race('제15회-행복한가게마라톤', '2026-04-11', official_url=official)
        self.race('일정-확인-중인-대회', '2026-04-11', schedule_under_review=True)
        self.assertEqual(self.listed(), {'다음-봄-대회'})
        duplicate = self.detail('제15회-행복한가게마라톤')
        self.assertEqual(duplicate['canonicalSlug'], '소외계층돕기-제15회-행복한가게-마라톤')
        self.assertNotIn('googleNoindex', duplicate)
        self.assertNotIn('googleNoindex', self.detail('일정-확인-중인-대회'))
        self.assertIn('googleNoindex', self.detail('소외계층돕기-제15회-행복한가게-마라톤'))
