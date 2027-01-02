from datetime import date
from typing import Any
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from races.models import Race


class IntroductionTests(APITestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            pk=8, slug='제18회-의림지삼한초록길알몸마라톤', title='제18회 의림지삼한초록길알몸마라톤',
            sport='running', region='충북', location='제천', race_date=date(2026, 1, 11),
        )

    def detail(self, **changes: Any) -> dict[str, Any]:
        Race.objects.filter(pk=self.race.pk).update(**changes)
        with patch('races.views.track'):
            response = self.client.get(reverse('race-detail', kwargs={'slug': self.race.slug}))
        self.assertEqual(response.status_code, 200)
        data: dict[str, Any] = response.json()
        return data

    def test_the_reviewed_edition_shows_its_text_and_sources(self) -> None:
        intro = self.detail()['intro']
        self.assertTrue(intro['text'].startswith('제천시육상연맹이 새해 첫 달에 마련한'))
        self.assertEqual(intro['sources'], ['http://jcaaf.com/bbs/board.php?bo_table=notice&wr_id=109'])
        self.assertEqual(set(intro), {'text', 'sources'})

    def test_a_corrected_or_repurposed_listing_needs_another_review(self) -> None:
        for change in (
            {'title': '제19회 의림지삼한초록길알몸마라톤'}, {'race_date': date(2027, 1, 10)}, {'sport': 'trail_running'},
            {'schedule_under_review': True}, {'status': 'cancelled'},
        ):
            with self.subTest(change=change):
                before = Race.objects.filter(pk=self.race.pk).values(*change).get()
                self.assertNotIn('intro', self.detail(**change))
                self.assertIn('intro', self.detail(**before))

    def test_other_races_have_no_introduction(self) -> None:
        other = Race.objects.create(slug='other', title=self.race.title, sport='running', region='충북',
                                    location='제천', race_date=self.race.race_date)
        with patch('races.views.track'):
            data = self.client.get(reverse('race-detail', kwargs={'slug': other.slug})).json()
        self.assertNotIn('intro', data)
