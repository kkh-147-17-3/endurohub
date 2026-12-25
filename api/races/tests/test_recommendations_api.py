from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import UserProfile
from core.models import AnalyticsEvent
from races.models import Race, RaceFavorite, RaceParticipation, RacePendingChange


class RecommendationAPITests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.today = timezone.localdate()
        self.tomorrow = self.today + timedelta(days=1)
        self.yesterday = self.today - timedelta(days=1)

    def race(self, slug: str, **overrides: Any) -> Race:
        fields = {
            'title': slug, 'slug': slug, 'sport': 'running', 'region': '서울',
            'location': '테스트 장소', 'race_date': self.today + timedelta(days=30),
            'registration_start': self.yesterday, 'registration_end': self.tomorrow,
        }
        fields.update(overrides)
        return Race.objects.create(**fields)

    def recommendations(self, sid: str = '') -> dict[str, Any]:
        response = self.client.get(reverse('race-recommendations'), HTTP_X_SESSION_ID=sid)
        self.assertEqual(response.status_code, 200)
        data: dict[str, Any] = response.json()
        return data

    def test_cold_start_promotes_open_registration_over_lifetime_views(self) -> None:
        unknown = self.race('unknown', registration_start=None, registration_end=None, view_count=99999)
        open_race = self.race('open', registration_end=self.today)

        data = self.recommendations()
        self.assertEqual(data['type'], 'popular')
        self.assertIsNone(data['reason'])
        self.assertEqual([r['id'] for r in data['races']], [open_race.id, unknown.id])

    def test_ineligible_races_are_never_used_to_fill_empty_slots(self) -> None:
        self.race('ended', race_date=self.yesterday, registration_end=self.yesterday)
        self.race('cancelled', description='대회가 취소되었습니다.')
        self.race('under-review', schedule_under_review=True)
        self.race('manual-close', status='registration_closed')
        self.race('closed', registration_end=self.yesterday)
        self.race('reversed', registration_start=self.tomorrow, registration_end=self.today)
        self.race('late', race_date=self.today, registration_end=self.tomorrow)
        RacePendingChange.objects.create(race=self.race('pending'), field_name='registration_start')
        self.assertEqual(self.recommendations()['races'], [])

    def test_profile_prioritizes_both_preferences_and_caps_results_at_six(self) -> None:
        user = User.objects.create_user(username='swimmer')
        UserProfile.objects.create(user=user, preferred_sports=['swimming'], preferred_regions=['부산'])
        self.client.force_authenticate(user)
        for i in range(7):
            self.race(f'partial-{i}', sport='swimming', view_count=500)
        match = self.race('match', sport='swimming', region='부산')
        data = self.recommendations()
        self.assertEqual(data['type'], 'personalized')
        self.assertEqual(data['reason']['topSports'], ['swimming'])
        self.assertEqual(data['reason']['topRegions'], ['부산'])
        ids = [r['id'] for r in data['races']]
        self.assertEqual(ids[0], match.id)
        self.assertEqual(len(ids), 6)
        self.assertEqual(len(set(ids)), 6)

    def test_each_kind_of_saved_race_personalizes_and_is_excluded_immediately(self) -> None:
        saved = self.race('saved', sport='cycling')
        similar = self.race('similar', sport='cycling')
        self.race('other', view_count=1000)
        for kind in ('favorite', 'participation'):
            with self.subTest(kind=kind):
                user = User.objects.create_user(username=kind)
                self.client.force_authenticate(user)
                self.assertEqual(self.recommendations()['type'], 'popular')
                if kind == 'favorite':
                    RaceFavorite.objects.create(user=user, race=saved)
                else:
                    RaceParticipation.objects.create(user=user, race=saved, status=RaceParticipation.STATUS_GOING)
                data = self.recommendations()
                self.assertEqual(data['type'], 'personalized')
                self.assertEqual(data['races'][0]['id'], similar.id)
                self.assertNotIn(saved.id, [r['id'] for r in data['races']])

    def test_crawls_and_head_checks_do_not_inflate_race_popularity(self) -> None:
        race = self.race('public-detail', view_count=7)
        path = reverse('race-detail', kwargs={'slug': race.slug})
        with patch('races.views.track') as track:
            self.assertEqual(self.client.head(path, HTTP_USER_AGENT='Mozilla/5.0').status_code, 200)
            for headers in (
                {'HTTP_USER_AGENT': 'Mozilla/5.0 (compatible; Googlebot/2.1)'},
                {'HTTP_USER_AGENT': 'GoogleOther-Image/1.0'},
                {'HTTP_USER_AGENT': 'node', 'HTTP_X_FORWARDED_USER_AGENT': 'Google-InspectionTool/1.0'},
                {'HTTP_USER_AGENT': 'node', 'HTTP_X_FORWARDED_USER_AGENT': 'GoogleOther'},
                {'HTTP_USER_AGENT': 'node', 'HTTP_X_FORWARDED_USER_AGENT': 'Googlebot/2.1'},
                {'HTTP_USER_AGENT': 'node', 'HTTP_X_FORWARDED_METHOD': 'HEAD'},
            ):
                with self.subTest(headers=headers):
                    response = self.client.get(path, data=None, follow=False, **headers)
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json()['race']['id'], race.pk)
                    track.assert_not_called()
                    race.refresh_from_db()
                    self.assertEqual(race.view_count, 7)

    def test_browser_detail_views_still_count_once_per_get(self) -> None:
        race = self.race('browser-detail', view_count=7)
        path = reverse('race-detail', kwargs={'slug': race.slug})
        with patch('races.views.track') as track:
            for headers in (
                {'HTTP_USER_AGENT': 'Mozilla/5.0'},
                {'HTTP_USER_AGENT': 'node', 'HTTP_X_FORWARDED_USER_AGENT': 'Mozilla/5.0'},
            ):
                with self.subTest(headers=headers):
                    response = self.client.get(path, data=None, follow=False, **headers)
                    self.assertEqual(response.status_code, 200)
                    track.assert_called_once()
                    self.assertEqual(track.call_args.args[0], 'race_view')
                    self.assertEqual(track.call_args.kwargs['item_id'], str(race.pk))
                    track.reset_mock()
        race.refresh_from_db()
        self.assertEqual(race.view_count, 9)

    def test_first_view_is_scoped_to_the_account_or_anonymous_browser(self) -> None:
        user = User.objects.create_user(username='runner')
        for owner, sport in ((user, 'running'), (None, 'cycling')):
            viewed = self.race(f'viewed-{sport}', sport=sport)
            self.race(f'next-{sport}', sport=sport)
            AnalyticsEvent.objects.create(
                event_type='race_view', item_type='race', item_id=str(viewed.id),
                user=owner, session_id='shared', properties={'sport': sport, 'region': viewed.region},
            )

        self.assertEqual(self.recommendations()['type'], 'popular')
        self.assertEqual(self.recommendations('other')['type'], 'popular')
        for owner, sport in ((user, 'running'), (None, 'cycling')):
            self.client.force_authenticate(user=owner)
            data = self.recommendations('shared')
            self.assertEqual(data['type'], 'personalized')
            self.assertEqual(data['reason']['topSports'], [sport])
            self.assertEqual(data['races'][0]['slug'], f'next-{sport}')
            self.assertNotIn(f'viewed-{sport}', [r['slug'] for r in data['races']])

    def test_first_filtered_search_refreshes_the_same_session(self) -> None:
        self.race('popular', view_count=1000)
        match = self.race('match', sport='triathlon', region='제주')
        self.assertEqual(self.recommendations('guest')['type'], 'popular')
        AnalyticsEvent.objects.create(
            event_type='race_search', session_id='guest',
            properties={'sport': ['triathlon'], 'region': ['제주']},
        )
        data = self.recommendations('guest')
        self.assertEqual(data['type'], 'personalized')
        self.assertEqual(data['races'][0]['id'], match.id)

    def test_archive_detail_only_links_to_eligible_races_and_prefers_same_sport(self) -> None:
        old = self.race('archive', race_date=self.today - timedelta(days=45),
                        registration_start=None, registration_end=None)
        self.race('past', race_date=self.yesterday, registration_end=self.yesterday)
        self.race('cancelled', status='cancelled')
        self.race('closed', registration_end=self.yesterday)
        other = self.race('other', sport='cycling', view_count=1000)
        match = self.race('match', region='강원')
        with patch('races.views.track'):
            response = self.client.get(reverse('race-detail', kwargs={'slug': old.slug}))
        self.assertEqual(response.status_code, 200)
        ids = [r['id'] for slot in response.json()['relatedRaces'] for r in slot['races']]
        self.assertEqual(ids[0], match.id)
        self.assertLessEqual(set(ids), {match.id, other.id})
        self.assertEqual(len(ids), len(set(ids)))

    def test_home_preview_omits_contacts_and_unneeded_detail(self) -> None:
        self.race('public', organizer_email='private@example.org', description='long text',
                  distances=[{'name': '10km'}, {'name': '하프', 'distance_meter': 21098}])
        response = self.client.get(reverse('race-recommendations'), {'compact': 1})
        self.assertIn('no-store', response['Cache-Control'])
        row = response.json()['races'][0]
        self.assertEqual(row['sportLabel'], '마라톤')
        self.assertCountEqual(row['distanceCategoryValues'], ['short', 'half'])
        self.assertTrue({'description', 'organizerEmail', 'verifiedBy', 'weatherForecast'}.isdisjoint(row))

    def test_detail_keeps_open_races_visible_when_local_dates_are_unknown(self) -> None:
        viewed = self.race('viewed')
        for i in range(8):
            self.race(f'local-{i}', registration_start=None, registration_end=None)
        active = self.race('active', region='전북')
        with patch('races.views.track'):
            response = self.client.get(reverse('race-detail', kwargs={'slug': viewed.slug}))
        slots = response.json()['relatedRaces']
        self.assertEqual(slots[0]['races'][0]['id'], active.id)
        self.assertEqual(sum(len(slot['races']) for slot in slots), 6)
