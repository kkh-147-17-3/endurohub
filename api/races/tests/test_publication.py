from datetime import date, time
from unittest.mock import patch

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from races.models import Race
from races.publication import PAIRS, WINTER, preferred_slug, public_description, public_races
from races.serializers import RaceSerializer


class PublicRaceTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)

    def test_only_reviewed_pairs_share_a_public_listing_and_keep_separate_details(self) -> None:
        for pair in PAIRS:
            with self.subTest(slug=pair.secondary):
                old, new = [
                    Race.objects.create(title=slug, slug=slug, race_date=pair.day, sport=pair.sport,
                                        region=pair.region, location='대회장', official_url=pair.official)
                    for slug in (pair.secondary, pair.preferred)
                ]
                self.assertEqual(list(public_races().filter(pk__in=[old.pk, new.pk])), [new])
                self.assertEqual(preferred_slug(old), new.slug)
                self.assertIsNone(preferred_slug(new))
                with patch('races.views.track'):
                    detail = self.client.get(reverse('race-detail', kwargs={'slug': old.slug})).json()
                self.assertEqual(detail['race']['id'], old.pk)
                self.assertEqual(detail['canonicalSlug'], new.slug)
                sitemap = self.client.get(reverse('sitemap')).json()
                urls = {row['slug'] for row in sitemap['races']}
                self.assertIn(new.slug, urls)
                self.assertNotIn(old.slug, urls)
                for changes in ({'schedule_under_review': True}, {'official_url': 'https://example.org'},
                                {'race_date': date(2031, 2, 2)}, {'status': 'cancelled'},
                                {'registration_end': date(2031, 3, 1)}):
                    Race.objects.filter(pk=new.pk).update(**changes)
                    self.assertTrue(public_races().filter(pk=old.pk).exists())
                    self.assertIsNone(preferred_slug(old))
                    Race.objects.filter(pk=new.pk).update(**{key: getattr(new, key) for key in changes})
                new.delete()
                self.assertTrue(public_races().filter(pk=old.pk).exists())
                self.assertIsNone(preferred_slug(old))

    def test_css_entities_and_real_markup_become_readable_text(self) -> None:
        css = "@import url('https://example.org/a;b'); body { font-family: test; } @media print { a { color: red } }"
        self.assertEqual(public_description('대회명 ' + css + ' 소개 &#127939;'), '대회명\n소개 🏃')
        self.assertEqual(public_description('제목 /* 설정 */ body { font-family: a; } 안내'), '제목\n안내')
        self.assertEqual(public_description('<style>body {}</style><p>모집<br>안내</p><script>hidden()</script>'),
                         '모집\n안내')
        self.assertEqual(public_description('10km < 20km &amp; {단체 접수}'), '10km < 20km & {단체 접수}')

    def test_only_the_misattributed_summary_is_suppressed_and_admin_keeps_original(self) -> None:
        text = '봄철 산불 예방 캠페인을 겸해 서울 도심(5km~풀코스)에서 열리는 대회'
        race = Race.objects.create(slug='2026-평창-대관령-알몸-마라톤', race_date=date(2026, 2, 14),
                                   title='평창 대관령 알몸 마라톤', ai_summary=text, sport='running')
        self.assertIsNone(RaceSerializer(race).data['ai_summary'])
        self.assertEqual(RaceSerializer(race, context={'admin': True}).data['ai_summary'], text)
        race.slug = '제9회-산불조심-한국서울마라톤'
        self.assertEqual(RaceSerializer(race).data['ai_summary'], text)
        race.slug, race.ai_summary = '2026-평창-대관령-알몸-마라톤', '평창에서 달립니다.'
        self.assertEqual(RaceSerializer(race).data['ai_summary'], race.ai_summary)

    def test_known_wrong_5k_price_is_corrected_without_changing_original_courses(self) -> None:
        race = Race.objects.create(slug=WINTER.preferred, title='하늘목장', race_date=WINTER.day, sport=WINTER.sport,
                                   distances=[{'name': '스노우트레일런 11K', 'fee': 80000},
                                              {'name': '스노우트레일런 5K', 'fee': 80000}])
        row = RaceSerializer(race).data
        self.assertEqual([d['fee'] for d in row['distances']], [80000, 50000])
        self.assertEqual([d['fee'] for d in row['entry_fee']], ['80000', '50000', '30000', '30000', '30000'])
        self.assertEqual(RaceSerializer(race, context={'admin': True}).data['distances'][1]['fee'], 80000)
        old = Race.objects.create(slug=WINTER.secondary, title='이전 대회명', race_date=WINTER.day,
                                  sport=WINTER.sport, start_time=time(9, 30), distances=[
                                      {'name': '10km'}, {'name': '5km', 'fee': 80000},
                                      {'name': '600m'}, {'name': '1.2km'},
                                  ])
        secondary = RaceSerializer(old).data
        self.assertEqual(secondary['published_courses'], row['published_courses'])
        self.assertEqual([d['start_time'] for d in secondary['published_courses']],
                         ['11:00', '11:00', '11:15', '09:30', '09:30'])
        self.assertIsNone(secondary['start_time'])
        self.assertEqual(secondary['distances'][0]['name'], '10km')
        self.assertNotIn('published_courses', RaceSerializer(old, context={'admin': True}).data)
        race.distances = [{'name': '스노우트레일런 5K', 'fee': 55000}]
        self.assertEqual(RaceSerializer(race).data['distances'][0]['fee'], 55000)
        self.assertNotIn('published_courses', RaceSerializer(race).data)

    def test_bad_signup_window_is_not_advertised_even_for_an_explicit_open_status(self) -> None:
        race = Race.objects.create(slug='legacy', title='과거 수집', race_date=date(2031, 2, 10),
                                   registration_start=date(2031, 2, 4), registration_end=date(2031, 2, 1),
                                   status='registration_open')
        data = RaceSerializer(race).data
        self.assertTrue(data['schedule_under_review'])
        self.assertNotEqual(data['status'], 'registration_open')
        self.assertFalse(data['is_registration_open'])
        self.assertIsNone(data['registration_start'])
        self.assertIsNone(data['registration_end'])
        self.assertEqual(RaceSerializer(race, context={'admin': True}).data['registration_start'], '2031-02-04')
