from datetime import date
from unittest.mock import patch
from urllib.parse import quote

import httpx
from django.test import TestCase, override_settings

from races import tasks
from races.models import Race
from races.services.indexnow import BLOG_KEY, KEY


@override_settings(INDEXNOW_ENABLED=True)
class IndexNowTests(TestCase):
    def test_wrong_public_key_blocks_submission_until_fixed(self) -> None:
        self.key_get.return_value = httpx.Response(200, text='wrong')
        with self.assertRaises(ValueError):
            tasks.sync_indexnow()
        self.post.assert_not_called()
        self.key_get.return_value = httpx.Response(200, text=KEY)
        tasks.sync_indexnow()
        self.assertEqual(self.key_get.call_args.args[0], f'https://www.endurohub.kr/{KEY}.txt')
        self.post.assert_called_once()

    @override_settings(INDEXNOW_ENABLED=False, INDEXNOW_BLOG_ENABLED=False)
    def test_periodic_tasks_skip_disabled_hosts(self) -> None:
        from django.conf import settings
        get = self.enterContext(patch('httpx.get'))
        for task in (tasks.sync_indexnow, tasks.sync_blog_indexnow):
            self.assertIn(task.name, [entry['task'] for entry in settings.CELERY_BEAT_SCHEDULE.values()])
            task()
        self.post.assert_not_called()
        get.assert_not_called()

    @override_settings(INDEXNOW_BLOG_ENABLED=True)
    def test_blog_uses_separate_host_and_post_lastmod(self) -> None:
        root = 'https://blog.endurohub.kr/'
        index = '<sitemapindex><sitemap><loc>' + root + 'post-sitemap.xml</loc></sitemap></sitemapindex>'
        posts = '<urlset><url><loc>' + root + 'run/</loc><lastmod>2026-12-01</lastmod></url></urlset>'
        get = self.enterContext(patch('httpx.get'))
        get.side_effect = [httpx.Response(200, text=x) for x in (
            index, posts, BLOG_KEY, index, posts,
            index, posts.replace('12-01', '12-02'), BLOG_KEY, index, '<html/>',
        )]
        tasks.sync_blog_indexnow()
        tasks.sync_blog_indexnow()
        tasks.sync_blog_indexnow()
        with self.assertRaises(ValueError):
            tasks.sync_blog_indexnow()
        self.assertEqual(self.post.call_count, 2)
        body = self.post.call_args.kwargs['json']
        self.assertEqual(body['host'], 'blog.endurohub.kr')
        self.assertEqual(body['urlList'], [root + 'run/'])

    def test_failed_batch_is_retried_without_resending_accepted_batch(self) -> None:
        pages = {f'https://www.endurohub.kr/races/r{i}': 'v1' for i in range(10001)}
        self.enterContext(patch('races.services.indexnow.race_pages', return_value=pages))
        self.post.side_effect = [httpx.Response(202), httpx.Response(429), httpx.Response(200)]
        tasks.sync_indexnow()
        self.assertEqual(len(self.post.call_args.kwargs['json']['urlList']), 10000)
        with self.assertRaises(RuntimeError):
            tasks.sync_indexnow()
        tasks.sync_indexnow()
        tasks.sync_indexnow()
        batches = [c.kwargs['json']['urlList'] for c in self.post.call_args_list]
        self.assertEqual(len(batches), 3)
        self.assertEqual(batches[1], batches[2])
        self.assertCountEqual(batches[0] + batches[2], pages.keys())

    def test_sync_tracks_only_changes_to_public_pages(self) -> None:
        tasks.sync_indexnow()
        Race.objects.update(view_count=3)
        self.race.refresh_from_db()
        self.race.save()
        tasks.sync_indexnow()
        self.assertEqual(self.post.call_count, 1)
        Race.objects.update(status='cancelled')
        tasks.sync_indexnow()
        self.assertEqual(self.post.call_count, 2)
        Race.objects.update(slug='new')
        tasks.sync_indexnow()
        new = 'https://www.endurohub.kr/races/new'
        self.assertCountEqual(self.post.call_args.kwargs['json']['urlList'], [self.url, new])
        Race.objects.update(schedule_under_review=True)
        tasks.sync_indexnow()
        self.assertEqual(self.post.call_args.kwargs['json']['urlList'], [new])
        Race.objects.update(schedule_under_review=False)
        tasks.sync_indexnow()
        Race.objects.all().delete()
        tasks.sync_indexnow()
        tasks.sync_indexnow()
        self.assertEqual(self.post.call_count, 6)

    def setUp(self) -> None:
        self.key_get = self.enterContext(patch('httpx.get', return_value=httpx.Response(200, text=KEY)))
        self.post = self.enterContext(patch('httpx.post', return_value=httpx.Response(200)))
        self.race = Race.objects.create(title='서울 마라톤', slug='서울-마라톤', sport='running',
                                        race_date=date(2027, 5, 2), region='서울', location='서울')
        self.url = 'https://www.endurohub.kr/races/' + quote(self.race.slug)

    def test_initial_public_only(self) -> None:
        Race.objects.create(title='보류', slug='hidden', schedule_under_review=True,
                            race_date=date(2027, 5, 2), sport='running', region='서울', location='서울')
        tasks.sync_indexnow()
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs['json']
        self.assertEqual(payload['host'], 'www.endurohub.kr')
        self.assertEqual(payload['urlList'], [self.url])
