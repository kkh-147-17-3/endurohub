from datetime import date

from django.contrib.auth.models import User
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from accounts.tokens import create_access_token
from races.models import Race, RaceAlias, RaceFavorite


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


@override_settings(SECRET_KEY='browser-favorites-local-test-key-only')
class BrowserFavoriteTests(APITestCase):
    def setUp(self) -> None:
        self.user = User.objects.create_user(username='runner')
        self.other = User.objects.create_user(username='other')
        self.finished = Race.objects.create(
            title='한강 10K', slug='hangang', sport='running', race_date=date(2000, 1, 1),
        )
        self.cancelled = Race.objects.create(
            title='한강 수영', slug='swim', sport='swimming', status='cancelled',
            race_date=date(2000, 2, 1),
        )
        self.old_id = self.cancelled.pk + 100
        self.missing = self.old_id + 1
        RaceAlias.objects.create(
            alias=str(self.old_id), race=self.cancelled,
            source_race_id=self.old_id, source_slug='old-swim',
        )
        self.preview = reverse('race-favorite-preview')
        self.import_url = reverse('race-favorite-import')

    def test_guest_preview_resolves_merged_ids_and_does_not_count_views(self) -> None:
        RaceFavorite.objects.create(user=self.other, race=self.finished)
        ids = [self.old_id, self.finished.pk, self.cancelled.pk, self.old_id, self.missing]
        with self.assertNumQueries(2):
            response = self.client.post(self.preview, {'ids': ids}, format='json')
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['missing'], [self.missing])
        self.assertEqual(data['aliases'], {str(self.old_id): self.cancelled.pk})
        self.assertEqual([row['id'] for row in data['results']], [self.cancelled.pk, self.finished.pk])
        self.assertEqual([row['status'] for row in data['results']], ['cancelled', 'finished'])
        self.assertFalse(any(row['isFavorited'] for row in data['results']))
        self.assertFalse(Race.objects.exclude(view_count=0).exists())
        self.assertEqual(RaceFavorite.objects.count(), 1)

    def test_guest_preview_preserves_cancellation_and_flags_unverified_schedules(self) -> None:
        Race.objects.filter(pk=self.cancelled.pk).update(title='대회취소', organizer_contact='02-0000-0000')
        held = Race.objects.create(
            title='일정 검토 대회', slug='review', sport='running', race_date=date(2099, 1, 1),
            status='registration_open', schedule_under_review=True,
        )
        with self.assertNumQueries(2):
            response = self.client.post(self.preview, {'ids': [self.old_id, held.pk]}, format='json')
        cancelled, unverified = response.json()['results']
        self.assertEqual(cancelled['status'], 'cancelled')
        self.assertEqual(cancelled['title'], 'swim')
        self.assertTrue(cancelled['titleFromSlug'])
        self.assertIsNone(cancelled['organizerContact'])
        self.assertTrue(unverified['scheduleUnderReview'])
        self.assertFalse(unverified['isRegistrationOpen'])
        self.assertIsNone(unverified['daysUntilRegistrationEnd'])

    def test_import_preserves_existing_and_other_users_favorites_on_retry(self) -> None:
        original = RaceFavorite.objects.create(user=self.user, race=self.finished)
        other = RaceFavorite.objects.create(user=self.other, race=self.cancelled)
        self.client.cookies['auth_token'] = create_access_token(self.user.pk)
        ids = [self.old_id, self.cancelled.pk, self.missing, self.old_id]
        preview = self.client.post(self.preview, {'ids': ids}, format='json').json()
        self.assertFalse(preview['results'][0]['isFavorited'])
        for _ in range(2):
            response = self.client.post(self.import_url, {
                'ids': ids, 'account_id': self.user.pk,
            }, format='json')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {
                'saved': [self.old_id, self.cancelled.pk], 'missing': [self.missing],
            })
        self.assertEqual(RaceFavorite.objects.get(user=self.user, race=self.finished), original)
        self.assertEqual(RaceFavorite.objects.get(user=self.other), other)
        self.assertEqual(RaceFavorite.objects.count(), 3)
        preview = self.client.post(self.preview, {'ids': ids}, format='json').json()
        self.assertTrue(preview['results'][0]['isFavorited'])

    def test_import_requires_the_account_seen_at_confirmation(self) -> None:
        payload = {'ids': [self.finished.pk], 'account_id': self.user.pk}
        self.assertEqual(self.client.post(self.import_url, payload, format='json').status_code, 403)
        self.client.cookies['auth_token'] = create_access_token(self.other.pk)
        self.assertEqual(self.client.post(self.import_url, payload, format='json').status_code, 409)
        self.assertFalse(RaceFavorite.objects.exists())

    def test_invalid_ids_are_rejected_before_any_writes(self) -> None:
        self.client.force_authenticate(self.user)
        invalid_values: tuple[object, ...] = (
            None, [], 1, [self.finished.pk] * 51, [self.finished.pk, -1], [0],
            [True], [1.0], ['1'], [[1]], [{}], [2**63],
        )
        for url in (self.preview, self.import_url):
            for invalid in invalid_values:
                with self.subTest(url=url, ids=invalid):
                    response = self.client.post(url, {
                        'ids': invalid, 'account_id': self.user.pk,
                    }, format='json')
                    self.assertEqual(response.status_code, 400)
            self.assertEqual(self.client.post(url, {}, format='json').status_code, 400)
        missing_account = self.client.post(self.import_url, {'ids': [self.finished.pk]}, format='json')
        self.assertEqual(missing_account.status_code, 400)
        for account_id in (None, 0, -1, True, str(self.user.pk), 1.0):
            with self.subTest(account_id=account_id):
                response = self.client.post(self.import_url, {
                    'ids': [self.finished.pk], 'account_id': account_id,
                }, format='json')
                self.assertEqual(response.status_code, 400)
        self.assertFalse(RaceFavorite.objects.exists())

    def test_valid_batch_of_missing_ids_is_not_an_input_error(self) -> None:
        self.client.force_authenticate(self.user)
        ids = list(range(self.missing, self.missing + 50))
        preview = self.client.post(self.preview, {'ids': ids}, format='json')
        self.assertEqual(preview.json(), {'results': [], 'aliases': {}, 'missing': ids})
        imported = self.client.post(self.import_url, {
            'ids': ids, 'account_id': self.user.pk,
        }, format='json')
        self.assertEqual(imported.json(), {'saved': [], 'missing': ids})
        self.assertFalse(RaceFavorite.objects.exists())
