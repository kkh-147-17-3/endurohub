from datetime import datetime, timedelta, timezone as dt_timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from django.contrib.auth.models import User
from django.core.cache import cache
from django.test import SimpleTestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from accounts.models import UserProfile
from races.models import Race

from .models import Post, PostComment
from .serializers import PostCommentSerializer, PostListSerializer, PostSerializer


class PostTimestampTests(SimpleTestCase):
    @timezone.override('Asia/Singapore')
    def test_created_at_preserves_legacy_times_and_localizes_aware_values(self) -> None:
        stamp = datetime(2026, 12, 11, 16, 15)
        for value, expected in (
            (stamp, '2026.12.11 16:15'),
            (stamp.replace(tzinfo=dt_timezone.utc), '2026.12.12 00:15'),
            (None, ''),
        ):
            with self.subTest(created_at=value):
                post = Post(created_at=value) if value is not None else Post()
                comment = PostComment(created_at=value) if value is not None else PostComment()
                self.assertEqual(PostListSerializer().get_created_at_formatted(post), expected)
                self.assertEqual(PostSerializer().get_created_at_formatted(post), expected)
                self.assertEqual(PostCommentSerializer().get_created_at_formatted(comment), expected)


class CommunityTests(APITestCase):
    def setUp(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(username='author')
        UserProfile.objects.create(user=self.user, nickname='동호회장')
        self.client.force_authenticate(user=self.user)
        self.post = Post.objects.create(user=self.user, nickname='예전 이름', title='제목', content='본문')
        self.url = f'/api/v1/posts/{self.post.pk}/'

    def test_edit_retains_omitted_attachments_and_only_explicitly_removes_after_commit(self) -> None:
        relative = f'posts/{self.post.pk}/old.png'
        self.post.images = [relative]
        self.post.save()
        stamp = self.post.updated_at
        body = {'title': '수정한 제목', 'content': '본문'}
        with TemporaryDirectory() as root, self.settings(MEDIA_ROOT=root):
            file = Path(root) / relative
            file.parent.mkdir(parents=True)
            file.write_bytes(b'original')
            with self.captureOnCommitCallbacks(execute=True):
                self.assertEqual(self.client.put(self.url, body, format='multipart').status_code, 200)
            self.post.refresh_from_db()
            self.assertEqual(self.post.images, [relative])
            self.assertGreater(self.post.updated_at, stamp)
            self.assertEqual(file.read_bytes(), b'original')
            for extra in ({'existing_images': ['unrelated.jpg']}, {'remove_images': ['missing.png']},
                          {'remove_images': [relative], 'content': '<p></p>'}):
                with self.captureOnCommitCallbacks(execute=True):
                    response = self.client.put(self.url, {**body, **extra}, format='json')
                self.assertEqual(response.status_code, 422)
                self.assertTrue(file.exists())
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.put(self.url, {**body, 'remove_images': [relative]}, format='multipart')
                self.assertEqual(response.status_code, 200)
                self.assertTrue(file.exists())
            self.assertFalse(file.exists())
            self.post.refresh_from_db()
            self.assertIsNone(self.post.images)

    def test_search_follows_displayed_author_and_not_outdated_nickname(self) -> None:
        Post.objects.create(nickname='비회원', title='다른 글', content='글 내용')
        for query, expected in [('동호회장', 1), ('비회원', 1), ('예전 이름', 0)]:
            response = self.client.get('/api/v1/posts/', {'search': query})
            self.assertEqual(response.data['count'], expected)
            if expected:
                self.assertEqual(response.data['results'][0]['nickname'], query)

    def test_tag_search_can_find_past_races_beyond_initial_suggestions(self) -> None:
        today = timezone.localdate()
        for days in range(-60, 2):
            Race.objects.create(
                title=f'대회 {days}일', slug=f'tag-{days}', sport='running',
                location='광장', region='서울', race_date=today + timedelta(days=days),
            )
        response = self.client.get('/api/v1/posts/races/')
        titles = [race['title'] for race in response.data['races']]
        self.assertIn('대회 -1일', titles)
        self.assertIn('대회 1일', titles)
        response = self.client.get('/api/v1/posts/races/', {'search': '대회 -60일'})
        self.assertEqual([race['title'] for race in response.data['races']], ['대회 -60일'])

    def test_dates_round_trip_in_korea(self) -> None:
        stamp = datetime(2026, 12, 11, 16, 15, tzinfo=dt_timezone.utc)
        Post.objects.filter(pk=self.post.pk).update(created_at=stamp)
        comment = PostComment.objects.create(post=self.post, content='댓글')
        PostComment.objects.filter(pk=comment.pk).update(created_at=stamp)
        post = self.client.get(self.url).json()['post']
        summary = self.client.get('/api/v1/posts/').json()['results'][0]
        for item in (post, post['comments'][0], summary):
            self.assertEqual(item['createdAtFormatted'], '2026.12.12 01:15')

    def test_empty_rich_text_is_rejected_on_create_and_update(self) -> None:
        for content in (
            '<p></p>', '<p>&nbsp;<br>\u200b</p>', '<img src="https://example.org/bad.jpg">',
            '<p>\u2060</p>', '<p>\u00ad</p>', '<p>\u3164</p>',
            '<p><strong>&#x3164;&shy;</strong>\u115f\u1160\uffa0\u2800\ufe0f</p>',
        ):
            body = {'title': '빈 글', 'content': content}
            for response in (self.client.post('/api/v1/posts/', body, format='json'),
                             self.client.put(self.url, body, format='json')):
                self.assertEqual(response.status_code, 422)
                self.assertIn('content', response.data['errors'])
        self.post.refresh_from_db()
        self.assertEqual(self.post.content, '본문')
        self.assertEqual(Post.objects.count(), 1)
        body = {'title': '사진', 'content': '<img src="/storage/posts/inline/2026-12/ab12.jpg">'}
        self.assertEqual(self.client.post('/api/v1/posts/', body, format='json').status_code, 201)

    def test_visible_content_preserves_joiners_emoji_and_combining_marks(self) -> None:
        content = '<p>완주 👩\u200d🦽 e\u0301</p>'
        body = {'title': '기록', 'content': content}
        self.assertEqual(self.client.put(self.url, body, format='json').status_code, 200)
        self.post.refresh_from_db()
        self.assertEqual(self.post.content, content)

    def test_invisible_titles_and_comments_are_rejected(self) -> None:
        blank = '\u2060\u3164'
        body = {'title': blank, 'content': '본문'}
        self.assertEqual(self.client.post('/api/v1/posts/', body, format='json').status_code, 422)
        comments = self.url + 'comments/'
        self.assertEqual(self.client.post(comments, {'content': blank}, format='json').status_code, 422)
        comment = PostComment.objects.create(post=self.post, user=self.user, content='원문')
        edited = self.client.put(f'{comments}{comment.pk}/', {'content': blank}, format='json')
        self.assertEqual(edited.status_code, 422)
        comment.refresh_from_db()
        self.assertEqual(comment.content, '원문')

class CommunitySidebarTests(APITestCase):
    def test_sidebar_returns_only_open_upcoming_races_with_slugs(self) -> None:
        today = timezone.localdate()
        for slug, status in [('open-race', 'registration_open'), ('closed-race', 'registration_closed')]:
            Race.objects.create(title=slug, slug=slug, sport='running', location='광장', region='서울',
                                race_date=today + timedelta(days=20), status=status)
        post = Post.objects.create(nickname='러너', title='글', content='본문')
        for url in ('/api/v1/posts/', f'/api/v1/posts/{post.pk}/'):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            races = response.data['sidebar']['upcomingRaces']
            self.assertEqual([race['slug'] for race in races], ['open-race'])

    def test_detail_sidebar_returns_other_recent_posts(self) -> None:
        older = Post.objects.create(nickname='A', title='이전 글', content='본문')
        current = Post.objects.create(nickname='B', title='현재 글', content='본문')
        newer = Post.objects.create(nickname='C', title='새 글', content='본문')
        response = self.client.get(f'/api/v1/posts/{current.pk}/')
        self.assertEqual([p['id'] for p in response.data['sidebar']['recentPosts']], [newer.pk, older.pk])
