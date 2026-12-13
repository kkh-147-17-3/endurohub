"""Public organizer pages. Only explicitly configured origins can be fetched."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class OfficialPage:
    discipline: str
    organizer: str
    url: str
    title: str
    text: str
    evidence_urls: tuple[str, ...] = ()
    event_date: str | None = None
    event_end_date: str | None = None
    registration_start: str | None = None
    registration_end: str | None = None
    location: str | None = None
    status: str = "unknown"
    image_urls: tuple[str, ...] = ()
    registration_conflict: bool = False
    registration_url: str | None = None


def allowed_url(url: str, hosts: Iterable[str]) -> bool:
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.hostname in hosts and parts.port in (None, 443)
                and parts.username is None and "\\" not in url and not any(c.isspace() for c in url))
    except ValueError:
        return False


class OfficialFetcher:
    """Follow redirects only inside a sport's source list. Never forward API credentials."""

    def __init__(self, session: requests.Session, hosts: set[str], issues: list[dict], *,
                 allowed_urls: set[str] | None = None,
                 link_policy: Callable[[str], str | None] | None = None):
        self.link_policy = link_policy
        self.allowed_urls = frozenset(allowed_urls) if allowed_urls is not None else None
        self.session = session
        self.hosts = hosts
        self.issues = issues
        self._cache: dict[str, bytes] = {}

    def _read(self, url: str, *, image: bool) -> bytes:
        target = url
        limit = (8 if image else 4) * 1024 * 1024
        for _ in range(4):
            if self.link_policy:
                safe_url = self.link_policy(target)
                if not safe_url:
                    raise ValueError("공식 링크 경로 또는 리다이렉트 거부")
                target = safe_url
            if (not allowed_url(target, self.hosts)
                    or (self.allowed_urls is not None and target not in self.allowed_urls)):
                raise ValueError("공식 출처 범위를 벗어난 주소")
            with self.session.get(target, stream=True, timeout=(5, 15), allow_redirects=False) as response:
                if response.is_redirect:
                    target = urljoin(target, response.headers["Location"])
                    continue
                if response.status_code != 200:
                    raise ValueError(f"HTTP {response.status_code}")
                mime = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if image and mime not in {"image/jpeg", "image/png", "image/webp"}:
                    raise ValueError("포스터 이미지 형식을 확인할 수 없음")
                if not image and mime not in {"text/html", "application/xhtml+xml"}:
                    raise ValueError("HTML 응답이 아님")
                buffer = bytearray()
                for chunk in response.iter_content(65536):
                    if len(buffer) + len(chunk) > limit:
                        raise ValueError("공식 페이지 응답 크기 초과")
                    buffer.extend(chunk)
                if not buffer:
                    raise ValueError("빈 응답")
                return bytes(buffer)
        raise ValueError("공식 페이지 리다이렉트 한도 초과")

    def _download(self, url: str, *, image: bool) -> bytes:
        try:
            return self._read(url, image=image)
        except (ValueError, requests.RequestException) as exc:
            detail = type(exc).__name__ if isinstance(exc, requests.RequestException) else str(exc)
            self.issues.append({"source_url": url, "message": detail})
            return b""

    def __call__(self, url: str) -> BeautifulSoup:
        if url not in self._cache:
            self._cache[url] = self._download(url, image=False)
        # Adapters may strip menus or unrelated tables. Keep the cached original intact.
        data = self._cache[url]
        if urlsplit(url).hostname == "akows.com":
            # Two template comments in the UTF-8 page use a legacy encoding.
            for label in ("서브타이틀", "XE컨텐츠"):
                data = data.replace(f"<!--{label}-->".encode("euc-kr"), b"")
        return BeautifulSoup(data or "", "html.parser")

    def poster(self, url: str) -> bytes:
        return self._download(url, image=True)
