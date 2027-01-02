from typing import Any
from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.cache import cache
from django.db import connection
from django.db.models.query import QuerySet
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APITestCase

from accounts.models import UserProfile
from posts.models import Post, PostComment, PostLike


class CommentQueryTests(APITestCase):
    def setUp(self) -> None:
        self.post = Post.objects.create(nickname='글쓴이', title='제목', content='본문')
        self.url = f'/api/v1/posts/{self.post.pk}/'

    def add_thread(self, number: int) -> None:
        users = [User.objects.create_user(username=f'{kind}{number}') for kind in ('root', 'reply')]
        for user in users:
            UserProfile.objects.create(user=user, nickname=user.username)
        root = PostComment.objects.create(post=self.post, user=users[0], content='댓글')
        PostComment.objects.create(post=self.post, user=users[1], parent=root, content='답글 1')
        PostComment.objects.create(post=self.post, parent=root, nickname='손님', content='답글 2')

    def load(self) -> tuple[int, list[dict[str, Any]]]:
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        return len(queries), response.json()['post']['comments']

    def test_more_comments_do_not_add_queries_or_change_their_order(self) -> None:
        self.add_thread(1)
        first, _ = self.load()
        for number in range(2, 6):
            self.add_thread(number)
        later, comments = self.load()
        self.assertEqual(later, first)
        self.assertEqual([c['nickname'] for c in comments], ['root5', 'root4', 'root3', 'root2', 'root1'])
        for number, comment in zip(range(5, 0, -1), comments, strict=True):
            self.assertEqual([r['content'] for r in comment['replies']], ['답글 1', '답글 2'])
            self.assertEqual([r['nickname'] for r in comment['replies']], [f'reply{number}', '손님'])


class DoubleClickTests(APITestCase):
    def test_a_like_saved_by_a_simultaneous_request_is_not_an_error(self) -> None:
        cache.clear()
        self.addCleanup(cache.clear)
        post = Post.objects.create(nickname='글쓴이', title='제목', content='본문')
        url = f'/api/v1/posts/{post.pk}/like/'
        self.assertTrue(self.client.post(url).json()['liked'])
        # The other request committed after this one checked for an existing like.
        with patch.object(QuerySet, 'first', return_value=None):
            response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['likeCount'], 1)
        self.assertEqual(PostLike.objects.count(), 1)
