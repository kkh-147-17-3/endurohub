import re
from datetime import datetime
from html import unescape
from typing import Any
from unicodedata import category

from django.db.models import Prefetch
from django.utils import timezone

from rest_framework import serializers

from core.sanitize import html_to_text, sanitize_html
from .models import Post, PostComment, PostLike


def _has_visible_text(text: str) -> bool:
    # Ignore formatting controls and combining marks when testing for a base
    # character. Hangul fillers and braille blank are classified as letters/symbols.
    return any(category(ch)[0] in 'LNPS' and ch not in '\u115f\u1160\u3164\uffa0\u2800' for ch in text)


def _format_created_at(value: datetime | None) -> str:
    if value is None:
        return ''
    # Legacy timestamps without an offset already represent the displayed wall time.
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.strftime('%Y.%m.%d %H:%M')


class PostCommentSerializer(serializers.ModelSerializer[PostComment]):
    nickname = serializers.SerializerMethodField()
    is_reply = serializers.SerializerMethodField()
    created_at_formatted = serializers.SerializerMethodField()
    replies = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()

    class Meta:
        model = PostComment
        fields = [
            'id', 'post_id', 'parent_id', 'nickname', 'content',
            'is_reply', 'created_at', 'created_at_formatted', 'replies',
            'is_owner',
        ]

    def get_nickname(self, obj: PostComment) -> str:
        return obj.display_nickname

    def get_is_reply(self, obj: PostComment) -> bool:
        return obj.is_reply

    def get_created_at_formatted(self, obj: PostComment) -> str:
        return _format_created_at(obj.created_at)

    def get_is_owner(self, obj: PostComment) -> bool:
        request = self.context.get('request')
        if request and hasattr(request, 'user') and request.user.is_authenticated:
            return obj.user_id == request.user.id if obj.user_id else False
        return False

    def get_replies(self, obj: PostComment) -> Any:
        if obj.parent_id is not None:
            return []
        # Sorting in Python keeps the prefetched rows.
        replies = sorted(obj.replies.all(), key=lambda reply: reply.created_at)
        return PostCommentSerializer(replies, many=True, context=self.context).data


class PostSerializer(serializers.ModelSerializer[Post]):
    nickname = serializers.SerializerMethodField()
    image_srcs = serializers.SerializerMethodField()
    comment_count = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    created_at_formatted = serializers.SerializerMethodField()
    tagged_races = serializers.SerializerMethodField()
    comments = serializers.SerializerMethodField()
    content_text = serializers.SerializerMethodField()
    is_owner = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            'id', 'nickname', 'title', 'content', 'content_text',
            'category',
            'images', 'image_srcs',
            'view_count', 'comment_count', 'like_count',
            'created_at', 'created_at_formatted', 'updated_at',
            'tagged_races', 'comments', 'is_owner',
        ]

    def get_nickname(self, obj: Post) -> str:
        return obj.display_nickname

    def get_image_srcs(self, obj: Post) -> list[str]:
        return obj.image_srcs

    def get_comment_count(self, obj: Post) -> int:
        if hasattr(obj, '_comment_count'):
            return int(getattr(obj, '_comment_count'))
        return obj.comment_count

    def get_like_count(self, obj: Post) -> int:
        if hasattr(obj, '_like_count'):
            return int(getattr(obj, '_like_count'))
        return obj.like_count

    def get_created_at_formatted(self, obj: Post) -> str:
        return _format_created_at(obj.created_at)

    def get_tagged_races(self, obj: Post) -> Any:
        include_races = self.context.get('include_tagged_races', False)
        if not include_races:
            return None
        from races.serializers import TaggedRaceSerializer
        return TaggedRaceSerializer(obj.races.all(), many=True).data

    def get_comments(self, obj: Post) -> Any:
        include_comments = self.context.get('include_comments', False)
        if not include_comments:
            return None
        root_comments = obj.comments.filter(
            parent_id__isnull=True
        ).select_related('user__profile').prefetch_related(
            Prefetch('replies', PostComment.objects.select_related('user__profile').order_by('created_at')),
        ).order_by('-created_at')
        return PostCommentSerializer(root_comments, many=True, context=self.context).data

    def get_is_owner(self, obj: Post) -> bool:
        request = self.context.get('request')
        if request and hasattr(request, 'user') and request.user.is_authenticated:
            return obj.user_id == request.user.id if obj.user_id else False
        return False

    def get_content_text(self, obj: Post) -> str:
        text = html_to_text(obj.content) if obj.content else ''
        return text[:500]


class PostListSerializer(serializers.ModelSerializer[Post]):
    """Lighter serializer for post listings (no comments)."""
    nickname = serializers.SerializerMethodField()
    image_srcs = serializers.SerializerMethodField()
    comment_count = serializers.SerializerMethodField()
    like_count = serializers.SerializerMethodField()
    created_at_formatted = serializers.SerializerMethodField()
    tagged_races = serializers.SerializerMethodField()
    content_text = serializers.SerializerMethodField()

    class Meta:
        model = Post
        fields = [
            'id', 'nickname', 'title', 'content', 'content_text',
            'category',
            'images', 'image_srcs',
            'view_count', 'comment_count', 'like_count',
            'created_at', 'created_at_formatted', 'updated_at',
            'tagged_races',
        ]

    def get_nickname(self, obj: Post) -> str:
        return obj.display_nickname

    def get_image_srcs(self, obj: Post) -> list[str]:
        return obj.image_srcs

    def get_comment_count(self, obj: Post) -> int:
        if hasattr(obj, '_comment_count'):
            return int(getattr(obj, '_comment_count'))
        return obj.comment_count

    def get_like_count(self, obj: Post) -> int:
        if hasattr(obj, '_like_count'):
            return int(getattr(obj, '_like_count'))
        return obj.like_count

    def get_created_at_formatted(self, obj: Post) -> str:
        return _format_created_at(obj.created_at)

    def get_tagged_races(self, obj: Post) -> Any:
        from races.serializers import TaggedRaceSerializer
        return TaggedRaceSerializer(obj.races.all(), many=True).data

    def get_content_text(self, obj: Post) -> str:
        text = html_to_text(obj.content) if obj.content else ''
        return text[:500]


class PostBodySerializer(serializers.Serializer[dict[str, Any]]):
    nickname = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)
    title = serializers.CharField(max_length=100)
    content = serializers.CharField(allow_blank=True)
    category = serializers.ChoiceField(
        choices=[c[0] for c in Post.CATEGORY_CHOICES],
        required=False, allow_null=True, allow_blank=True,
    )
    race_ids = serializers.ListField(
        child=serializers.IntegerField(),
        required=False,
        allow_null=True,
        max_length=5,
    )

    def validate_title(self, value: str) -> str:
        if not _has_visible_text(value):
            raise serializers.ValidationError('제목을 입력해주세요.')
        if len(value) > 100:
            raise serializers.ValidationError('제목은 최대 100자까지 입력 가능합니다.')
        return value.strip()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        sanitized = sanitize_html(attrs['content'])
        text = unescape(html_to_text(sanitized))
        if len(text) > 10000:
            raise serializers.ValidationError({'content': '내용은 최대 10000자까지 입력 가능합니다.'})
        # An empty Tiptap paragraph, an invisible character or an image whose
        # source was stripped by the sanitizer cannot stand in for a body.
        if not _has_visible_text(text):
            has_image = re.search(r'<img\b[^>]*\ssrc="/storage/posts/inline/', sanitized)
            if not has_image and not (attrs.get('existing_images') or self.context.get('new_files')):
                raise serializers.ValidationError({'content': '내용을 입력하거나 이미지를 첨부해 주세요.'})
        attrs['content'] = sanitized
        return attrs

    def validate_race_ids(self, value: list[int]) -> list[int]:
        if value and len(value) > 5:
            raise serializers.ValidationError('대회 태그는 최대 5개까지 선택 가능합니다.')
        if value:
            from races.models import Race
            existing = Race.objects.filter(id__in=value).count()
            if existing != len(value):
                raise serializers.ValidationError('존재하지 않는 대회가 포함되어 있습니다.')
        return value


class PostCreateSerializer(PostBodySerializer):
    password = serializers.CharField(min_length=4, max_length=50, required=False, allow_blank=True, default='')

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        # Password is required only for unauthenticated users
        request = self.context.get('request')
        is_authenticated = request and hasattr(request, 'user') and request.user.is_authenticated
        password = attrs.get('password', '')
        if not is_authenticated and (not password or len(password) < 4):
            raise serializers.ValidationError({'password': ['비밀번호는 최소 4자 이상이어야 합니다.']})
        return super().validate(attrs)


class PostUpdateSerializer(PostBodySerializer):
    edit_token = serializers.CharField(required=False, allow_blank=True, default='')
    existing_images = serializers.ListField(
        child=serializers.CharField(), required=False, allow_null=True, max_length=5,
    )
    remove_images = serializers.ListField(child=serializers.CharField(), required=False, max_length=5)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        old: list[str] = self.context.get('images') or []
        retained = attrs.get('existing_images')
        removed = attrs.get('remove_images') or []
        if retained is None:
            retained = [path for path in old if path not in removed]
        if (not set(retained + removed) <= set(old) or len(set(retained)) != len(retained)
                or set(retained).intersection(removed)):
            raise serializers.ValidationError({'images': '첨부 목록이 변경됐습니다. 글을 다시 확인해 주세요.'})
        attrs['existing_images'] = retained
        return super().validate(attrs)


class CommentCreateSerializer(serializers.Serializer[dict[str, Any]]):
    parent_id = serializers.IntegerField(required=False, allow_null=True)
    nickname = serializers.CharField(max_length=50, required=False, allow_blank=True, allow_null=True)
    content = serializers.CharField(max_length=1000)
    password = serializers.CharField(min_length=4, max_length=50, required=False, allow_blank=True, default='')

    def validate_content(self, value: str) -> str:
        if not _has_visible_text(value):
            raise serializers.ValidationError('댓글 내용을 입력해주세요.')
        if len(value) > 1000:
            raise serializers.ValidationError('댓글은 최대 1000자까지 입력 가능합니다.')
        return value.strip()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        request = self.context.get('request')
        is_authenticated = request and hasattr(request, 'user') and request.user.is_authenticated
        password = attrs.get('password', '')
        if not is_authenticated and (not password or len(password) < 4):
            raise serializers.ValidationError({'password': ['비밀번호는 최소 4자 이상이어야 합니다.']})
        return attrs


class CommentUpdateSerializer(serializers.Serializer[dict[str, Any]]):
    content = serializers.CharField(max_length=1000)
    password = serializers.CharField(required=False, allow_blank=True, default='')

    def validate_content(self, value: str) -> str:
        if not _has_visible_text(value):
            raise serializers.ValidationError('댓글 내용을 입력해주세요.')
        return value.strip()


class CommentDeleteSerializer(serializers.Serializer[dict[str, Any]]):
    password = serializers.CharField(required=False, allow_blank=True, default='')
