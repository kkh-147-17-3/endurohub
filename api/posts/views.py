import os
import secrets
import uuid
from functools import partial
from pathlib import Path
from typing import Any, cast

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.cache import cache
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.db.models import Q, Value
from django.db.models.functions import Coalesce, NullIf
from core.utils import post_count_subqueries
from django.utils import timezone
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.analytics import track
from core.pagination import StandardPagination
from core.uploads import image_extension
from core.utils import check_rate_limit, hash_ip
from races.models import Race
from races.serializers import UpcomingRaceSerializer

from .models import Post, PostComment, PostLike
from .serializers import (
    CommentCreateSerializer,
    CommentDeleteSerializer,
    CommentUpdateSerializer,
    PostCommentSerializer,
    PostCreateSerializer,
    PostListSerializer,
    PostSerializer,
    PostUpdateSerializer,
)


class CommunityRaceSerializer(UpcomingRaceSerializer):
    class Meta(UpcomingRaceSerializer.Meta):
        fields = [*UpcomingRaceSerializer.Meta.fields, 'slug']


class PostListCreateView(APIView):
    """GET /api/v1/posts/ + POST /api/v1/posts/"""

    def get(self, request: Request) -> Response:
        search = request.query_params.get('search')
        category = request.query_params.get('category')
        sort = request.query_params.get('sort', 'latest')
        comment_count_sq, like_count_sq = post_count_subqueries()
        qs = Post.objects.select_related('user__profile').prefetch_related('races').annotate(
            _comment_count=comment_count_sq,
            _like_count=like_count_sq,
        )

        if search:
            # Match the visible name, including guests and profiles with no nickname.
            qs = qs.alias(
                author_name=Coalesce(
                    NullIf('user__profile__nickname', Value('')),
                    NullIf('nickname', Value('')),
                    Value('익명'),
                )
            ).filter(
                Q(title__icontains=search) | Q(content__icontains=search) | Q(author_name__icontains=search)
            )

        if category:
            qs = qs.filter(category=category)

        if sort == 'popular':
            qs = qs.order_by('-view_count', '-created_at')
        else:
            qs = qs.order_by('-created_at')

        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        serializer = PostListSerializer(
            page, many=True,
            context={'include_tagged_races': True},
        )

        response_data = paginator.get_paginated_response(serializer.data).data
        response_data['search'] = search
        response_data['category'] = category
        response_data['sort'] = sort

        # Sidebar data
        from datetime import timedelta
        seven_days_ago = timezone.now() - timedelta(days=7)
        popular_qs = Post.objects.prefetch_related('races').annotate(
            _comment_count=comment_count_sq,
            _like_count=like_count_sq,
        ).filter(
            created_at__gte=seven_days_ago,
        ).order_by('-view_count')[:5]
        upcoming_races = Race.objects.registration_open().upcoming()[:5]

        response_data['sidebar'] = {
            'popularPosts': PostListSerializer(
                popular_qs, many=True,
                context={'include_tagged_races': False},
            ).data,
            'upcomingRaces': CommunityRaceSerializer(upcoming_races, many=True).data,
        }

        return Response(response_data)

    def post(self, request: Request) -> Response:
        ip_hash = hash_ip(request)

        # Rate limit: 10/hour
        allowed, _ = check_rate_limit(ip_hash, 'post', 10, 3600)
        if not allowed:
            return Response(
                {'errors': {'post': ['글 작성 제한에 도달했습니다. 잠시 후 다시 시도해주세요.']}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user: User | None = None
        if request.user.is_authenticated:
            user = request.user
        images_files = request.FILES.getlist('images')
        serializer = PostCreateSerializer(
            data=request.data, context={'request': request, 'new_files': images_files},
        )
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data

        # Validate image uploads
        if images_files:
            error = _validate_images(images_files)
            if error:
                return Response(
                    {'errors': {'images': [error]}},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

        password_hash = make_password(data['password']) if data.get('password') else ''

        post = Post.objects.create(
            user=user,
            nickname=data.get('nickname') or None,
            title=data['title'],
            content=data['content'],
            category=data.get('category') or None,
            password=password_hash,
            ip_hash=ip_hash,
        )

        # Save images with post_id directory
        if images_files:
            image_paths = _save_images(images_files, post.id)
            Post.objects.filter(pk=post.pk).update(images=image_paths)
            post.images = image_paths

        # Attach races
        race_ids = data.get('race_ids')
        if race_ids:
            post.races.set(race_ids)

        track('post_create', request, {
            'category': post.category,
        }, item_id=str(post.pk), item_type='post')

        post.refresh_from_db()
        return Response({
            'success': True,
            'message': '글이 등록되었습니다.',
            'post': PostSerializer(
                post,
                context={'include_tagged_races': True, 'request': request},
            ).data,
            'redirect': f'/posts/{post.id}',
        }, status=status.HTTP_201_CREATED)


def _validate_images(files: list[UploadedFile]) -> str | None:
    if len(files) > 5:
        return '이미지는 최대 5개까지 첨부 가능합니다.'
    allowed_types = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
    max_size = 5 * 1024 * 1024  # 5MB
    for f in files:
        if f.content_type not in allowed_types:
            return '지원되는 이미지 형식: jpeg, png, gif, webp'
        if not f.size or f.size > max_size:
            return '이미지 크기는 최대 5MB까지 가능합니다.'
        if not image_extension(f):
            return '지원되는 이미지 형식: jpeg, png, gif, webp'
    return None


def _save_images(files: list[UploadedFile], post_id: int) -> list[str]:
    save_dir = os.path.join(str(settings.MEDIA_ROOT), 'posts', str(post_id))
    os.makedirs(save_dir, exist_ok=True)
    paths = []
    for f in files:
        ext = image_extension(f)
        if not ext:
            raise ValueError('Images must be validated before saving.')
        filename = f'{uuid.uuid4().hex[:12]}{ext}'
        filepath = os.path.join(save_dir, filename)
        with open(filepath, 'wb') as dest:
            for chunk in f.chunks():
                dest.write(chunk)
        paths.append(f'posts/{post_id}/{filename}')
    return paths


class PostInlineImageUploadView(APIView):
    """POST /api/v1/posts/upload-image/"""

    ALLOWED_TYPES = ['image/jpeg', 'image/png', 'image/gif', 'image/webp']
    MAX_SIZE = 5 * 1024 * 1024  # 5MB

    def post(self, request: Request) -> Response:
        ip_hash = hash_ip(request)

        # Rate limit: 30/hour
        allowed, _ = check_rate_limit(ip_hash, 'inline_image', 30, 3600)
        if not allowed:
            return Response(
                {'error': '이미지 업로드 제한에 도달했습니다. 잠시 후 다시 시도해주세요.'},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        image = request.FILES.get('image')
        if not image:
            return Response(
                {'error': '이미지 파일을 선택해주세요.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if image.content_type not in self.ALLOWED_TYPES:
            return Response(
                {'error': '지원되는 이미지 형식: jpeg, png, gif, webp'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        image_size = image.size
        if image_size is None or image_size <= 0:
            return Response(
                {'error': '비어 있거나 크기를 확인할 수 없는 이미지 파일입니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if image_size > self.MAX_SIZE:
            return Response(
                {'error': '이미지 크기는 최대 5MB까지 가능합니다.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ext = image_extension(image)
        if not ext:
            return Response(
                {'error': '지원되는 이미지 형식: jpeg, png, gif, webp'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # Save to storage/posts/inline/{YYYY-MM}/{uuid12}.{ext}
        now = timezone.now()
        month_dir = now.strftime('%Y-%m')
        save_dir = os.path.join(str(settings.MEDIA_ROOT), 'posts', 'inline', month_dir)
        os.makedirs(save_dir, exist_ok=True)

        filename = f'{uuid.uuid4().hex[:12]}{ext}'
        filepath = os.path.join(save_dir, filename)

        with open(filepath, 'wb') as dest:
            for chunk in image.chunks():
                dest.write(chunk)

        url = f'/storage/posts/inline/{month_dir}/{filename}'
        return Response({'url': url}, status=status.HTTP_201_CREATED)


class PostAvailableRacesView(APIView):
    """GET /api/v1/posts/races/"""

    def get(self, request: Request) -> Response:
        search = request.query_params.get('search', '').strip()
        candidates = Race.objects.all()
        if search:
            candidates = candidates.by_name(search)
        # Include both past and future races even during busy seasons.
        today = timezone.localdate()
        recent = candidates.filter(race_date__lt=today).order_by('-race_date', '-pk')[:50]
        upcoming = candidates.filter(race_date__gte=today).order_by('race_date', 'pk')[:50]
        races = [*recent, *upcoming]
        return Response({
            'races': UpcomingRaceSerializer(races, many=True).data,
        })


class PostDetailUpdateDeleteView(APIView):
    """GET/PUT/DELETE /api/v1/posts/{id}/"""

    def get(self, request: Request, pk: int) -> Response:
        try:
            post = Post.objects.prefetch_related(
                'races',
                'comments__replies',
            ).get(pk=pk)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        post.increment_view_count()

        track('post_view', request, {
            'category': post.category,
        }, item_id=str(post.pk), item_type='post')

        # Check like status
        ip_hash = hash_ip(request)
        has_liked = PostLike.objects.filter(post=post, ip_hash=ip_hash).exists()

        # Previous / next posts follow the post list ordering (-created_at):
        # "이전 글" = the row above in the list (newer post),
        # "다음 글" = the row below in the list (older post).
        prev_post = Post.objects.filter(created_at__gt=post.created_at).order_by('created_at').first()
        next_post = Post.objects.filter(created_at__lt=post.created_at).order_by('-created_at').first()

        # Sidebar data
        from datetime import timedelta
        seven_days_ago = timezone.now() - timedelta(days=7)
        comment_count_sq, like_count_sq = post_count_subqueries()
        popular_qs = Post.objects.prefetch_related('races').annotate(
            _comment_count=comment_count_sq,
            _like_count=like_count_sq,
        ).filter(
            created_at__gte=seven_days_ago,
        ).order_by('-view_count')[:5]
        upcoming_races = Race.objects.registration_open().upcoming()[:5]

        # Other community posts tagged to the same race(s) as this post.
        recent_posts = Post.objects.select_related('user__profile').annotate(
            _comment_count=comment_count_sq, _like_count=like_count_sq,
        ).exclude(pk=post.pk).order_by('-created_at', '-pk')[:5]
        race_ids = list(post.races.values_list('id', flat=True))
        same_race_posts: Any = []
        if race_ids:
            same_race_qs = Post.objects.prefetch_related('races').annotate(
                _comment_count=comment_count_sq,
                _like_count=like_count_sq,
            ).filter(
                races__id__in=race_ids,
            ).exclude(pk=post.pk).distinct().order_by('-created_at')[:5]
            same_race_posts = PostListSerializer(
                same_race_qs, many=True,
                context={'include_tagged_races': True},
            ).data

        return Response({
            'post': PostSerializer(
                post,
                context={
                    'include_tagged_races': True,
                    'include_comments': True,
                    'request': request,
                },
            ).data,
            'hasLiked': has_liked,
            'prevPost': {'id': prev_post.id, 'title': prev_post.title} if prev_post else None,
            'nextPost': {'id': next_post.id, 'title': next_post.title} if next_post else None,
            'sidebar': {
                'popularPosts': PostListSerializer(
                    popular_qs, many=True,
                    context={'include_tagged_races': False},
                ).data,
                'upcomingRaces': CommunityRaceSerializer(upcoming_races, many=True).data,
                'recentPosts': PostListSerializer(recent_posts, many=True, context={'include_tagged_races': False}).data,
                'sameRacePosts': same_race_posts,
            }
        })

    @transaction.atomic
    def put(self, request: Request, pk: int) -> Response:
        try:
            post = Post.objects.select_for_update().get(pk=pk)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        # Check authorization: either authenticated owner or edit token
        is_owner = (
            request.user and request.user.is_authenticated
            and post.user_id and post.user_id == request.user.id
        )

        new_files = request.FILES.getlist('images')
        serializer = PostUpdateSerializer(
            data=request.data, context={'images': post.images, 'new_files': new_files},
        )
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data
        edit_token = ''

        if not is_owner:
            # Verify edit token for non-owner
            edit_token = data.get('edit_token', '')
            if not edit_token:
                return Response(
                    {'errors': {'password': ['수정 권한이 없습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )
            cache_key = f'edit_token:{post.pk}:{edit_token}'
            if not cache.get(cache_key):
                return Response(
                    {'errors': {'password': ['수정 권한이 없습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )

        existing_images = data['existing_images']
        error = _validate_images(new_files)
        if len(existing_images) + len(new_files) > 5:
            error = '이미지는 최대 5개까지 첨부 가능합니다.'
        if error:
            return Response(
                {'errors': {'images': [error]}},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        # Omitted attachment lists mean no change. Only remove files already
        # owned by this post, and only once the database update is committed.
        removed = set(post.images or []) - set(existing_images)
        new_paths = _save_images(new_files, post.pk) if new_files else []
        post.nickname = data.get('nickname') or None
        post.title = data['title']
        post.content = data['content']
        post.category = data.get('category') or None
        post.images = existing_images + new_paths or None
        post.save(update_fields=['nickname', 'title', 'content', 'category', 'images', 'updated_at'])
        post.races.set(data.get('race_ids') or [])

        post_dir = Path(settings.MEDIA_ROOT) / 'posts' / str(post.pk)
        for old_path in removed:
            path = Path(settings.MEDIA_ROOT) / old_path
            if path.parent == post_dir:
                transaction.on_commit(partial(path.unlink, missing_ok=True), robust=True)

        if not is_owner and edit_token:
            transaction.on_commit(partial(cache.delete, f'edit_token:{post.pk}:{edit_token}'))

        post.refresh_from_db()
        return Response({
            'success': True,
            'message': '글이 수정되었습니다.',
            'post': PostSerializer(
                post,
                context={'include_tagged_races': True},
            ).data,
            'redirect': f'/posts/{post.id}',
        })

    def delete(self, request: Request, pk: int) -> Response:
        try:
            post = Post.objects.get(pk=pk)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_owner = (
            request.user and request.user.is_authenticated
            and post.user_id and post.user_id == request.user.id
        )

        if not is_owner:
            password = cast(dict[str, Any], request.data).get('password', '')
            if not post.check_password(password):
                return Response(
                    {'errors': {'password': ['비밀번호가 일치하지 않습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Delete image files
        if post.images:
            for img_path in post.images:
                full_path = os.path.join(str(settings.MEDIA_ROOT), img_path)
                if os.path.exists(full_path):
                    os.remove(full_path)
            # Remove directory
            post_dir = os.path.join(str(settings.MEDIA_ROOT), 'posts', str(post.pk))
            if os.path.isdir(post_dir):
                import shutil
                shutil.rmtree(post_dir, ignore_errors=True)

        post.delete()
        return Response({
            'success': True,
            'message': '글이 삭제되었습니다.',
            'redirect': '/posts',
        })


class PostVerifyPasswordView(APIView):
    """POST /api/v1/posts/{id}/verify-password/"""

    def post(self, request: Request, pk: int) -> Response:
        try:
            post = Post.objects.prefetch_related('races').get(pk=pk)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_owner = (
            request.user and request.user.is_authenticated
            and post.user_id and post.user_id == request.user.id
        )

        if not is_owner:
            password = cast(dict[str, Any], request.data).get('password', '')
            if not post.check_password(password):
                return Response(
                    {'errors': {'password': ['비밀번호가 일치하지 않습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )

        # Generate edit token (valid for 5 minutes)
        edit_token = secrets.token_hex(32)
        cache.set(f'edit_token:{post.pk}:{edit_token}', True, 300)

        # Available races for tagging
        upcoming_races = Race.objects.upcoming()[:100]
        tagged_race_ids = list(post.races.values_list('id', flat=True))

        # Combine upcoming + already tagged (deduplicated)
        all_race_ids = set(r.id for r in upcoming_races) | set(tagged_race_ids)
        all_races = Race.objects.filter(id__in=all_race_ids).order_by('race_date')

        return Response({
            'success': True,
            'post': PostSerializer(
                post,
                context={'include_tagged_races': True},
            ).data,
            'races': UpcomingRaceSerializer(all_races, many=True).data,
            'editToken': edit_token,
        })


class CommentCreateView(APIView):
    """POST /api/v1/posts/{id}/comments/"""

    def post(self, request: Request, post_id: int) -> Response:
        try:
            post = Post.objects.get(pk=post_id)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        ip_hash = hash_ip(request)

        # Rate limit: 10/10min
        allowed, _ = check_rate_limit(ip_hash, 'comment', 10, 600)
        if not allowed:
            return Response(
                {'errors': {'comment': ['댓글 작성 제한에 도달했습니다. 잠시 후 다시 시도해주세요.']}},
                status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        user: User | None = None
        if request.user.is_authenticated:
            user = request.user
        serializer = CommentCreateSerializer(data=request.data, context={'request': request})
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data
        parent_id = data.get('parent_id')

        if parent_id:
            try:
                parent = PostComment.objects.get(pk=parent_id)
            except PostComment.DoesNotExist:
                return Response(
                    {'errors': {'comment': ['잘못된 요청입니다.']}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if parent.post_id != post.pk:
                return Response(
                    {'errors': {'comment': ['잘못된 요청입니다.']}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if parent.parent_id is not None:
                return Response(
                    {'errors': {'comment': ['대댓글에는 답글을 달 수 없습니다.']}},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        else:
            parent = None

        password_hash = make_password(data['password']) if data.get('password') else ''

        comment = PostComment.objects.create(
            post=post,
            parent=parent,
            user=user,
            nickname=data.get('nickname') or None,
            content=data['content'],
            password=password_hash,
            ip_hash=ip_hash,
        )

        return Response({
            'success': True,
            'message': '댓글이 등록되었습니다.',
            'comment': PostCommentSerializer(comment, context={'request': request}).data,
        }, status=status.HTTP_201_CREATED)


class CommentUpdateDeleteView(APIView):
    """PUT/DELETE /api/v1/posts/{id}/comments/{commentId}/"""

    def put(self, request: Request, post_id: int, comment_id: int) -> Response:
        try:
            comment = PostComment.objects.get(pk=comment_id, post_id=post_id)
        except PostComment.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_owner = (
            request.user and request.user.is_authenticated
            and comment.user_id and comment.user_id == request.user.id
        )

        serializer = CommentUpdateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(
                {'errors': serializer.errors},
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )

        data = serializer.validated_data

        if not is_owner:
            if not comment.check_password(data.get('password', '')):
                return Response(
                    {'errors': {'password': ['비밀번호가 일치하지 않습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )

        PostComment.objects.filter(pk=comment.pk).update(content=data['content'])
        comment.refresh_from_db()

        return Response({
            'success': True,
            'message': '댓글이 수정되었습니다.',
            'comment': PostCommentSerializer(comment, context={'request': request}).data,
        })

    def delete(self, request: Request, post_id: int, comment_id: int) -> Response:
        try:
            comment = PostComment.objects.get(pk=comment_id, post_id=post_id)
        except PostComment.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        is_owner = (
            request.user and request.user.is_authenticated
            and comment.user_id and comment.user_id == request.user.id
        )

        if not is_owner:
            serializer = CommentDeleteSerializer(data=request.data)
            if not serializer.is_valid():
                return Response(
                    {'errors': serializer.errors},
                    status=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

            if not comment.check_password(serializer.validated_data.get('password', '')):
                return Response(
                    {'errors': {'password': ['비밀번호가 일치하지 않습니다.']}},
                    status=status.HTTP_403_FORBIDDEN,
                )

        comment.delete()
        return Response({
            'success': True,
            'message': '댓글이 삭제되었습니다.',
        })


class PostLikeToggleView(APIView):
    """POST /api/v1/posts/{id}/like/"""

    def post(self, request: Request, post_id: int) -> Response:
        try:
            post = Post.objects.get(pk=post_id)
        except Post.DoesNotExist:
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        ip_hash = hash_ip(request)

        existing = PostLike.objects.filter(post=post, ip_hash=ip_hash).first()
        if existing:
            # Unlike (no rate limit for unlike)
            existing.delete()
            like_count = PostLike.objects.filter(post=post).count()
            return Response({
                'success': True,
                'liked': False,
                'likeCount': like_count,
            })
        else:
            # Like with rate limit: 20/hour
            allowed, _ = check_rate_limit(ip_hash, 'like', 20, 3600)
            if not allowed:
                return Response({
                    'success': False,
                    'message': '추천 횟수 제한에 도달했습니다. 잠시 후 다시 시도해주세요.',
                }, status=status.HTTP_429_TOO_MANY_REQUESTS)

            PostLike.objects.create(post=post, ip_hash=ip_hash)
            like_count = PostLike.objects.filter(post=post).count()
            return Response({
                'success': True,
                'liked': True,
                'likeCount': like_count,
            })
