"""Read organizer posts through Meta's Instagram Business Discovery API."""
from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

import requests


_USERNAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.]{0,29}")
_CURSOR = re.compile(r"[A-Za-z0-9_+/.=-]{1,4096}")
_POST_PATH = re.compile(r"/(?:[A-Za-z0-9_.]+/)?(p|reel|tv)/([A-Za-z0-9_-]+)/?")
_MEDIA_FIELDS = (
    "id,caption,media_type,media_url,thumbnail_url,permalink,timestamp,"
    "children{media_type,media_url,thumbnail_url}"
)
_MAX_PAGES = 4
_PAGE_SIZE = 25
_TIMEOUT = (5, 15)
_MAX_IMAGE_BYTES = 8 * 1024 * 1024
_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}
_CDN_DOMAINS = ("cdninstagram.com", "fbcdn.net")


class InstagramError(RuntimeError):
    """API error safe to display to an operator."""


class InstagramAuthError(InstagramError):
    """The same access token cannot be used for the rest of this batch."""


@dataclass(frozen=True)
class InstagramPost:
    id: str
    username: str
    permalink: str
    timestamp: datetime
    caption: str
    image_urls: tuple[str, ...]
    website: str | None = field(default=None, repr=False)


def _mapping(value: object) -> dict:
    return value if isinstance(value, dict) else {}


def _objects(value: object) -> list[dict]:
    return [obj for obj in value if isinstance(obj, dict)] if isinstance(value, list) else []


def _https_host(url: str) -> str | None:
    try:
        target = urlsplit(url)
        if target.scheme == "https" and target.port in {None, 443} and target.username is None:
            return target.hostname
    except ValueError:
        return None
    return None


def _is_meta_cdn(url: str) -> bool:
    host = _https_host(url)
    return bool(host and any(host == domain or host.endswith(f".{domain}") for domain in _CDN_DOMAINS))


def _profile_website(value: object) -> str | None:
    """Keep one URL as a hint only. The organizer allowlist governs any later requests."""
    if not isinstance(value, str):
        return None
    value = value.strip()
    if not value or len(value) > 2048 or "\\" in value or any(c.isspace() or not c.isprintable() for c in value):
        return None
    try:
        parsed = urlsplit(value if "://" in value else "https://" + value)
        if (parsed.scheme not in {"http", "https"} or not parsed.hostname or "." not in parsed.hostname
                or parsed.username is not None or parsed.port not in {None, 80, 443}):
            return None
    except ValueError:
        return None
    return value


def _parse_post(raw: dict, username: str, since: datetime, website: str | None = None) -> InstagramPost | None:
    post_id = raw.get("id")
    url = raw.get("permalink")
    if not isinstance(post_id, str) or not post_id or not isinstance(url, str):
        return None
    if _https_host(url) not in {"instagram.com", "www.instagram.com"}:
        return None
    path = _POST_PATH.fullmatch(urlsplit(url).path)
    if not path:
        return None

    try:
        timestamp = datetime.fromisoformat(raw.get("timestamp", ""))
    except (TypeError, ValueError):
        return None
    if timestamp.utcoffset() is None or timestamp < since:
        return None

    images = []
    children = _objects(_mapping(raw.get("children")).get("data"))
    for media in (raw, *children):
        media_type = media.get("media_type")
        field = "thumbnail_url" if media_type == "VIDEO" else "media_url"
        image = media.get(field)
        if media_type in ("IMAGE", "VIDEO", "CAROUSEL_ALBUM") and isinstance(image, str) and _is_meta_cdn(image):
            images.append(image)

    caption = raw.get("caption")
    return InstagramPost(
        id=post_id,
        username=username,
        permalink=f"https://www.instagram.com/{path[1]}/{path[2]}/",
        timestamp=timestamp.astimezone(timezone.utc),
        caption=caption if isinstance(caption, str) else "",
        image_urls=tuple(dict.fromkeys(images)),
        website=website,
    )


class InstagramClient:
    def __init__(self, access_token: str, ig_user_id: str, api_version: str = "v27.0"):
        access_token = access_token.strip()
        if not access_token or any(char.isspace() for char in access_token):
            raise ValueError("Meta 액세스 토큰을 확인해 주세요")
        if not re.fullmatch(r"[0-9]{1,64}", ig_user_id):
            raise ValueError("Meta Instagram 사용자 ID는 숫자여야 합니다")
        if not re.fullmatch(r"v[0-9]+\.[0-9]+", api_version):
            raise ValueError("Meta Graph API 버전 형식을 확인해 주세요 (예: v27.0)")
        self._url = f"https://graph.facebook.com/{api_version}/{ig_user_id}"
        self._token = access_token
        self._session = requests.Session()
        self._session.trust_env = False  # Prevent netrc from injecting credentials or overriding the bearer header.

    def fetch_posts(self, username: str, since: datetime, limit: int = 20) -> list[InstagramPost]:
        if not _USERNAME.fullmatch(username):
            raise ValueError("Instagram 계정 이름 형식을 확인해 주세요")
        if since.utcoffset() is None:
            raise ValueError("조회 기준일에 시간대가 필요합니다")
        if not 1 <= limit <= _MAX_PAGES * _PAGE_SIZE:
            raise ValueError("계정별 게시물 조회 수는 1~100이어야 합니다")

        username = username.lower()
        posts = {}
        website = None
        after = ""
        seen_cursors = set()
        for _ in range(_MAX_PAGES):
            edge = f"media.limit({min(limit, _PAGE_SIZE)})"
            if after:
                edge += f".after({after})"
            # The website belongs to the account, not the media edge. Read it once per account.
            profile = "" if after else ",website"
            fields = f"business_discovery.username({username}){{{edge}{{{_MEDIA_FIELDS}}}{profile}}}"
            data = self._graph_get(fields)
            account = _mapping(data.get("business_discovery"))
            if not after:
                website = _profile_website(account.get("website"))
            media = _mapping(account.get("media"))
            if not isinstance(media.get("data"), list):
                raise InstagramError("Meta가 계정의 공개 게시물 목록을 반환하지 않았습니다")

            for raw in _objects(media["data"]):
                post = _parse_post(raw, username, since, website)
                if post is not None:
                    posts.setdefault(post.id, post)

            after = _mapping(_mapping(media.get("paging")).get("cursors")).get("after")
            if len(posts) >= limit or not isinstance(after, str) or not _CURSOR.fullmatch(after) or after in seen_cursors:
                break
            seen_cursors.add(after)

        return sorted(posts.values(), key=lambda post: post.timestamp, reverse=True)[:limit]

    def _graph_get(self, fields: str) -> dict:
        try:
            response = self._session.get(
                self._url, headers={"Authorization": f"Bearer {self._token}"},
                params={"fields": fields}, timeout=_TIMEOUT, allow_redirects=False,
            )
            data = _mapping(response.json())
        except (requests.RequestException, ValueError):
            raise InstagramError("Meta Graph API 응답을 읽을 수 없습니다") from None

        error = _mapping(data.get("error"))
        if response.status_code != 200 or error:
            code = error.get("code")
            # Some profiles do not expose this optional field. Retry media only, at most once.
            if (fields.endswith(",website}") and code in (10, 100, 200)
                    and re.search(r"\bwebsite\b", str(error.get("message", "")), re.IGNORECASE)):
                return self._graph_get(fields.removesuffix(",website}") + "}")
            detail = f", Meta 코드 {code}" if type(code) is int else ""
            exception = InstagramAuthError if code == 190 else InstagramError
            raise exception(f"Meta Graph API 요청 실패 (HTTP {response.status_code}{detail})")
        return data

    def fetch_image(self, url: str) -> bytes:
        """Read a temporary image for extraction using only a Meta CDN URL."""
        if not _is_meta_cdn(url):
            raise InstagramError("Meta CDN 이미지 주소를 확인해 주세요")
        try:
            with self._session.get(url, timeout=_TIMEOUT, stream=True, allow_redirects=False) as response:
                media_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                if response.status_code != 200 or media_type not in _IMAGE_TYPES:
                    raise InstagramError("Meta CDN 이미지 응답 형식이 올바르지 않습니다")
                length = response.headers.get("Content-Length", "").lstrip("0")
                if length.isascii() and length.isdigit() and (len(length) > 7 or int(length) > _MAX_IMAGE_BYTES):
                    raise InstagramError("Meta CDN 이미지가 크기 제한을 초과합니다")
                content = bytearray()
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    if len(content) + len(chunk) > _MAX_IMAGE_BYTES:
                        raise InstagramError("Meta CDN 이미지가 크기 제한을 초과합니다")
                    content.extend(chunk)
        except requests.RequestException:
            raise InstagramError("Meta CDN 이미지를 읽을 수 없습니다") from None
        if not content:
            raise InstagramError("Meta CDN 이미지가 비어 있습니다")
        return bytes(content)
