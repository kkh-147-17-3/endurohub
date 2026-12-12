from datetime import date

from django.contrib.auth.models import User
from django.urls import reverse
from rest_framework.test import APITestCase

from races.models import Race, RaceFavorite


class RaceFavoriteTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='runner')
        self.client.force_authenticate(self.user)
        self.race = Race.objects.create(
            title='서울 10K', slug='seoul-10k', sport='running', race_date=date(2027, 5, 10),
        )
        self.url = reverse('race-favorite-toggle', kwargs={'slug': self.race.slug})

    def test_repeated_put_preserves_the_original_favorite_across_aliases(self) -> None:
        response = self.client.put(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'success': True, 'favorited': True})
        original = RaceFavorite.objects.get(user=self.user, race=self.race)

        self.race.slug = 'seoul-run'
        self.race.save(update_fields=['slug', 'updated_at'])
        for slug in ('seoul-10k', self.race.slug, str(self.race.pk)):
            with self.subTest(slug=slug):
                response = self.client.put(reverse('race-favorite-toggle', kwargs={'slug': slug}))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {'success': True, 'favorited': True})
                self.assertEqual(RaceFavorite.objects.get(user=self.user, race=self.race), original)

    def test_post_still_toggles_only_the_current_users_favorite(self) -> None:
        other = User.objects.create_user(username='other-runner')
        RaceFavorite.objects.create(user=other, race=self.race)
        for expected in (True, False):
            response = self.client.post(self.url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {'success': True, 'favorited': expected})
            self.assertEqual(RaceFavorite.objects.filter(user=self.user, race=self.race).exists(), expected)
            self.assertTrue(RaceFavorite.objects.filter(user=other, race=self.race).exists())

    def test_unknown_race_and_anonymous_requests_do_not_create_favorites(self) -> None:
        missing = reverse('race-favorite-toggle', kwargs={'slug': 'missing-race'})
        for method in (self.client.put, self.client.post):
            self.assertEqual(method(missing).status_code, 404)
        self.client.force_authenticate(user=None)
        for method in (self.client.put, self.client.post):
            self.assertEqual(method(self.url).status_code, 403)
        self.assertFalse(RaceFavorite.objects.exists())
