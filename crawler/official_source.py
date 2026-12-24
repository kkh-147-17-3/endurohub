"""Public organizer pages. Only explicitly configured origins can be fetched."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import requests
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class OfficialAttachment:
    url: str
    kind: str
    name: str = ""
    page_url: str = ""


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
    attachments: tuple[OfficialAttachment, ...] = ()


def allowed_url(url: str, hosts: Iterable[str], *, http_host: str | None = None) -> bool:
    try:
        parts = urlsplit(url)
        secure = parts.scheme == "https" and parts.port in (None, 443)
        registered_http = (http_host is not None and parts.scheme == "http"
                           and parts.hostname == http_host and parts.port in (None, 80))
        return ((secure or registered_http) and parts.hostname in hosts
                and parts.username is None and "\\" not in url and not any(c.isspace() for c in url))
    except ValueError:
        return False


_IMAGES = {"image/jpeg", "image/png", "image/webp"}
_DOWNLOAD_TYPES = {"application/octet-stream", "application/download", "application/x-download",
                   "binary/octet-stream", "file/unknown"}
_DOCUMENT_TYPES = {
    "pdf": {"application/pdf", "application/x-pdf"},
    "hwp": {"application/haansofthwp", "application/x-hwp", "application/vnd.hancom.hwp",
            "application/vnd.hancom.hanword", "application/hwp"},
    "hwpx": {"application/zip", "application/hwpx", "application/x-hwpx",
             "application/vnd.hancom.hwpx", "application/vnd.hancom.hanword", "application/x-zip-compressed"},
    "image": _IMAGES,
}


class OfficialFetcher:
    """Follow redirects only inside a sport's source list. Never forward API credentials."""

    def __init__(self, session: requests.Session, hosts: set[str], issues: list[dict], *,
                 allowed_urls: set[str] | None = None,
                 link_policy: Callable[[str], str | None] | None = None,
                 http_host: str | None = None):
        self.http_host = http_host
        self.link_policy = link_policy
        self.allowed_urls = frozenset(allowed_urls) if allowed_urls is not None else None
        self.session = session
        self.hosts = hosts
        self.issues = issues
        self._cache: dict[str, bytes] = {}
        self._destinations: dict[str, str] = {}

    def destination(self, url: str) -> str:
        return self._destinations.get(url, url)

    def _read(self, url: str, *, image: bool,
              attachment: OfficialAttachment | None = None,
              document_policy: Callable[[str], str | None] | None = None) -> bytes:
        target = url
        limit = (8 if image or attachment else 4) * 1024 * 1024
        origin = urlsplit(url).hostname if attachment else None
        headers = {}
        if attachment and attachment.page_url and allowed_url(attachment.page_url, self.hosts):
            referer = urlsplit(attachment.page_url)
            if referer.hostname == origin and not referer.query and not referer.fragment:
                headers["Referer"] = attachment.page_url
        for _ in range(4):
            if attachment:
                safe = document_policy(target) if document_policy else None
                if not safe or urlsplit(safe).hostname != origin:
                    raise ValueError("공개 요강 첨부 경로를 확인할 수 없음")
                target = safe
            if self.link_policy:
                safe_url = self.link_policy(target)
                if not safe_url:
                    raise ValueError("공식 링크 경로 또는 리다이렉트 거부")
                target = safe_url
            http_host = self.http_host if self.link_policy and not image else None
            if (not allowed_url(target, self.hosts, http_host=http_host)
                    or (self.allowed_urls is not None and target not in self.allowed_urls)):
                raise ValueError("공식 출처 범위를 벗어난 주소")
            request_headers = {"headers": headers} if headers else {}
            with self.session.get(target, stream=True, timeout=(5, 15), allow_redirects=False,
                                  **request_headers) as response:
                if response.is_redirect:
                    destination = urljoin(target, response.headers["Location"])
                    if urlsplit(target).scheme == "https" and urlsplit(destination).scheme != "https":
                        raise ValueError("공식 링크 경로 또는 리다이렉트 거부")
                    target = destination
                    continue
                if response.status_code != 200:
                    raise ValueError(f"HTTP {response.status_code}")
                mime = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
                if attachment:
                    if attachment.kind not in _DOCUMENT_TYPES or (mime not in _DOWNLOAD_TYPES
                            and mime not in _DOCUMENT_TYPES[attachment.kind]):
                        raise ValueError("요강 첨부 형식을 확인할 수 없음")
                elif image:
                    if mime not in _IMAGES:
                        raise ValueError("포스터 이미지 형식을 확인할 수 없음")
                elif mime not in {"text/html", "application/xhtml+xml"}:
                    raise ValueError("HTML 응답이 아님")
                buffer = bytearray()
                for chunk in response.iter_content(65536):
                    if len(buffer) + len(chunk) > limit:
                        raise ValueError("공식 페이지 응답 크기 초과")
                    buffer.extend(chunk)
                if not buffer:
                    raise ValueError("빈 응답")
                self._destinations[url] = target
                return bytes(buffer)
        raise ValueError("공식 페이지 리다이렉트 한도 초과")

    def _download(self, url: str, *, image: bool) -> bytes:
        try:
            return self._read(url, image=image)
        except (ValueError, requests.RequestException) as exc:
            detail = type(exc).__name__ if isinstance(exc, requests.RequestException) else str(exc)
            if isinstance(exc, requests.exceptions.SSLError):
                # Keep diagnostics actionable without logging the raw request/exception.
                for marker, reason in (("hostname mismatch", "인증서 호스트 불일치"),
                                       ("self-signed certificate", "자체 서명 인증서"),
                                       ("dh_key_too_small", "서버 TLS 설정 오류")):
                    if marker in str(exc).lower():
                        detail += ": " + reason
                        break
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

    def attachment(self, item: OfficialAttachment, policy: Callable[[str], str | None]) -> bytes:
        """Read a publicly linked document on its organizer's host, including same-host redirects."""
        return self._read(item.url, image=False, attachment=item, document_policy=policy)
