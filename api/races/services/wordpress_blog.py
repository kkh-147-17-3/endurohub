from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from PIL import Image


class WordPressBlogError(Exception):
    pass


class WordPressBlog:
    def __init__(self, site_url: str, username: str, password: str) -> None:
        site_url = site_url.strip().rstrip('/')
        try:
            parsed = urlsplit(site_url)
            port = parsed.port
        except ValueError:
            raise WordPressBlogError('WORDPRESS_BLOG_URL 주소 형식이 올바르지 않습니다.') from None
        if parsed.scheme != 'https' or not parsed.hostname or any(
            (parsed.username, parsed.password, parsed.query, parsed.fragment)
        ) or port == 0:
            raise WordPressBlogError('WORDPRESS_BLOG_URL에는 HTTPS 사이트 주소를 설정하세요.')
        if not username.strip() or not password.strip():
            raise WordPressBlogError('WORDPRESS_APP_USERNAME과 WORDPRESS_APP_PASSWORD를 설정하세요.')
        self.site_url = site_url
        self.client = httpx.Client(
            base_url=f'{site_url}/wp-json/wp/v2/',
            auth=(username.strip(), password.strip()),
            timeout=30,
            follow_redirects=False,
        )

    def _request(self, method: str, endpoint: str, **kwargs: Any) -> Any:
        try:
            response = self.client.request(method, endpoint, **kwargs)
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise WordPressBlogError(f'WordPress {method} {endpoint} 요청 실패 (HTTP {status}).') from None
        except httpx.RequestError:
            raise WordPressBlogError(f'WordPress {method} {endpoint} 연결에 실패했습니다.') from None
        try:
            return response.json()
        except ValueError:
            raise WordPressBlogError(f'WordPress {endpoint} 응답이 JSON 형식이 아닙니다.') from None

    @staticmethod
    def _id(item: Any) -> int:
        value = item.get('id') if isinstance(item, dict) else None
        if type(value) is not int or value <= 0:
            raise WordPressBlogError('WordPress 응답에 올바른 ID가 없습니다.')
        return value

    def _find(self, endpoint: str, slug: str, **params: str) -> dict[str, Any] | None:
        items = self._request('GET', endpoint, params={'slug': slug, 'per_page': 2, **params})
        if not isinstance(items, list):
            raise WordPressBlogError(f'WordPress {endpoint} 목록 응답 형식이 올바르지 않습니다.')
        if len(items) > 1:
            raise WordPressBlogError(f'WordPress {endpoint}에 동일한 슬러그가 여러 개 있습니다: {slug}')
        if not items:
            return None
        self._id(items[0])
        return dict(items[0])

    def existing_draft(self, slug: str) -> int | None:
        post = self._find('posts', slug, status='any', context='edit', _fields='id,status')
        if post is None:
            return None
        if post.get('status') != 'draft':
            raise WordPressBlogError(f'기존 글 #{post["id"]}의 상태가 draft가 아닙니다. 원본 글을 유지합니다.')
        return self._id(post)

    def schedule_category(self) -> int:
        category = self._find('categories', 'race-schedule', _fields='id')
        if category is None:
            raise WordPressBlogError('WordPress에서 race-schedule 카테고리를 찾지 못했습니다.')
        return self._id(category)

    def find_cover(self, slug: str) -> int | None:
        image = self._find('media', slug, _fields='id')
        return self._id(image) if image else None

    def upload_cover(self, path: Path, slug: str, title: str) -> int:
        formats = {'PNG': ('png', 'image/png'), 'JPEG': ('jpg', 'image/jpeg'), 'WEBP': ('webp', 'image/webp')}
        try:
            with path.open('rb') as image_file:
                with Image.open(image_file) as image:
                    image_format = image.format
                    image.verify()
                if image_format not in formats:
                    raise WordPressBlogError('대표 이미지는 PNG, JPEG, WebP 형식이어야 합니다.')
                ext, mime = formats[image_format]
                image_file.seek(0)
                media = self._request(
                    'POST', 'media',
                    files={'file': (f'{slug}.{ext}', image_file, mime)},
                    data={'slug': slug, 'title': title, 'alt_text': f'{title} 대표 이미지'},
                )
        except (OSError, SyntaxError, Image.DecompressionBombError):
            raise WordPressBlogError(f'대표 이미지 파일을 읽을 수 없습니다: {path}') from None
        return self._id(media)

    def create_draft(
        self, *, slug: str, title: str, content: str, category: int, media: int,
        home_title: str, home_excerpt: str,
    ) -> int:
        home_meta = {'_eh_home_title': home_title, '_eh_home_excerpt': home_excerpt}
        post = self._request('POST', 'posts', json={
            'slug': slug, 'title': title, 'content': content, 'status': 'draft',
            'categories': [category], 'featured_media': media,
            'meta': home_meta,
        })
        post_id = self._id(post)
        if post.get('status') != 'draft' or post.get('featured_media') != media:
            raise WordPressBlogError(f'글 #{post_id}의 초안 상태와 대표 이미지 설정을 확인하세요.')
        saved = post.get('meta')
        if not isinstance(saved, dict) or any(saved.get(k) != v for k, v in home_meta.items()):
            raise WordPressBlogError(
                f'초안 #{post_id}의 홈 문구 저장을 확인할 수 없습니다. '
                f'테마와 편집 화면을 확인하세요. {self.edit_url(post_id)}'
            )
        if post.get('eh_monthly_seo_ready') is not True:
            raise WordPressBlogError(
                f'초안 #{post_id}의 SEO 설정과 대표 이미지 대체 텍스트 저장을 확인할 수 없습니다. '
                f'EnduroHub Blog 1.7.0 이상과 편집 화면을 확인하세요. {self.edit_url(post_id)}'
            )
        return post_id

    def edit_url(self, post_id: int) -> str:
        return f'{self.site_url}/wp-admin/post.php?post={post_id}&action=edit'
