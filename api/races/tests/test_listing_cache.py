from datetime import timedelta
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITransactionTestCase

from races.listing_cache import batch_listing_changes, invalidate_listings, listing_key
from races.models import Race
from races.services.marathon_crawler import MarathonCrawlerService


@override_settings(ADMIN_SECRET='listing-test', CACHES={
    'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'listing-tests'},
})
class ListingInvalidationTests(APITransactionTestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.day = timezone.localdate() + timedelta(days=10)
        self.race = self.make_race('original')
        self.race.save()
        self.url = reverse('admin-race-detail', args=[self.race.slug])
        self.client.credentials(HTTP_AUTHORIZATION='Bearer listing-test')

    def make_race(self, slug: str) -> Race:
        return Race(title=slug, slug=slug, race_date=self.day, sport='running', region='서울', location='서울')

    def assert_listings(self, title: str, region: str) -> None:
        home = self.client.get(reverse('home')).json()
        self.assertEqual(home['recentlyAdded'][0]['title'], title)
        year = self.client.get(reverse('race-yearly', args=[self.day.year])).json()
        self.assertEqual(year['races'][str(self.day.month)][0]['title'], title)
        for sport in (None, 'running'):
            filters = {'sport': sport} if sport else {}
            month = self.client.get(reverse('race-calendar'), {
                'year': str(self.day.year), 'month': str(self.day.month), **filters,
            }).json()
            self.assertEqual(month['racesGrouped'][self.day.isoformat()][0]['title'], title)
            self.assertEqual(month['regions'], [region])

    def test_rollout_does_not_serve_pre_fix_fee_lists_from_the_previous_worker(self) -> None:
        # Two API versions can temporarily share Redis during a blue/green switch.
        url = reverse('race-yearly', args=[self.day.year])
        legacy = self.client.get(url).json()
        legacy['races'][str(self.day.month)][0]['entryFee'] = [{'distance': '5km', 'fee': '65000'}]
        generation = cache.get('public-race-list-version')
        key = f'published-v3:{generation}:races_yearly_status_v6_{self.day.year}'
        cache.set(key, legacy, timeout=300)
        active = self.client.get(url).json()['races'][str(self.day.month)][0]
        self.assertFalse(active.get('entryFee'))
        self.assertIsNotNone(cache.get(key))

    def test_editor_and_enrichment_refresh_all_variants_without_flushing_other_keys(self) -> None:
        self.assert_listings('original', '서울')
        cache.set('unrelated', 'keep')
        response = self.client.patch(self.url, {'region': '부산'}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assert_listings('original', '부산')
        response = self.client.patch(self.url, {'title': '수정한 대회'}, format='json',
                                     HTTP_X_ENDUROHUB_EDITOR='admin')
        self.assertEqual(response.status_code, 200)
        self.assert_listings('수정한 대회', '부산')
        version = listing_key('test')
        self.assertEqual(self.client.patch(self.url, {'title': '덮어쓰기'}, format='json').status_code, 409)
        self.assertEqual(listing_key('test'), version)
        self.assertEqual(cache.get('unrelated'), 'keep')

    def test_rollback_discards_hook_and_later_commit_invalidates_once(self) -> None:
        original = listing_key('test')
        with transaction.atomic():
            self.race.delete()
            transaction.set_rollback(True)
        self.assertEqual(listing_key('test'), original)
        with patch('races.listing_cache.invalidate_listings', wraps=invalidate_listings) as invalidate:
            with transaction.atomic():
                with transaction.atomic():
                    Race.objects.update(region='전북')
                    transaction.set_rollback(True)
                Race.objects.update(region='경기')
                self.make_race('second').save()
                Race.objects.filter(slug='second').delete()
                self.assertEqual(listing_key('test'), original)
            invalidate.assert_called_once_with()
        self.assertNotEqual(listing_key('test'), original)

    def test_bulk_create_update_and_delete_refresh_but_analytics_do_not(self) -> None:
        version = listing_key('test')
        Race.objects.update(view_count=F('view_count') + 1)
        Race.objects.filter(pk=-1).update(title='missing')
        self.race.save(update_fields=['locked_fields', 'updated_at'])
        self.assertEqual(listing_key('test'), version)
        rows = Race.objects.bulk_create([self.make_race('second'), self.make_race('third')])
        self.assertNotEqual(listing_key('test'), version)
        version = listing_key('test')
        for race in rows:
            race.region = '제주'
        Race.objects.bulk_update(rows, ['region'], batch_size=1)
        self.assertNotEqual(listing_key('test'), version)
        version = listing_key('test')
        Race.objects.all().delete()
        self.assertNotEqual(listing_key('test'), version)

    def test_roadrun_confirmation_does_not_invalidate_public_race_list(self) -> None:
        service = MarathonCrawlerService()
        row = dict(title='확인 대회', location='서울', region='서울', race_date=self.day, external_id='608')
        race = service.save_detailed_race(row)['race']
        previous = race.updated_at
        key = listing_key('year')
        service.save_detailed_race(row)
        race.refresh_from_db()
        self.assertEqual(race.updated_at, previous)
        self.assertEqual(listing_key('year'), key)

    def test_crawl_coalesces_commits_and_flushes_even_on_partial_failure(self) -> None:
        crawler = MarathonCrawlerService()
        with patch('races.listing_cache.invalidate_listings') as invalidate:
            with batch_listing_changes():
                with transaction.atomic():
                    Race.objects.update(region='경기')
                    transaction.set_rollback(True)
            invalidate.assert_not_called()
            entries: list[dict[str, Any]] = [
                {'title': title, 'race_date': self.day, 'location': '서울', 'region': '서울',
                 'distances': [], 'official_url': '', 'source_url': f'https://example.org/{title}'}
                for title in ('second', 'third')
            ]
            with self.assertRaisesRegex(KeyError, 'source_url'):
                crawler._persist_races([*entries, {}], crawler.save_race, 'test import')
            self.assertEqual(Race.objects.count(), 3)
            invalidate.assert_called_once_with()
