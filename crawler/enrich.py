"""공식 요강에서 대회명·일자·장소를 대조한 뒤 종목, 참가비, 기념품, 이미지를 보강한다.

공식 사이트가 없는 경우 기존 누락 필드만 보강한다. 공식 관측값은 저장 직전에
서버에서 잠금과 기존 값을 다시 대조한다. 기존 이미지의 제외는 승인 후에만 반영한다.
"""
import base64
from contextlib import ExitStack
import hashlib
import json
import logging
import time
import re
from urllib.parse import parse_qs, unquote, urldefrag, urljoin, urlparse

import requests
from playwright.sync_api import (
    sync_playwright, Page, Error as PlaywrightError, TimeoutError as PlaywrightTimeout,
)

from . import config, course_schedules, guides, identity, kma, organizer_checks, organizer_media, period_races, series_events
from . import notices as registration_notices
from .navigation import calendar_candidate, event_id, expanded_links, search_calendar, series_links
from .organizer_browser import ordinary_page as _ordinary_page, plain_denial, retry_url
from .public_assets import read_public, protect_browser
from urllib3.exceptions import HTTPError, ReadTimeoutError
from .extraction_api import ImageDecodeError, classify_image, extract_poster, extract_text, provider_errors
from .models import EnrichExtraction
from .extract import _pick_image_el

logger = logging.getLogger("marathon_crawler")

PAGE_TEXT_LIMIT = 6000
MIN_PAGE_TEXT = 200
MAX_GIVEAWAYS = 10
FEE_MIN, FEE_MAX = 1_000, 2_000_000        # 참가비 상식 범위 (원)
COURSE_IMG_KEYWORDS = ("코스", "course", "map", "지도")
ICON_MIN_SIDE = 80                          # 렌더 크기가 이보다 작으면 아이콘으로 보고 배제
MAX_COURSE_MAPS = 20                       # 한 번에 검토할 수 있는 코스도 수

_SYSTEM = (
    "너는 대회 공식 페이지에서 누락된 정보를 찾아 채우는 추출기다.\n"
    "규칙:\n"
    "- 요청받은 필드만 채운다. 페이지에서 확인할 수 없는 필드는 null.\n"
    "- distances의 name은 페이지 원문 표기 그대로(수정 없이) 인용한다 (예: '10km', '하프', '풀코스').\n"
    "  대회 참가 종목만 넣는다 — 사전행사·자원봉사·응원단 등은 제외.\n"
    "- fee는 해당 종목의 참가비를 원 단위 정수로. 페이지에 없으면 null.\n"
    "- giveaways는 참가자 전원 또는 완주자에게 지급하는 구체적인 물품명만 (예: 완주메달, 완주서예작품). "
    "페이지 원문 표기 그대로. 배번·기록칩, 생수·간식·보급품, 셔틀 등 편의 제공, "
    "추첨 경품과 순위 시상품은 제외. '기념품' 같은 항목명은 쓰지 않는다.\n"
    "- 추측하지 마라. 확신이 없으면 null."
)


def _api(path: str) -> str:
    return f"{config.API_BASE.rstrip('/')}{path}"


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {config.ADMIN_SECRET}"}


def fetch_targets(limit: int | None = None, race_ids=None) -> list[dict]:
    params = {"version": 2, "schedule": 1}
    if race_ids:
        params["ids"] = ",".join(map(str, race_ids))
    if limit:
        params["limit"] = limit
    resp = requests.get(_api("/api/v1/admin/races/enrich-targets/"),
                        headers=_headers(), params=params, timeout=30)
    resp.raise_for_status()
    targets = resp.json()["targets"]
    logger.info("보강 대상 %d건 조회", len(targets))
    return targets


# ── 검증 헬퍼 — LLM 출력 불신 원칙 ──
_WS = re.compile(r"\s+")


def _in_page(value: str, page_text: str) -> bool:
    """추출 문자열이 페이지 원문에 실존하는지 — 환각 기각 안전망."""
    v = _WS.sub(" ", value).strip()
    return len(v) >= 2 and v in _WS.sub(" ", page_text)


def _parse_fee(value) -> int | None:
    """'30,000', '30000원', '3만원', 30000 → 원 단위 정수. 실패 시 None."""
    if isinstance(value, (int, float)):
        return int(value) if value > 0 else None
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().replace(",", "")
    man = re.search(r"(\d+(?:\.\d+)?)\s*만", s)
    if man:
        total = float(man.group(1)) * 10000
        cheon = re.search(r"만\s*(\d+)\s*천", s)
        if cheon:
            total += float(cheon.group(1)) * 1000
        return int(total) if total > 0 else None
    num = re.search(r"(\d+)", s)
    return int(num.group(1)) if num else None


def _fee_ok(fee: int | None) -> bool:
    return fee is not None and FEE_MIN <= fee <= FEE_MAX


_DIST_KEYWORDS = ("하프", "풀", "울트라", "릴레이", "올림픽", "스프린트", "듀애슬론", "아쿠아슬론")


def _looks_like_distance(name: str) -> bool:
    """'10km', '5K', '1,800m', '하프', '올림픽코스' 같은 종목 표기인지 형식 검증."""
    if re.search(r"\d+(?:[.,]\d+)?\s*(?:km|k|m)(?:\b|코스)", name, re.IGNORECASE):
        return True
    return name.casefold() in {"full", "half"} or any(k in name for k in _DIST_KEYWORDS)


def _validate_distances(items: list | None, page_text: str | None) -> list[dict]:
    """이름 형식 + (텍스트 추출이면) 원문 실존 + 참가비 범위 검증 통과분만.

    items: DistanceFee(pydantic) 또는 {'name', 'fee'} dict 의 리스트.
    page_text=None 이면 원문 실존 검증 생략 (vision 결과 — 이미지 텍스트는 본문에 없다).
    """
    if not items:
        return []
    out, seen = [], set()
    for it in items[:20]:
        if isinstance(it, dict):
            name, fee = str(it.get("name") or ""), it.get("fee")
        else:
            name, fee = it.name, it.fee
        name = name.strip()
        if not (2 <= len(name) <= 30) or name in seen:
            continue
        if not _looks_like_distance(name):
            continue
        if page_text is not None and not _in_page(name, page_text):
            continue
        seen.add(name)
        entry: dict = {"name": name}
        fee = _parse_fee(fee)
        if _fee_ok(fee):
            entry["fee"] = fee
        out.append(entry)
    return out


def _validate_giveaways(items: list[str] | None, page_text: str | None) -> list[str]:
    if not items:
        return []
    out, seen = [], set()
    for it in items[:MAX_GIVEAWAYS]:
        v = str(it).strip()
        if not guides.participant_gift(v) or v in seen:
            continue
        if page_text is not None and not _in_page(v, page_text):
            continue
        seen.add(v)
        out.append(v)
    return out


# ── 페이지 읽기 (Playwright) ──
def _documents(page):
    yield page
    if isinstance(page, Page):
        for frame in page.frames[:10]:
            if frame != page.main_frame and (frame.url == "about:srcdoc" or _related_page(page.url, frame.url)):
                yield frame


def _document_text(page):
    # On old framesets there is no <body>. Do not wait 30s for a missing selector.
    for doc in _documents(page):
        try:
            value = doc.inner_text("body, frameset")
            if isinstance(page, Page):
                # innerText on body omits open shadow trees. Read only their
                # rendered content, keeping separate schedule and venue blocks.
                parts = doc.evaluate("""() => Array.from(document.querySelectorAll('*'))
                    .filter(e => e.shadowRoot).slice(0, 40)
                    .flatMap(e => Array.from(e.shadowRoot.children))
                    .filter(c => c.getClientRects().length)
                    .map(c => {
                        const nodes = document.createTreeWalker(c, NodeFilter.SHOW_TEXT);
                        const lines = [];
                        while (nodes.nextNode() && lines.length < 800) {
                            const n = nodes.currentNode, parent = n.parentElement;
                            if (!n.data.trim() || !parent?.getClientRects().length ||
                                    getComputedStyle(parent).visibility === 'hidden') continue;
                            lines.push(n.data.trim());
                        }
                        return lines.join(' ').slice(0, 6000);
                    }).filter(Boolean)""")
                if parts:
                    value = "\n".join([*parts, value])
            if isinstance(value, str) and value.strip():
                return value
        except PlaywrightError:
            continue
    return ""


def _page_text(page: Page) -> str:
    try:
        return _WS.sub(" ", _document_text(page)).strip()[:PAGE_TEXT_LIMIT]
    except Exception:
        return ""


_COLLECT_IMGS_JS = """els => els.map(e => {
    const r = e.getBoundingClientRect();
    const vector = e.localName === 'svg';
    const label = vector ? (e.getAttribute('aria-label') || e.querySelector(':scope > title')?.textContent)
                         : (e.alt || e.title);
    const block = e.closest('figure,li,td,section,article') || e.parentElement;
    const card = e.closest('figure,article,li,td,a[href],.card');
    let caption = card?.querySelector('h1,h2,h3,h4,figcaption')?.innerText || card?.innerText || '';
    // In table layouts a nested notice has its own cells. It is not the
    // caption of the image next to the table, even on a shared kit page.
    if (card?.localName === 'td' && card.querySelector('table')) {
        const nodes = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
        caption = '';
        while (caption.length < 160 && nodes.nextNode()) {
            const n = nodes.currentNode;
            if (n.data.trim() && n.parentElement.closest('td') === card && n.parentElement.getClientRects().length)
                caption += ' ' + n.data.trim();
        }
    }
    return {
        label,
        card: caption.slice(0,160),
        context: [block?.previousElementSibling?.innerText?.slice(-60),
                  block?.innerText?.slice(0, 120)].filter(Boolean).join(' '),
        meta: [label, e.getAttribute('src'), e.getAttribute('class')]
            .filter(Boolean).join(' ').toLowerCase(),
        visible: r.width > 0 && r.height > 0 &&
            e.checkVisibility({opacityProperty:true, visibilityProperty:true}),
        oversize: e.naturalWidth * e.naturalHeight > 64000000,
        src: (() => {
            if (vector) return '';
            const lazy = e.dataset.src || e.dataset.original || e.dataset.lazySrc;
            // Chromium shares currentSrc across SVG fragment views of one response.
            // Retain the element's own fragment without overriding a responsive source.
            const own = !e.srcset && !e.closest('picture') && e.src &&
                e.src.split('#')[0] === e.currentSrc.split('#')[0];
            const src = lazy || (own && e.src) || e.currentSrc || e.getAttribute('src');
            try { return src ? new URL(src, e.baseURI).href : ''; } catch { return ''; }
        })(),
        w: r.width || e.naturalWidth, h: r.height || e.naturalHeight,
    };
})"""


def _course_image_urls(page: Page, race: dict | None = None) -> list[str]:
    """alt/src/class에 코스 키워드가 있는 이미지의 절대 URL (아이콘 크기 배제).

    이미지마다 왕복하면(query_selector_all + get_attribute + bounding_box) meta
    refresh/JS 리다이렉트가 걸린 페이지에서 순회 도중 페이지가 넘어가
    'Execution context was destroyed' 로 터진다. _candidate_links 와 같이 JS
    한 번으로 모아서 그 창을 없앤다 (왕복이 3N→1 로 줄어 속도도 붙는다).
    """
    try:
        found = page.eval_on_selector_all("img", _COLLECT_IMGS_JS)
    except Exception as exc:
        logger.info("  코스 이미지 스캔 실패 — 건너뜀 (%s)", exc)
        return []
    urls: list[str] = []
    for img in found:
        if race and identity.image_card_conflicts(img, race):
            continue
        if not any(k in img["meta"] for k in COURSE_IMG_KEYWORDS):
            continue
        # 렌더 크기 0 은 비표시(display:none 등) — 기존 bounding_box() None 과 같이 통과시킨다
        if img["w"] and img["h"] and min(img["w"], img["h"]) < ICON_MIN_SIDE:
            continue
        src = img["src"]
        if not src or src.startswith("data:"):
            continue
        absolute = urljoin(page.url, src)
        if absolute.startswith(("http://", "https://")) and absolute not in urls:
            urls.append(absolute)
    return urls[:5]


# ── 코스 지도: 다운로드 → admin 업로드 API (외부 URL 저장 금지, 로컬 경로 관리) ──
IMG_MIN_BYTES = 5_000            # 이보다 작으면 아이콘/트래킹 픽셀로 보고 버림
IMG_MAX_BYTES = 15_000_000       # nginx/adapter body limit(20MB) 이내
_EXT_BY_MIME = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif", "image/webp": ".webp"}


def _download_image(url: str, referer: str) -> tuple[str, bytes, str] | None:
    """이미지 다운로드 → (파일명, 바이트, MIME). 이미지가 아니거나 크기 부적합이면 None."""
    for attempt in range(2):
        try:
            resp = read_public(url, limit=IMG_MAX_BYTES, headers={
                "User-Agent": "Mozilla/5.0 (compatible; EnduroHubBot/1.0)",
                "Referer": requests.Request("GET", referer).prepare().url,
            })
            return _image_file(resp.headers.get("Content-Type") or "", resp.content)
        except (ValueError, OSError, HTTPError, requests.RequestException) as exc:
            transient = (isinstance(exc, (TimeoutError, ConnectionResetError, requests.Timeout, ReadTimeoutError))
                         or str(exc) in {"HTTP 502", "HTTP 503", "HTTP 504"})
            if attempt or not transient:
                logger.info("이미지 요청 실패 (%s)", type(exc).__name__)
                break
            time.sleep(.2)
    return None


def _image_file(content_type, content):
    mime = content_type.split(";")[0].strip().lower()
    ext = _EXT_BY_MIME.get(mime)
    if not ext or not (IMG_MIN_BYTES <= len(content) <= IMG_MAX_BYTES):
        return None
    return f"course{ext}", content, mime


def _watch_images(page):
    """Keep references only to this page's already loaded public image responses."""
    if hasattr(page, "_race_images"):
        page._race_images.clear()
        return
    images = page._race_images = {}

    def seen(response):
        if (len(images) < 150 and response.status == 200 and response.request.method == "GET"
                and response.request.resource_type == "image" and response.url.startswith(("https://", "http://"))):
            images[urldefrag(response.url).url] = response

    page.on("response", seen)


def _page_image(page, url):
    downloaded = _download_image(url, page.url)
    if downloaded:
        return downloaded
    # Reuse only bytes that Chromium actually received. Do not make a second
    # request with cookies or relax the public downloader's port/address policy.
    response = getattr(page, "_race_images", {}).get(urldefrag(url).url)
    if not response:
        return None
    try:
        headers = response.headers
        content_type = headers.get("content-type", "")
        size = int(headers.get("content-length", "0"))
        if (content_type.split(";")[0].strip().lower() not in _EXT_BY_MIME
                or headers.get("content-encoding", "identity") != "identity"
                or not IMG_MIN_BYTES <= size <= IMG_MAX_BYTES):
            return None
        data = response.body()
        return _image_file(content_type, data) if len(data) == size else None
    except (ValueError, PlaywrightError):
        return None


def _below_image_minimum(page, url):
    """A loaded decorative image rejected for size is not a read failure."""
    response = getattr(page, "_race_images", {}).get(urldefrag(url).url)
    if not response:
        return False
    try:
        headers = response.headers
        return (
            headers.get("content-type", "").split(";")[0].lower() in _EXT_BY_MIME
            and headers.get("content-encoding", "identity") == "identity"
            and 0 < int(headers.get("content-length", "0")) < IMG_MIN_BYTES
        )
    except (ValueError, PlaywrightError):
        return False


def _image_files(kind, downloads):
    return [("images", (f"{kind}_{i}{name[name.rfind('.'):]}", data, mime))
            for i, (name, data, mime) in enumerate(downloads)]


def _incomplete_courses(race):
    failures = {"IMAGE_DOWNLOAD_FAILED", "IMAGE_DECODE_FAILED", "IMAGE_MODEL_FAILED", "PENDING_REVIEW",
                "NOT_ANNOUNCED", "NAVIGATION_LIMIT", "PAGE_LOAD_FAILED"}
    reasons = [race.get("_report", {}).get("course_images")]
    reasons.extend(item["result"] for item in race.get("_media", []) if item.get("field") == "course_images")
    return next((reason for reason in reasons if reason in failures), None)


def _review_course_maps(race, proof, downloads):
    data = {"token": race["courseRefresh"], "identity": proof["identity"], "detailUrl": proof["detailUrl"]}
    if race.get("courseLinks"):
        # Only the crawler can fetch public URLs. The API compares stored originals locally.
        data["linkDigests"] = []
        for url in race["courseLinks"]:
            previous = _download_image(url, race["officialUrl"])
            if not previous:
                return "IMAGE_DOWNLOAD_FAILED"
            data["linkDigests"].append(hashlib.sha256(previous[1]).hexdigest())
    response = requests.post(
        _api(f"/api/v1/admin/races/{race['slug']}/course-refresh/"), headers=_headers(),
        data=data, files=_image_files("course", downloads), timeout=120,
    )
    response.raise_for_status()
    return "PENDING_REVIEW" if response.json()["review"] else "UNCHANGED"


def _upload_course_images(slug: str, downloads: list[tuple[str, bytes, str]],
                          kind: str = "course", proof: dict | None = None) -> None:
    headers, form = _headers(), {"kind": kind}
    if proof:
        headers["X-EnduroHub-Enrich"] = "2"
        form.update(identity=proof["identity"], detailUrl=proof["detailUrl"])
    resp = requests.post(_api(f"/api/v1/admin/races/{slug}/images/"),
                         headers=headers, data=form,
                         files=_image_files(kind, downloads), timeout=120)
    resp.raise_for_status()


# ── vision 폴백 — 포스터/요강 이미지에서 읽기 ──
_VISION_FIELDS = {
    "distances": "참가 종목(거리) 목록 — 쉼표로 구분 (예: 5km, 10km, 하프)",
    "fee": "참가비 — '종목 금액' 형태로 쉼표 구분 (예: 10km 30000원, 하프 40000원)",
    "giveaways": "참가자 전원 또는 완주자에게 지급되는 구체적인 기념품명만 쉼표로 구분. "
                 "배번·생수·간식·추첨 경품·순위 시상품은 제외",
}


def _vision_fallback(page: Page, field: str, cache: dict) -> str | None:
    """페이지에서 가장 '대회 안내/포스터'다운 이미지를 골라 vision으로 필드를 읽는다."""
    try:
        el = _pick_image_el(page, "img")          # 이미지별 DOM 왕복 — 네비게이션 중이면 터진다
        if el is None:
            return None
        src, label, width, height = el.evaluate(
            "e => [e.currentSrc || e.src, e.alt || '', e.naturalWidth, e.naturalHeight]"
        )
        if min(width, height) < ICON_MIN_SIDE or max(width, height) < 320:
            return None
        if _SITE_ART.search(urlparse(src).path.rsplit("/", 1)[-1]):
            return None
        if not re.search(r"요강|대회\s*안내|참가비|포스터", label):
            if re.search(r"코스\s*(?:도|이미지|지도)|오시는\s*길|주차장|시상|로고", label):
                return None
            if field != "giveaways" and re.search(r"기념품|기념티|사은품|완주\s*메달", label):
                return None
        img = el.screenshot()
    except Exception:
        return None
    h = f"{hashlib.sha256(img).hexdigest()}:{field}"
    if h not in cache:
        try:
            cache[h] = extract_poster(img, _VISION_FIELDS[field])
        except Exception as exc:
            logger.warning("  포스터 판독 실패 (%s): %s", field, exc)
            return None
    return cache[h]


def _parse_vision_distances(raw: str) -> list[dict]:
    items = [{"name": p.strip()} for p in re.split(r"[,/·]", raw) if p.strip()]
    return _validate_distances(items, None)


def _course_key(name: str) -> str:
    value = "".join(name.lower().split())
    if value in {"half", "halfmarathon", "하프", "하프코스", "하프마라톤"}:
        return "21.0975km"
    if value in {"풀", "풀코스", "풀마라톤", "full", "fullcourse"}:
        return "42.195km"
    return re.sub(r"^(\d+(?:\.\d+)?)km?(?:코스|건강달리기|마라톤)?$", r"\1km", value)


def _merge_fees(existing: list[dict], by_name: dict[str, int]) -> bool:
    changed = False
    keys = [_course_key(d.get("name") or "") for d in existing]
    for row, key in zip(existing, keys):
        if key and key in by_name and keys.count(key) == 1 and row.get("fee") is None:
            row["fee"] = by_name[key]
            changed = True
    return changed


def _parse_vision_fees(raw: str, existing: list[dict]) -> bool:
    """'10km 30000원, 하프 40000원' → 기존 distances 항목에 fee 병합. 채웠으면 True."""
    fee_by_name: dict[str, int] = {}
    for part in re.split(r"[,/·]", re.sub(r"(?<=\d),(?=\d{3}\b|\d{3}원)", "", raw)):
        m = re.match(r"(.+?)\s*([\d,]+)\s*원?\s*$", part.strip())
        if not m:
            continue
        fee = _parse_fee(m.group(2))
        if _fee_ok(fee):
            fee_by_name[_course_key(m.group(1))] = fee
    return _merge_fees(existing, fee_by_name)


# ── 하위 페이지 탐색 — 요강/코스 안내는 대부분 랜딩이 아닌 하위 페이지에 있다 ──
MAX_SUBPAGES = 15
NAVIGATION_SECONDS = 120
LINK_KEYWORDS_ANY = ("요강", "대회안내", "대회정보", "모집", "개요", "참가안내")   # 필드 무관 요강류
LINK_KEYWORDS_BY_FIELD = {
    "distances": ("종목", "참가", "코스"),
    "fee": ("참가비", "접수", "신청", "엔트리", "요금", "apply", "fees", "register"),
    "giveaways": ("기념품", "사은품", "시상"),
    "course_images": ("코스", "course", "지도", "맵", "map"),
    "giveaway_images": ("기념품", "기념티", "사은품", "완주품", "souvenir", "giveaway", "merchandise"),
}


def _same_site(href: str, base_url: str) -> bool:
    def host(url):
        return (urlparse(url).hostname or "").removeprefix("www.").encode("idna")
    try:
        return bool(host(href) and host(href) == host(base_url))
    except (UnicodeError, ValueError):
        return False


def _compact(text: str) -> str:
    return re.sub(r"[\W_]", "", text.casefold())


def _title_key(race: dict) -> str:
    return _compact(re.sub(r"\b20\d{2}년?", "", race["title"]))


# Some organizer menus dispatch javascript:link('...') through a switch. Read
# only literal local page routes, without invoking a handler or following forms.
_COLLECT_LINKS_JS = r"""els => {
    const routes = new Map();
    const handler = Object.getOwnPropertyDescriptor(window, 'link')?.value;
    if (typeof handler === 'function') {
        const source = Function.prototype.toString.call(handler);
        const route = /case\s+["'](\w+)["']\s*:\s*url\s*=\s*["'](\/home\/[\w/-]+\/pageView\.ubs)["']\s*;\s*break\b/g;
        for (const [, key, path] of source.matchAll(route)) routes.set(key, path);
    }
    return els.map(e => {
        const menu = /^javascript:link\(['"](\w+)['"]\);?$/.exec(e.getAttribute('href'));
        const path = menu && routes.get(menu[1]);
        const action = e.getAttribute('onclick') || e.getAttribute('href') || '';
        const route = /^(?:javascript:)?(?:window\.)?location\.href\s*=\s*['"]((?:\.\/)?(?:main\.php)?\?link=(?:document|csno|docview)&[\w=&.#-]+)['"];?$/.exec(action.trim());
        const href = route ? new URL(route[1], document.baseURI).href :
                     path ? new URL(path, location.origin).href : e.href;
        const card = route && route[1].includes('link=csno&') ? e.parentElement?.innerText : '';
        const sections = [];
        for (let li=e.closest('li'); li && sections.length < 5; li=li.parentElement?.closest('li')) {
            const heading = li.querySelector(':scope > a');
            if (heading && li.querySelector('ul')) sections.push(heading.textContent.trim().slice(0, 65));
        }
        return {text: (e.innerText || e.alt || '').trim().slice(0, 150), sections,
                href, card: (card || '').slice(0, 350)};
    });
}"""


def _candidate_links(page: Page, remaining: set[str], base_url: str, race: dict,
                     *, specific: bool = False, cards: dict | None = None, labels=None) -> list[str]:
    """링크 텍스트/href를 키워드 스코어링해 방문할 하위 페이지 URL을 고른다."""
    try:
        links = []
        for doc in _documents(page):
            links.extend(doc.eval_on_selector_all("a[href], area[href], [onclick*='location.href']", _COLLECT_LINKS_JS))
        if isinstance(page, Page):
            links += expanded_links(page)
        links = series_links(links, race["title"])
    except Exception:
        return []
    field_keywords = {k for f in remaining for k in LINK_KEYWORDS_BY_FIELD.get(f, ())}
    if cards is not None and not specific:
        # First establish the edition. Course, application and product links
        # are scoped to that guide after a match.
        field_keywords.clear()
    scored: dict[str, int] = {}
    key = _title_key(race)
    for link in links:
        href = urldefrag(link.get("href") or "").url
        if (not href.startswith(("http://", "https://"))
                or href.rstrip("/") == urldefrag(page.url).url.rstrip("/")
                or not _related_page(base_url, href)):
            continue
        label = link.get("text", "")
        years = re.findall(r"(?<!\d)20\d{2}(?!\d)", label)
        if years and race["raceDate"][:4] not in years:
            continue
        meta = f"{label.replace(' ', '')} {href}".lower()
        kit = (specific and "giveaway_images" in remaining and organizer_media.kit_page(label)
               and not re.search("신청|조회|수정|교환|배송|환불", label))
        if specific and not kit and not any(k in meta for k in field_keywords):
            continue
        if specific and remaining == {"fee"}:
            label_key = _compact(label)
            params = parse_qs(urlparse(href).query)
            if "eapp" in params.get("einc", []) or "appb_group" in params.get("bo_table", []):
                continue
            if re.search(r"환불|확인|수정|조회|변경|취소|회원|차량|숙박|셔틀|자원봉사|신청하기|바로가기|"
                         r"(?:단체(?:대항전)?|개인|커플|가족|패밀리)(?:참가)?(?:신청|접수)", label_key):
                continue
            if re.search(r"(?:refund|search|mypage|login|agree|check|modify|lookup|individual|personal|group|/my\b|/user\b)", urlparse(href).path, re.I):
                continue
            if not re.search(r"참가비|접수비|신청안내|접수안내|참가안내|참가신청$|참가접수$|entryfee|fees|applicationguide", label_key):
                continue
        score = (3 * sum(1 for k in LINK_KEYWORDS_ANY if k in meta)
                 + 2 * sum(1 for k in field_keywords if k in meta))
        if kit:
            score += 2
        if specific and remaining == {"fee"} and re.search("안내|비용|참가비|접수비", label):
            score += 10
        if not specific and link.get("card"):
            dates = list(identity.DATE_LABEL.finditer(link["card"]))
            if len(dates) != 1 or not re.match(_event_date_pattern(race), link["card"][dates[0].end():]):
                continue
            score += 90
        if not specific and label.replace(" ", "") in {"대회일정", "런텐대회"}:
            if urlparse(href).query and urlparse(href).path == "/race":
                continue
            score += 2
        if not specific:
            normalized = _compact(label)
            if (cards is not None and parse_qs(urlparse(href).query).get("link") == ["event"]
                    and label.startswith("[" + race["raceDate"] + "]") and "csno=" in href):
                cards[href] = label
                score += 32
            if (cards is not None and re.fullmatch(r"/competitions/[\w-]+", urlparse(href).path)
                    and identity.competition_match(label, race)):
                cards[href] = label
                score += 100
            if normalized == race["raceDate"][:4] + "race":
                score += 74
            elif (re.fullmatch(r"/\d+/?", urlparse(href).path) and re.fullmatch(r"\d+km?", normalized)
                  and any(_compact(a) == race["raceDate"][:4] + "race" for a in link.get("sections", []))):
                score += 70
            elif re.search(r"대회(?:운영)?(?:개요|요강)|모집요강|행사개요|대회소개|종목안내raceinformation", normalized):
                score += 65
            elif label in link.get("sections", []) and re.search(r"\b(?:TRAIL|RACE)$", label, re.I):
                score += 66
            elif normalized in {"대회안내", "대회정보", "대회안내information"}:
                score += 45
            if key and key in normalized:
                # Prefer a calendar entry. Articles mentioning the race name
                # are not substitutes for the guide (e.g. a vendor selection).
                if registration_notices.cancelled(label):
                    score += 100
                elif normalized == key:
                    score += 60
                elif not re.search(r"/(?:board|bbs|notice|community)/|[?&](?:wr_id|wno)=", href, re.I):
                    score += 35
            if not label and re.search(r"/run/\d+\.asp\?", href, re.I) and parse_qs(urlparse(href).query).get("wma"):
                score += 3
        if score > 0:
            if labels is not None and label:
                labels[href] = label
            scored[href] = max(scored.get(href, 0), score)
    ranked = sorted(scored.items(), key=lambda t: t[1], reverse=True)
    return [href for href, _ in ranked[:MAX_SUBPAGES]]


def _goto(page: Page, url: str, slug: str) -> int:
    """robust 페이지 로드 — networkidle 은 분석 스크립트/롱폴링 사이트에서 무한 대기하므로
    domcontentloaded 후 짧게 정착 대기, 타임아웃돼도 로드된 만큼으로 진행.

    meta refresh/JS 리다이렉트가 걸린 사이트는 goto 자체가 'interrupted by
    another navigation' 으로 터진다 — 이것도 로드된 만큼으로 진행한다
    (정말 아무것도 못 읽으면 자연히 unfilled 로 집계된다).
    """
    if isinstance(page, Page) and hasattr(page, "_race_budget"):
        budget = page._race_budget
        if time.monotonic() >= budget["until"] or budget["visits"] >= 1 + MAX_SUBPAGES:
            raise TimeoutError("대회 탐색 한도 초과")
        budget["visits"] += 1
        _watch_images(page)
        page._race_plain_denial = False
    previous = page.url
    response = None
    try:
        try:
            response = page.goto(url, wait_until="domcontentloaded", timeout=4000 if event_id(url) else 20_000)
        except PlaywrightError:
            if not (event_id(url) and url.startswith("http://")):
                raise
            target = "https://" + url[7:]
            # Chromium may commit its HTTP error document after the HTTPS retry
            # has started. Only accept completion of the exact requested event.
            try:
                response = page.goto(target, wait_until="domcontentloaded", timeout=12_000)
            except PlaywrightError:
                page.wait_for_url(target, wait_until="domcontentloaded", timeout=4000)
        if isinstance(response and response.status, int) and response.status >= 400:
            if isinstance(page, Page) and response.status == 403:
                page._race_plain_denial = (
                    plain_denial(response.headers, _page_text(page))
                    and not page.locator("form, input, button, iframe, frame, object, script, [data-sitekey]").count()
                )
            return response.status
        page.wait_for_load_state("load", timeout=10_000)
    except PlaywrightTimeout:
        logger.info("  [%s] 페이지 로드 타임아웃 — 부분 로드로 진행 (%s)", slug, url)
    except PlaywrightError as exc:
        logger.info("  [%s] 페이지 로드 중단 — 부분 로드로 진행 (%s: %s)", slug, url, exc)
    if response is None and (previous == page.url or not page.url.startswith(("http://", "https://"))):
        return 0
    status = response.status if response and isinstance(response.status, int) else 200
    try:
        if event_id(url):
            page.locator('img[alt*="대회"], h1:not(:empty)').first.wait_for(state="attached", timeout=2000)
            return status
        if isinstance(page, Page):
            page.wait_for_function("document.body && (document.body.innerText.trim().length>3 || document.images.length>0)",
                                   timeout=1800)
            if page.locator(".js-custom-widget-container").count():
                page.wait_for_function("""Array.from(document.querySelectorAll('.js-custom-widget-container'))
                    .some(e=>e.shadowRoot?.textContent.trim())""", timeout=2500)
            page.evaluate("""() => {
              for (const i of Array.from(document.images).slice(0,40)) {
                if (i.loading === 'lazy') i.loading = 'eager';
              }
            }""")
            page.wait_for_timeout(250)
        else:
            page.wait_for_timeout(1500)
    except PlaywrightError:
        pass
    return status


def _visit(page, url, race, state):
    if state.get("limited"):
        return False
    reason = "PAGE_LOAD_FAILED"
    try:
        status = _goto(page, url, race["slug"])
    except TimeoutError:
        status, reason = 0, "NAVIGATION_LIMIT"
        state["limited"] = True
        for field in race["missing"]:
            if field not in state["payload"] and field.removesuffix("_images") not in state["downloads"]:
                state["report"].setdefault(field, reason)
    state["status"] = status
    if status == 0 or isinstance(status, int) and status >= 400:
        if status and isinstance(page, Page) and _related_page(url, page.url):
            # Some organizers return a rendered SPA under a 404. Count text only
            # for diagnostics. Never use a failed response as evidence.
            _attempt(page, race, state, reason, _page_text(page))
        elif len(race["_trace"]) < 32:
            race["_trace"].append({"url": url, "status": status, "reason": reason, "length": 0})
        return False
    return True


def _attempt(page, race, state, reason, text, *, evidence="", links=0):
    """Bound traces and avoid copying full pages, contacts and volatile link data."""
    trace = race["_trace"]
    if len(trace) >= 32:
        return
    entry = {"url": urldefrag(page.url).url, "status": state.get("status") or 200,
             "reason": reason, "length": len(text), "links": links, "frames": 0}
    if isinstance(page, Page):
        entry["frames"] = sum(1 for _ in _documents(page)) - 1
    if evidence:
        entry["evidence"] = evidence[:280]
    trace.append(entry)


def _loaded_svg_urls(page):
    """An <img> keeps its original URL after redirects. Only trust the final image response."""
    urls = set()
    for url, response in getattr(page, "_race_images", {}).items():
        if response.headers.get("content-type", "").partition(";")[0].strip().lower() != "image/svg+xml":
            continue
        urls.add(url)
        request = response.request
        for _ in range(5):
            request = request.redirected_from
            if not request:
                break
            urls.add(urldefrag(request.url).url)
    return urls


def image_candidates(page):
    """Keep source-document URL resolution even for srcdoc and external styles."""
    if not isinstance(page, Page):
        return page.eval_on_selector_all("img", _COLLECT_IMGS_JS)
    found = []
    svg_urls = _loaded_svg_urls(page)
    for frame in page.frames[:10]:
        if frame != page.main_frame and frame.url != "about:srcdoc" and not _related_page(page.url, frame.url):
            continue
        try:
            images = frame.eval_on_selector_all("img", _COLLECT_IMGS_JS)
            for idx, img in enumerate(images):
                src = img["src"]
                if src.partition("#")[0] in svg_urls:
                    if not img["visible"]:
                        continue
                    img["svg"] = frame.locator("img").nth(idx)
                    found.append(img)
                    continue
                if not src.startswith(("blob:", "data:image/")) and not img.get("oversize"):
                    found.append(img)
                    continue
                if min(img["w"], img["h"]) < ICON_MIN_SIDE or img["w"] * img["h"] > 12000000:
                    continue
                el = frame.locator("img").nth(idx)
                try:
                    el.evaluate("img=>img.decode()", timeout=3200)
                    content = el.screenshot(timeout=3500, animations="disabled")
                except PlaywrightError:
                    continue
                img.update(src="inline:" + hashlib.sha256(content).hexdigest(), inline=content)
                found.append(img)
            found.extend(frame.evaluate(r"""() => {
              const result=[];
              for (const el of document.querySelectorAll("body *")) {
                if (result.length>=40) break;
                const {width:w,height:h}=el.getBoundingClientRect();
                if (Math.min(w,h)<80) continue;
                const background=getComputedStyle(el).backgroundImage;
                const matches=background.matchAll(/url\(["']?(https?:[^"')]+)["']?\)/gi);
                for (const m of matches)
                    result.push({w,h,src:m[1],background:true,meta:(el.className||"")+" "+m[1],
                                 context:(el.innerText||"").slice(0,120)});
              }
              return result
            }"""))
            for el in frame.locator("canvas").all()[:4]:
                bounds = el.bounding_box(timeout=600)
                if not bounds or bounds["width"] * bounds["height"] > 12000000:
                    continue
                content = el.screenshot(timeout=1800)
                found.append(dict(w=bounds["width"], h=bounds["height"], inline=content,
                                  src="inline:"+hashlib.sha256(content).hexdigest(),
                                  meta=el.get_attribute("aria-label") or "canvas", context=""))
        except PlaywrightError:
            continue
    return found


# Shared page artwork can be larger than the actual route map.
_DECORATION = re.compile(
    r"^(?:cloud|background|decoration|ornament)(?:[-_]\w+)?\.svg$|"
    r"^(?:logo|sponsor(?:ed)?\d*\.|icon[_-]|app[_-]btn|sub[_-]hero|(?:20\d\d[-_])?sub[_-]?main\d*\.|main[_-]bg)|"
    r"^(?:20\d\d[-_])?top\.|[-_](?:headline|slogan[-_]background)\.", re.I,
)
_SITE_ART = re.compile(r"\.svg$|" + _DECORATION.pattern, re.I)
_BACKGROUND_ART = re.compile(r"(?:^|[-_])(?:bg|back(?:ground)?)(?:[-_](?:dots?|pattern|\d+))*\.", re.I)


def _course_svg_png(element, url):
    """Read only rendered pixels. Never upload or send SVG markup to the model."""
    try:
        max_encoded = 4 * ((IMG_MAX_BYTES + 2) // 3)
        encoded = element.evaluate("""(img, [url, maxLength]) => {
            if (!img.checkVisibility({opacityProperty:true, visibilityProperty:true})) return;
            const r = img.getBoundingClientRect();
            const screenshot = Math.min(r.width, r.height) >= 80 && r.width * r.height <= 12000000;
            if (img.localName === 'svg') return screenshot ? 'screenshot' : null;
            // An unloaded data-src or a reordered carousel can still display another image.
            const own = !img.srcset && !img.closest('picture') && img.src &&
                img.src.split('#')[0] === img.currentSrc.split('#')[0];
            if ((own ? img.src : img.currentSrc) !== url) return;
            const w = img.naturalWidth, h = img.naturalHeight;
            if (!img.complete || Math.min(w,h) < 80 || w*h > 12000000) return;
            const canvas = document.createElement('canvas');
            canvas.width = w; canvas.height = h;
            canvas.getContext('2d').drawImage(img, 0, 0, w, h);
            try {
                const png = canvas.toDataURL('image/png').split(',')[1];
                return png?.length <= maxLength ? png : null;
            } catch (e) {
                // A CDN need not allow canvas export. Capture just its displayed element.
                if (e.name === 'SecurityError' && screenshot) return 'screenshot';
            }
        }""", [url, max_encoded], timeout=3200)
        if encoded == "screenshot":
            return _image_file("image/png", element.screenshot(animations="disabled", scale="css", timeout=3500))
        if encoded and len(encoded) <= max_encoded:
            data = base64.b64decode(encoded, validate=True)
            if data.startswith(b"\x89PNG\r\n\x1a\n"):
                return _image_file("image/png", data)
    except (PlaywrightError, ValueError):
        return None


def _embedded_course_maps(page):
    """Only explicitly labelled top-level SVGs, not icons elsewhere in a course section."""
    selector = "svg:not(svg svg):not([aria-hidden=true])"
    for doc in _documents(page):
        try:
            for index, item in enumerate(doc.eval_on_selector_all(selector, _COLLECT_IMGS_JS)):
                if not item["visible"] or organizer_media.image_field(item.get("label") or "") != "course_images":
                    continue
                item["src"] = f"{urldefrag(doc.url).url}#svg-{index}"
                item["svg"] = doc.locator(selector).nth(index)
                yield item
        except PlaywrightError:
            continue


# Only an image's own description can supply a kit clue. Surrounding menus
# often mention giveaways even for unrelated hero photos.
_KIT_IMAGE = re.compile(
    r"티\s*셔츠|재킷|자켓|완주\s*메달|(?<![a-z])(?:(?:t[-_ ]?)?shirt|jacket)(?![a-z])", re.I,
)


def _classify_images(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    fields = remaining.intersection({"course_images", "giveaway_images"})
    if not fields:
        return
    keywords = {k for field in fields for k in LINK_KEYWORDS_BY_FIELD[field]}
    ranked = []
    inline = {}
    svgs = {}
    items = image_candidates(page)
    if isinstance(page, Page) and "course_images" in fields:
        items.extend(_embedded_course_maps(page))
    for img in items:
        if not img["src"] or min(img["w"], img["h"]) < ICON_MIN_SIDE:
            continue
        if identity.image_card_conflicts(img, race):
            continue
        url = urljoin(page.url, img["src"])
        filename = urlparse(url).path.rsplit("/", 1)[-1]
        if (img.get("background") and _BACKGROUND_ART.search(filename)
                and not organizer_media.image_field(img["meta"])):
            continue
        role = organizer_media.image_field(img["meta"], state.get("section"))
        if "svg" in img:
            if "course_images" not in fields or role != "course_images" or _DECORATION.search(filename):
                continue
            svgs[url] = img["svg"]
        elif not img.get("inline") and _SITE_ART.search(filename):
            continue
        if re.search(r"추첨|순위\s*시상|시상품|경품|사이즈\s*(?:안내|표|가이드)", img["meta"]):
            continue
        # A shared "기념품 이미지" alt can also be used on raffle and snack cards.
        # Read just the individual card, never the entire section or a route's aid stations.
        if role != "course_images" and re.search(
            r"추첨|경품|순위\s*시상|시상품|간식|보급품|생수", f"{img.get('label', '')} {img.get('card', '')}",
        ):
            continue
        if content := img.get("inline"):
            inline[url] = ("preview.png", content, "image/png")
        elif not url.startswith(("http://", "https://")):
            continue
        context = f"{img['meta']} {img.get('context', '')}".strip()[:240]
        relevant = any(k in context.lower() for k in keywords)
        if event_id(page.url) and not relevant:
            continue
        if relevant or max(img["w"], img["h"]) >= 320:
            direct = any(k in img["meta"].lower() for k in keywords)
            if "giveaway_images" in fields and _KIT_IMAGE.search(img["meta"]):
                direct = True
            priority = 2 if direct else int(relevant)
            if re.search("주차장|오시는 길|찾아오는 길|추첨|시상", context):
                priority = 0
            ranked.append((priority, img["w"] * img["h"], url, context, role or ""))
    # Repeated cards share one slot. Keep the best context for each URL.
    candidates = {}
    refresh = race.get("courseRefresh") and "course_images" in fields
    for _, _, url, context, role in sorted(ranked, reverse=True):
        if len(candidates) >= 6 and not (refresh and role == "course_images"):
            continue
        candidates.setdefault(url, (context, role))
    seen = state.setdefault("seen", set())
    for url, (context, role) in candidates.items():
        field = role if role in fields else None
        if url in seen:
            continue
        if refresh and field == "course_images":
            if state.get("course_candidates", 0) >= MAX_COURSE_MAPS:
                state["report"]["course_images"] = "NAVIGATION_LIMIT"
                continue
            state["course_candidates"] = state.get("course_candidates", 0) + 1
        elif len(seen) >= 18:
            continue
        seen.add(url)
        image = _course_svg_png(svgs[url], url) if url in svgs else inline.get(url) or _page_image(page, url)
        if not image:
            if _below_image_minimum(page, url):
                continue
            organizer_media.observe(race, state, field, url, "download", "IMAGE_DOWNLOAD_FAILED")
            continue
        key = (race["identity"], organizer_media.VERSION, hashlib.sha256(image[1]).digest())
        hashes = state.setdefault("classified", set())
        if key in hashes:
            continue
        prompt = f"{race['title']}\n{race['raceDate']} {context}"
        digest = key[-1].hex()
        if prior := organizer_media.cached(race, field, digest):
            if prior == "COLLECTED":
                state["downloads"].setdefault("course", []).append(image)
            organizer_media.observe(race, state, field, url, "cache", prior, digest=digest)
            hashes.add(key)
            continue
        try:
            if key not in cache:
                cache[key] = classify_image(image[1], prompt, race["raceDate"])
            hashes.add(key)
        except ImageDecodeError:
            organizer_media.observe(race, state, field, url, "decode", "IMAGE_DECODE_FAILED", digest=digest)
            continue
        except Exception as exc:
            organizer_media.observe(race, state, field, url, "model", "IMAGE_MODEL_FAILED", digest=digest)
            logger.warning("이미지 분류 실패: %s", type(exc).__name__)
            continue
        kind = cache[key]
        if kind in ("course", "giveaway") and f"{kind}_images" in fields and (url not in svgs or kind == "course"):
            state["downloads"].setdefault(kind, []).append(image)
            organizer_media.observe(race, state, f"{kind}_images", url, "model", "COLLECTED", digest=digest)
        else:
            decision = {"placeholder": "NOT_ANNOUNCED", "unknown": "PENDING_REVIEW"}.get(kind, "IMAGE_REJECTED")
            organizer_media.observe(race, state, field, url, "model", decision, digest=digest)
    for kind in state["downloads"]:
        remaining.discard(f"{kind}_images")


def _fee_pairs(text: str) -> list[tuple[str, str]]:
    """Only pair a price with the course directly beside it in the entry fee section."""
    course = r"(?:\d+(?:\.\d+)?\s*km?|풀(?:코스|마라톤)?|하프(?:코스)?|full|half)"
    separator = r"\s*(?:코스|건강달리기|마라톤)?\s*(?:->|[:：-])?\s*\(?\s*"
    amount = r"(\d[\d,]*(?:\.\d+)?\s*만?)\s*원(?!\s*(?:[~～∼]|부터|이상))"
    # Some trail series publish codes rather than measured distances. Only
    # accept entries inside a labelled race table, preserving the official code.
    if header := re.search(r"종목\s*참가비\s*(?:출발|제한\s*시간)", text):
        section = re.split(r"※|시상|수상|할인|환불|유의\s*사항", text[header.end():][:1500])[0]
        codes = re.findall(
            r"(?<!\w)([A-Z]{2,10}\d{1,3}(?:\s+U\d{2})?)\s+KRW\s*([1-9]\d{0,2}(?:,\d{3}){1,2})(?![\d,])",
            section,
        )
        if codes:
            return codes
    grouped = rf"{course}(?:\s*[,·]\s*{course})+"
    # The same amount may explicitly cover several races. Do not zip an
    # independent list of distances and an independent list of prices.
    shared = re.findall(rf"참가비\s*[:：]?\s*{amount}\s*\(?\s*({grouped})\s*동일", text, re.I)
    if shared:
        return [(name, price) for price, labels in shared for name in re.findall(course, labels, re.I)]
    if personal := re.search(r"개인\s*참가안내\s*\d+개\s*종목", text):
        section = re.split(r"단체|할인|사은품|기념품|시상|환불", text[personal.end():][:200])[0]
        combo = re.search(rf"({grouped})\s+(\d{{1,3}}(?:,?\d{{3}})+)\s*원\s*(?=/\s*{course})", section, re.I)
        if combo:
            pairs = [(name, combo[2]) for name in re.findall(course, combo[1], re.I)]
            pairs.extend(re.findall(rf"/\s*({course}){separator}{amount}", section[combo.end():], re.I))
            return pairs
    matches = re.search(
        r"(?:참가|접수)\s*(?:비용|비|요금)|"
        rf"(?:참가\s*(?:부문|종목)|(?<!\S)종목)(?=\s*{course}{separator}(?:₩|{amount}))", text, re.I,
    )
    if not matches:
        return []
    prefix = re.split(r"[.。!?]\s+", text[max(0, matches.start()-32):matches.start()])[-1]
    if re.search("종목|부문", matches[0]) and re.search(
        r"할인|군민|지역주민|마[니이]아|매니아|단체", prefix + text[matches.end():matches.end()+200],
    ):
        return []
    section = re.split(r"환불|할인|시상|경품|참가자격|문의|입금계좌|지급물품|참가인원", text[matches.end():][:450])[0]
    pairs = re.findall(rf"(?<![\d.])({course}){separator}{amount}", section, re.I)
    pairs.extend(re.findall(r"(?<![\d.])(\d+(?:\.\d+)?\s*km?)\s*\(₩\s*(\d[\d,]+)\)", section, re.I))
    return pairs


def _fee_table(text: str) -> list[dict]:
    table: dict[str, dict] = {}
    for name, amount in _fee_pairs(text):
        fee, key = _parse_fee(amount), _course_key(name)
        if not _fee_ok(fee) or (key in table and table[key]["fee"] != fee):
            return []
        table[key] = {"name": name, "fee": fee}
    return list(table.values())[:20]


def _guide_courses(text: str, rows: list[dict]) -> list[dict]:
    """Recover an explicit list and check that amounts actually occur in the guide."""
    events = re.search(
        r"(?:참가\s*(?:부문|종목)|대회\s*종목)\s*[:：]\s*"
        r"((?:\d+(?:\.\d+)?\s*k(?:m)?(?:\s*[,/·]\s*|\s+|$))+)", text, re.I,
    )
    if events:
        names = re.findall(r"\d+(?:\.\d+)?\s*km?", events[1], re.I)
        if len(names) >= 2:
            supplied = {row["name"]: row for row in rows}
            rows = [supplied.get(n, {"name": n}) for n in dict.fromkeys(names)]
    course = r"(?:풀|하프|\d+(?:\.\d+)?\s*km?)\s*코스"
    named = re.search(rf"부문\s*[:：]?\s*({course}(?:\s*[,/·]\s*{course})+)", text, re.I)
    if named:
        # Use the same labels as the per-course gathering places, even when the model drops one.
        supplied = {_course_key(r["name"].removesuffix("코스")): r for r in rows}
        rows = [{**supplied.get(_course_key(n.removesuffix("코스")), {}), "name": n}
                for n in dict.fromkeys(re.findall(course, named[1], re.I))]
    cash = r"(\d[\d,]*(?:\.\d+)?\s*(?:만(?:\s*\d천)?)?)\s*원"
    # A card showing a starting price is not a fee table. Drop just this
    # quote, preserving any separately itemized course fees on the same page.
    text = re.sub(rf"(?:최저|최소)\s*{cash}|{cash}\s*(?:[~～∼]\s*(?:{cash})?|부터|이상)", " 미확정 ", text)
    base_prices = re.sub(r"[+＋]\s*" + cash, "", text)
    amounts = {_parse_fee(v) for v in re.findall(cash, base_prices)}
    common = re.findall(r"참가비\s*[:：]?\s*" + cash, text)
    for row in rows:
        if row.get("fee") not in amounts or len(amounts) > 1:
            row.pop("fee", None)
        if len(common) == 1 and len(amounts) == 1 and _fee_ok(fee := _parse_fee(common[0])):
            row["fee"] = fee
    by_name = {_course_key(row["name"]): row for row in rows}
    for rate in _fee_table(text):
        key = _course_key(rate["name"])
        if key not in by_name and "동일" in text:
            named_rows = [
                r for r in rows if _course_key(r["name"].split()[0]) == key
                and r["name"] in text and not re.search("단체|할인|학생|커플|마니아|패밀리", r["name"])
            ]
            if len(named_rows) == 1:
                named_rows[0]["fee"] = rate["fee"]
                continue
        if restriction := re.search(r"\s(U\d{2})$", rate["name"]):
            rate["feeOptions"] = [{"name": restriction[1], "price": rate.pop("fee"), "general": False}]
        by_name[key] = rate
    for tier in guides.participant_prices(text):
        # The model may have treated “5km(학생)” and “5km(일반)” as separate races.
        for key in list(by_name):
            base = re.sub(r"\(?(?:학생부?|일반인?|청소년)\)?$", "", key)
            if _course_key(base) == tier["name"]:
                del by_name[key]
        by_name[tier["name"]] = tier
    return list(by_name.values())[:20] or guides.team_prices(text)


def _guide_gifts(text: str, items: list[str]) -> list[str]:
    item = re.search(r"기념품(?:은|는|[:：])\s*([가-힣A-Za-z0-9 ]{2,30}?)입니다", text)
    if item and not re.search("미정|예정|준비|추첨|시상|없음", item[1]):
        items = [item[1].strip(), *items]
    # Recover explicitly enumerated gifts when the model returns no items.
    # A menu, sponsor logo, medal photo or an award list alone is insufficient.
    for label in re.finditer(r"지\s*급\s*(?:물품|품목|품)|(?:참가자\s*)?기념품(?:\s*안내)?|완주한\s*참가자에게", text):
        prefix = text[max(0, label.start()-22):label.start()]
        if re.search(r"추첨|시상|입상|경품|구매|단체|선착순|한정|종목별|공통\s*제외", prefix):
            continue
        section = re.split(r"시상|순위|참가비|후원|협찬|코스안내|참가자격|접수\s*일정", text[label.end():label.end()+85])[0]
        if re.search(r"추첨|경품|공모전|유료|유상|구매|판매|별도|한정|선택|제공하지|미지급|미제공|제외|미정|없음", section):
            continue
        if re.match(r"\s*[:：]\s*(?:완주\s*)?서예\s*작품(?:에|을|[.,\s]|$)", section):
            items = ["완주서예작품", *(v for v in items if _compact(v) != "서예작품")]
        if re.search(r"완주\s*메달", section):
            items = [*items, "완주메달"]
        if group := re.match(r"\s*\(([^()]{2,65})\)", section):
            items = [*items, *(part.strip() for part in re.split(r"[,·]", group[1])
                               if re.search(r"(?:세트|티셔츠|모자|양말|장갑)$", part.strip()))]
        if re.match(r"\s*기능성\s*티셔츠(?:\s|$)", section):
            items = [*items, "기능성 티셔츠"]
    return list(dict.fromkeys(
        v for v in items if guides.participant_gift(v)
        and not re.search(r"(?:추첨|시상|경품|입상자)[^.\-]{0,16}" + re.escape(v), text)
    ))[:MAX_GIVEAWAYS]


def _harvest(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    """현재 페이지에서 아직 못 채운 필드만 추출해 state 에 누적한다.

    state: {'payload': dict, 'downloads': list, 'existing': list}  (existing = fee 병합용 distances 사본)
    """
    body = _page_text(page)
    text = identity.course_section(race, body)
    extraction: EnrichExtraction | None = None
    if text and (race.get("identity") or len(text) >= MIN_PAGE_TEXT) and ({"distances", "fee", "giveaways"} & remaining):
        user = (
            f"대회명: {race['title']}\n종목(스포츠): {race['sportLabel']}\n"
            f"대회일: {race['raceDate']}\n채워야 할 누락 필드: {', '.join(sorted(remaining))}\n\n"
            f"--- 페이지 원문 ---\n{text}"
        )
        try:
            extraction = extract_text(_SYSTEM, user)
        except Exception as exc:
            logger.warning("  [%s] 본문 추출 실패: %s", race["slug"], exc)

    # 서버에서 기존 코스와 병합할 관측값
    if "distances" in remaining:
        distances = _validate_distances(extraction.distances if extraction else None, text)
        if race.get("identity"):
            distances = _guide_courses(text, distances)
        if not distances and text == body:                  # 페이지 전체에서 다른 회차를 읽지 않는다
            raw = _vision_fallback(page, "distances", cache)
            if raw:
                distances = _parse_vision_distances(raw)
        if distances:
            state["payload"]["distances"] = distances
            remaining.discard("distances")

    # fee (종목은 있는데 참가비가 전부 없음) — 기존 배열에 병합해서 통째로 보낸다
    if "fee" in remaining:
        existing = state["existing"]
        extracted = _validate_distances(extraction.distances if extraction else None, text)
        fee_by_name = {_course_key(e["name"]): e["fee"] for e in extracted if e.get("fee")}
        changed = _merge_fees(existing, fee_by_name)
        if not changed and text == body:
            raw = _vision_fallback(page, "fee", cache)
            if raw:
                changed = _parse_vision_fees(raw, existing)
        if changed:
            state["payload"]["distances"] = existing
            remaining.discard("fee")

    # giveaways
    if "giveaways" in remaining:
        giveaways = _validate_giveaways(extraction.giveaways if extraction else None, text)
        if race.get("identity"):
            giveaways = _guide_gifts(text, giveaways)
        if not giveaways:                                   # vision 폴백
            raw = _vision_fallback(page, "giveaways", cache)
            if raw:
                giveaways = _validate_giveaways([p.strip() for p in re.split(r"[,/·]", raw)], None)
        if giveaways:
            state["payload"]["giveaways"] = giveaways
            remaining.discard("giveaways")

    # 업로드는 dry_run 여부를 아는 호출자가 담당한다.
    if race.get("identity"):
        _classify_images(page, race, remaining, state, cache)
    elif "course_images" in remaining:
        for u in _course_image_urls(page, race):
            dl = _page_image(page, u)
            if dl and classify_image(dl[1], race["title"], race.get("raceDate")) == "course":
                state["downloads"].setdefault("course", []).append(dl)
        if state["downloads"]:
            remaining.discard("course_images")


# ── 대회 1건 처리 ──
def _event_date_pattern(race: dict) -> str:
    year, month, day = map(int, race["raceDate"].split("-"))
    return rf"(?<!\d){year}\s*[년./-]\s*0?{month}\s*[월./-]\s*0?{day}(?!\d)"


def _matches_event(text: str, race: dict) -> bool:
    """Require title, race day and venue on the same page, not just a menu match."""
    return identity.check(text, race)[0] == "MATCHED"


def _related_page(detail: str, child: str) -> bool:
    if event_id(detail) and event_id(child) != event_id(detail):
        return False
    if not _same_site(child, detail):
        return False
    path = re.match(r"^/(?:comp|competitions)/[^/]+", urlparse(detail).path)
    if path and not (urlparse(child).path + "/").startswith(path[0] + "/"):
        return False
    first, second = (parse_qs(urlparse(u).query, keep_blank_values=True) for u in (detail, child))
    for params in (first, second):
        for key in ("csno", "opp", "wma", "race_id", "event_id"):
            if key in params and (len(params[key]) != 1 or not params[key][0]):
                return False
    return all(first[k] == second[k] for k in first.keys() & second.keys()
               if k.lower() in {"id", "csno", "opp", "wma", "race", "raceid", "race_id", "event", "event_id", "year"})


def _poster_error(race, state, trace, url, failure=None):
    if failure is None:
        stage, reason = "download", "IMAGE_DOWNLOAD_FAILED"
    elif isinstance(failure, RuntimeError):
        stage, reason = "model", "IMAGE_MODEL_FAILED"
    else:
        stage, reason = "decode", "IMAGE_DECODE_FAILED"
    trace["reason"] = reason
    organizer_media.observe(race, state, "artwork", url, stage, reason)


def _poster_schedule(page, race, remaining, state, cache, images):
    """Validate each distance against an actual start day, not merely the event interval."""
    panels = []
    trace = race["_trace"][-1]
    for img in images[:3]:
        photo = _page_image(page, img["src"])
        if not photo:
            _poster_error(race, state, trace, img["src"])
            return False
        panels.append(photo[1])
    trace["posters"] = len(panels)
    try:
        result = guides.timetable(panels, cache)
    except (ValueError, RuntimeError, OSError) as exc:
        _poster_error(race, state, trace, images[0]["src"], exc)
        return False
    day = race["raceDate"]
    if (not result.first_day or not result.last_day or not result.first_day <= day <= result.last_day
            or not result.title or not result.venue or not identity.title_matches(result.title, race)):
        trace["reason"] = "POSTER_UNCONFIRMED"
        return False
    starts = [(guides.distance(s.distance), s.time) for s in result.starts if s.date == day
              and re.fullmatch(r"\d+(?:\.\d+)?km", guides.distance(s.distance))
              and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", s.time)]
    if not starts:
        trace["reason"] = "RACE_DAY_UNCONFIRMED"
        return False
    title = f"대회명 {result.title} 대회일시 {day} 장소 {result.venue}"
    reason, venue = identity.check(title, race, allow_update=bool(remaining & {"schedule", "location", "distances"}))
    if reason != "MATCHED":
        trace["reason"] = reason
        return False
    payload = state["payload"]
    payload.update(identity=race["identity"], detailUrl=page.url)
    if venue:
        payload["location"] = venue
    if "distances" in remaining:
        payload["distances"] = [{"name": n} for n in dict.fromkeys(n for n, _ in starts)][:20]
    trace["reason"] = "MATCHED"
    trace["evidence"] = (title + " · " + ", ".join(f"{d} {t} 출발" for d, t in starts))[:280]
    return True


def _corroborate_guide(page, race, state, cache, data):
    """A separate, linked registration notice can corroborate a race, never a missing ordinal."""
    detail = page.url
    for url in state.get("entry_notices", [])[:2]:
        if url == detail or not _related_page(detail, url):
            continue
        corroborated = False
        if _visit(page, url, race, state) and page.url == url:
            candidates = [img for img in image_candidates(page)
                          if img["w"] >= 350 and img["h"] >= max(400, img["w"] * .85)
                          and not _SITE_ART.search(urlparse(img["src"]).path.rsplit("/", 1)[-1])]
            for img in candidates[:2]:
                candidate = _page_image(page, img["src"])
                if not candidate or candidate[1] == data:
                    continue
                try:
                    second = guides.read(candidate[1], cache)
                except (ValueError, RuntimeError, OSError):
                    continue
                if identity.corroborates_edition(second, race):
                    corroborated = True
                    break
        if not _visit(page, detail, race, state) or page.url != detail:
            return ""
        if corroborated:
            return url
    return ""


def _matched_guide(page, race, remaining, state, cache, *, portrait=False):
    if not isinstance(page, Page):
        return False
    trace = race["_trace"][-1]
    candidates = {}
    images = image_candidates(page)
    if portrait and re.fullmatch(r"/\d+/?", urlparse(page.url).path) and trace["length"] < 600:
        panels = [im for im in images if im["src"].startswith(("http://", "https://"))
                  and im["w"] >= 420 and 1.02 < im["h"]/im["w"] < 1.65]
        if len(panels) >= 3 and len({im["w"] for im in panels[:3]}) == 1:
            if _poster_schedule(page, race, remaining, state, cache, panels):
                _classify_images(page, race, remaining, state, cache)
                return True
            return False
    for image in images:
        if not image["src"] or min(image["w"], image["h"]) < 240:
            continue
        label = re.search(r"대회\s*(요강|안내|개요)|포스터|(?:guide|poster)\.", image["meta"], re.I)
        if not label and not (portrait and image["w"] >= 360 and image["h"] >= image["w"] * 1.45):
            continue
        candidates[image["src"]] = (bool(label), image["w"] * image["h"], image)
    for _, _, image in sorted(candidates.values(), key=lambda c: c[:2], reverse=True)[:3]:
        seen = state.setdefault("posters", set())
        if image["src"] in seen or len(seen) >= 5:
            continue
        seen.add(image["src"])
        trace["posters"] = trace.get("posters", 0) + 1
        data = image.get("inline")
        if not data:
            asset = _page_image(page, image["src"])
            data = asset[1] if asset else None
        if not data:
            _poster_error(race, state, trace, image["src"])
            continue
        try:
            guide = guides.read(data, cache)
        except (ValueError, RuntimeError, OSError) as exc:
            _poster_error(race, state, trace, image["src"], exc)
            continue
        if not _accept_guide(guide, race, page.url, remaining, state):
            if (guide.title and guide.date == race["raceDate"] and identity.EDITION.search(race["title"])
                    and not identity.EDITION.search(guide.title) and not identity.ORDINAL.search(guide.title)):
                trace["reason"] = "EDITION_MISSING"
                if identity.corroborates_edition(guide, race):
                    notice = _corroborate_guide(page, race, state, cache, data)
                    if notice:
                        payload = state["payload"]
                        payload.update(identity=race["identity"], detailUrl=page.url, corroboratingUrl=notice,
                                       location=race["location"])
                        guides.add_details(payload, guide, guides.prices(guide), remaining)
                        trace.update(reason="MATCHED", evidence=f"{guide.title} · {guide.date} · {guide.venue} · 별도 접수 공지 일치, 회차 미표기"[:280])
                        return True
            else:
                trace["reason"] = "POSTER_UNCONFIRMED"
            continue
        trace["reason"] = "MATCHED"
        trace["evidence"] = f"{guide.title} · {guide.date} · {guide.venue}"[:280]
        _classify_images(page, race, remaining, state, cache)
        return True
    return False


def _accept_guide(guide, race, url, remaining, state):
    if not guide.title or not guide.venue or guide.date != race["raceDate"]:
        return False
    reason, place = identity.check(f"대회명 {guide.title} 대회일시 {guide.date} 장소 {guide.venue}", race,
                                   allow_update=bool(remaining & {"schedule", "distances", "giveaways", "location"}))
    if reason != "MATCHED":
        return False
    payload = state["payload"]
    if place:
        payload["location"] = place
    payload.update(identity=race["identity"], detailUrl=url)
    rows = guides.prices(guide)
    guides.add_details(payload, guide, rows, remaining)
    return True


def _linked_guide(url, race, remaining, state, cache):
    from .official_documents import read_document
    try:
        asset = read_public(url, headers={}, limit=8 * 1024 * 1024)
        text, images = read_document("pdf", asset.content)
        if text and _matches_event(_WS.sub(" ", text), race):
            guide = guides.read_text(text, cache)
            if _accept_guide(guide, race, url, remaining, state):
                return True
        for image in images:
            if _accept_guide(guides.read(image, cache), race, url, remaining, state):
                return True
    except (ValueError, RuntimeError, OSError, HTTPError):
        logger.warning("공식 요강 문서 판독 실패")
    return False


def _cancellation(page, race):
    """Read visible notices before dismissing popups. Do not apply a neighbouring race's alert."""
    try:
        text = _document_text(page)
    except PlaywrightError:
        return None
    if not isinstance(text, str):
        return None
    lines = [s.strip() for s in text[:12000].splitlines() if s.strip()]
    for index, title in enumerate(lines):
        if not registration_notices.cancelled(title) or len(title) > 300:
            continue
        if re.fullmatch(r"대회\s*개최\s*취소\s*안내", title):
            # A dialog often puts the organizer and edition on the greeting line.
            lead = " ".join(lines[index + 1:index + 3])
            if "사무국" not in lead or "개최를 취소" not in " ".join(lines[index + 1:index + 6]):
                continue
            title = f"{title} {lead}"[:300]
        years = set(re.findall(r"(?<!\d)20\d\d(?!\d)", title))
        if years == {race["raceDate"][:4]} and _title_key(race) in _compact(title):
            return title
    return None


def _check_summary_date(page, race, state, links) -> bool:
    """An edition homepage and its explicitly named rulebook must agree on race day."""
    detail = state["payload"]["detailUrl"]
    event = parse_qs(urlparse(detail).query)
    if event.get("link") != ["csno"] or not event.get("csno") or not identity.EDITION.search(race["title"]):
        return True
    before = _page_text(page)
    for url in links:
        params = parse_qs(urlparse(url).query)
        if (params.get("link") not in (["document"], ["docview"]) or params.get("csno") != event["csno"]
                or not _related_page(detail, url)):
            continue
        if not _visit(page, url, race, state):
            return False
        if not _related_page(detail, page.url) or parse_qs(urlparse(page.url).query).get("csno") != event["csno"]:
            continue
        text = _page_text(page)
        if not identity.TITLE.search(text) or not identity.title_matches(text, race):
            continue
        dates = {tuple(map(int, day.groups())) for label in identity.DATE_LABEL.finditer(text)
                 if (day := identity.DATE.match(text, label.end())) and identity.relevant_date(text, day)}
        observed = {f"{y:04}-{m:02}-{d:02}" for y, m, d in dates}
        if observed and observed != {race["raceDate"]}:
            organizer_checks.date_conflict(race, before, text, detail, page.url, observed)
            _attempt(page, race, state, "DATE_CONFLICT", text,
                     evidence=f"{race['raceDate']} / " + ", ".join(sorted(observed)))
            state["payload"].clear()
            state["downloads"].clear()
            state["report"].update(dict.fromkeys(race["missing"], "DATE_CONFLICT"))
            return False
    # If we followed a rulebook, read prices and photos only on the same verified landing page.
    if page.url == detail:
        return True
    if not _visit(page, detail, race, state) or page.url != detail:
        return False
    if identity.check(_page_text(page), race, allow_update=True, heading=page.title())[0] != "MATCHED":
        _attempt(page, race, state, "RACE_DAY_UNCONFIRMED", _page_text(page))
        return False
    return True


def _flag_fee(state, row, evidence):
    payload = state["payload"]
    row.pop("fee", None)
    row.pop("feeOptions", None)
    keys = payload.setdefault("feeConflicts", [])
    if row["name"] not in keys:
        keys.append(row["name"])
        payload.setdefault("reviewNotices", []).append(f"{row['name']} 참가비 충돌 · {evidence}")
    state["report"]["distances"] = "FEE_CONFLICT"


def _check_unlabelled_prices(state, text):
    amounts = {}
    for name, raw in _fee_pairs(text):
        price = _parse_fee(raw)
        if _fee_ok(price):
            amounts.setdefault(_course_key(name), set()).add(price)
    payload = state["payload"]
    for key, prices in amounts.items():
        if len(prices) < 2 or len(payload.get("reviewNotices", [])) >= 10:
            continue
        courses = payload.setdefault("distances", [])
        row = next((r for r in courses if _course_key(r["name"]) == key), None)
        if not row:
            if len(courses) >= 20:
                continue
            row = {"name": key}
            courses.append(row)
        if not row.get("feeOptions"):
            _flag_fee(state, row, " / ".join(f"{p:,}원" for p in sorted(prices)))
            payload["sources"] = [payload["detailUrl"]]


def _check_entry_prices(page, race, state, cards):
    """Compare an edition-specific price list to its linked operating guide."""
    payload = state["payload"]
    detail = payload["detailUrl"]
    params = parse_qs(urlparse(detail).query)
    if params.get("link") != ["docview"] or not params.get("csno") or not payload.get("distances"):
        return
    for url, label in cards.items():
        target = parse_qs(urlparse(url).query)
        if (target.get("link") != ["event"] or target.get("csno") != params["csno"]
                or not label.startswith("[" + race["raceDate"] + "]")):
            continue
        if not _visit(page, url, race, state) or page.url != url:
            return
        body = _page_text(page)
        days = [identity.DATE.match(body, d.end()) for d in identity.DATE_LABEL.finditer(body)]
        if (len(days) != 1 or not days[0] or not re.fullmatch(_event_date_pattern(race), days[0][0])
                or _compact(label.partition("]")[2]) not in _compact(body)):
            return
        prices = {_course_key(item["name"]): item["fee"] for item in _fee_table(identity.course_section(race, body))}
        for row in payload["distances"]:
            price = prices.get(_course_key(row["name"]))
            if price and row.get("fee") and row["fee"] != price:
                _flag_fee(state, row, f"대회요강 {row['fee']:,}원 / 회차별 접수 안내 {price:,}원")
                payload["sources"] = [detail, url]
        return


def _read_announcement(page, race, state, cache, field, pattern=None):
    images = [im for im in image_candidates(page) if min(im["w"], im["h"]) >= 250
              and im.get("src") and not _SITE_ART.search(urlparse(im["src"]).path.rsplit("/", 1)[-1])
              and (not pattern or pattern.search(unquote(im["src"]) + " " + im["meta"]))]
    for im in sorted(images, key=lambda i: i["w"] * i["h"], reverse=True)[:2]:
        url = im["src"]
        asset = _page_image(page, url) if not im.get("inline") else ("", im["inline"], "")
        if not asset:
            organizer_media.observe(race, state, field, url, "download", "IMAGE_DOWNLOAD_FAILED")
            continue
        digest = hashlib.sha256(asset[1]).hexdigest()
        try:
            text = guides.notice_text(asset[1], cache)
        except (OSError, ValueError):
            organizer_media.observe(race, state, field, url, "decode", "IMAGE_DECODE_FAILED", digest=digest)
        except RuntimeError:
            organizer_media.observe(race, state, field, url, "model", "IMAGE_MODEL_FAILED", digest=digest)
        else:
            if text:
                organizer_media.observe(race, state, field, url, "model", "COLLECTED", digest=digest)
                return text
    return ""


def _gift_page_names(text, race, state):
    """A linked product description can complete a partial guide (e.g. only a medal)."""
    if "giveaways" not in race["missing"]:
        return
    items = _guide_gifts(text, [])
    if items:
        merged = [*state["payload"].get("giveaways", []), *items]
        state["payload"]["giveaways"] = list(dict.fromkeys(merged))[:MAX_GIVEAWAYS]


def _season_notices(page, race, state):
    """Only visit a bulletin in the selected series. A listing is not an edition guide."""
    if not isinstance(page, Page):
        return []
    detail = page.url
    links = series_links(page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS), race["title"])
    candidates = {item["href"] for item in links if _compact(item["text"]) in {"공지사항", "notice"}
                  and _related_page(detail, item["href"])}
    if len(candidates) != 1:
        return []
    board = candidates.pop()
    if not _visit(page, board, race, state) or not _related_page(detail, page.url):
        return []
    return [item["href"] for item in page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS)
            if _related_page(board, item["href"]) and race["raceDate"][:4] in item["text"]
            and identity.title_matches(item["text"], race)
            and re.search("요강|접수 안내|대회 안내", item["text"])][:2]


def _official_detail(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    base = race["officialUrl"]
    if not _related_page(base, page.url):
        return
    if title := _cancellation(page, race):
        state["payload"].update(identity=race["identity"], detailUrl=page.url,
                                cancellation=title, noticeUrl=page.url)
        _attempt(page, race, state, "CANCELLATION_REVIEW", _page_text(page), evidence=title)
        return
    cards = {}
    links = _candidate_links(page, remaining, page.url, race, cards=cards)
    # In shared calendars the cancellation can be printed only on the link.
    # Carry it only to that exact detail and require independent verification there.
    cancellations = {}
    if isinstance(page, Page):
        for item in page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS):
            title = item["text"]
            if re.search(r"(?:대회|참가)?접수(?:공지|안내)|참가신청공지", _compact(title)):
                state.setdefault("entry_notices", []).append(item["href"])
            if (item["href"] in links and registration_notices.cancelled(title)
                    and _title_key(race) in _compact(title)
                    and set(identity.YEAR.findall(title)) <= {race["raceDate"][:4]}):
                cancellations[item["href"]] = (title, page.url)
    notices = (_candidate_links(page, {"giveaway_images"}, page.url, race, specific=True)
               if "giveaway_images" in remaining else [])
    queue = [(None, 0), *((u, 1) for u in links)]
    series, rulebooks = {}, {}
    calendar_text, landing_url = "", page.url
    scheduled = set(links) | {page.url}
    for url, depth in queue:
        if url and urlparse(url).path.lower().endswith(".pdf"):
            if _linked_guide(url, race, remaining, state, cache):
                return
            continue
        if url and not _visit(page, url, race, state):
            continue
        if not _related_page(base, page.url):
            continue
        if isinstance(page, Page):
            search_calendar(page, race)
        page_text = _page_text(page)
        # A photo-only association must not be its own authority to change a
        # conflicting venue. A guide or schedule refresh can establish a new one.
        observe_location = bool(remaining & {"schedule", "distances", "location", "giveaways"})
        params = parse_qs(urlparse(page.url).query)
        key = params.get("csno", [""])[0]
        if key and params.get("link") == ["csno"]:
            series[key] = page_text[:450]
        if key in series and len(params["csno"]) == 1:
            if params.get("link") == ["docview"] and (stops := series_events.rulebook(page_text, race)):
                rulebooks.setdefault(key, {})[page.url] = stops
            if page.url in cards and (finding := series_events.observe(
                    race, page.url, page_text, cards[page.url], rulebooks.get(key), remaining, state["payload"])):
                _attempt(page, race, state, finding, page_text, evidence=cards[page.url])
                return
        reason, location = identity.check(page_text, race, allow_update=observe_location, card=cards.get(page.url, ""),
                                          heading=page.title() if isinstance(page, Page) else "",
                                          summary=series.get(key, "") if params.get("link") in (["docview"], ["event"]) else "")
        if depth == 0:
            calendar_text = page_text
        if season := identity.other_season(page_text, race):
            _attempt(page, race, state, "SEASON_MISMATCH", page_text, evidence=f"{race['raceDate'][:4]} {season}")
            if depth == 0:
                for announcement in _season_notices(page, race, state):
                    if announcement not in scheduled:
                        scheduled.add(announcement)
                        queue.append((announcement, 1))
            continue
        elif depth == 1 and reason != "MATCHED" and identity.linked_virtual_period(calendar_text, page_text, race):
            reason, location = "VIRTUAL_PERIOD", ""
        matched = reason == "MATCHED"
        proof = ""
        if matched:
            proof = f"{race['title']} · {race['raceDate']} · {location or race.get('location') or ''}"
            if identity.provisional_date(page_text, race):
                proof += " · 개최일 예정"
                state["payload"]["provisionalDate"] = True
                state["report"]["schedule"] = "PROVISIONAL_DATE"
        elif reason in {"DATE_MISMATCH", "PREVIOUS_EDITION", "DATE_AMBIGUOUS"}:
            proof = ", ".join(dict.fromkeys(m[0] for m in identity.DATE.finditer(page_text)))[:160]
            if reason == "PREVIOUS_EDITION" and "schedule" in remaining:
                organizer_checks.stale_registration(race, page_text, page.url)
        _attempt(page, race, state, reason, page_text, evidence=proof, links=len(links) if depth == 0 else 0)
        if location:
            state["payload"]["location"] = location
        if reason == "VIRTUAL_PERIOD":
            if isinstance(page, Page):
                page_text += " " + period_races.dialog_answers(page)
            race["_period"].update(period_races.candidate(race, calendar_text, page_text, [landing_url, page.url]))
            return
        if (not matched and depth == 0 and links and len(page_text) <= 1500 and isinstance(page, Page)
                and page.locator('img[alt*="포스터"], img[src*="poster" i]').count()):
            # A landing poster can give a valid day but only an abbreviated venue.
            # Read the linked guide first and keep the poster as a fallback.
            queue.append((page.url, -1))
            continue
        if not matched and (not isinstance(page, Page) or len(page_text) > 1500
                            or not _matched_guide(page, race, remaining, state, cache, portrait=depth > 0 or not links)):
            if race["_trace"][-1]["reason"] == "EDITION_MISSING":
                continue
            if race["_trace"][-1]["reason"] == "RACE_DAY_UNCONFIRMED" and race["_trace"][-1].get("posters"):
                return
            if (isinstance(page, Page) and depth in (1, 2) and len(scheduled) < 1 + MAX_SUBPAGES
                    and ("csno" in parse_qs(urlparse(page.url).query)
                         or urlparse(page.url).path.rstrip("/") in {"/race", "/competitions"}
                         or not re.search(r"대회명|대회일시|20\d\d[.년/-]", page_text))):
                candidates = _candidate_links(page, remaining, page.url, race, cards=cards)
                if not candidates and (prior := calendar_candidate(page.url, race)):
                    candidates.append(prior)
                race["_trace"][-1]["links"] = len(candidates)
                for link in candidates:
                    if link not in scheduled and len(scheduled) < 1 + MAX_SUBPAGES:
                        queue.append((link, depth+1))
                        scheduled.add(link)
            continue
        detail = page.url
        if detail in cancellations and matched:
            title, source = cancellations[detail]
            race["_trace"][-1].update(reason="CANCELLATION_REVIEW", evidence=title[:280])
            state["payload"] = dict(identity=race["identity"], detailUrl=detail,
                                    cancellation=title, noticeUrl=source)
            return
        if title := _cancellation(page, race):
            race["_trace"][-1].update(reason="CANCELLATION_REVIEW", evidence=title[:280])
            state["payload"] = dict(identity=race["identity"], detailUrl=page.url,
                                    cancellation=title, noticeUrl=page.url)
            state["downloads"].clear()
            return
        alerts = []
        if isinstance(page, Page):
            alerts = [(link["text"], link["href"]) for link in page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS)
                      if registration_notices.CHANGE.search(link["text"])
                      and _related_page(detail, link["href"]) and link["href"] != detail][:3]
        state["payload"].update(identity=race["identity"], detailUrl=detail)
        if matched:
            # Validate the rulebook before optional image and fee visits can exhaust the budget.
            if not _check_summary_date(page, race, state, links):
                state["payload"].clear()
                state["downloads"].clear()
                return
            if "distances" in remaining and (published := course_schedules.observe(page_text, race)):
                state["payload"].update(published)
                remaining.discard("distances")
            if ("distances" in remaining and re.search("군민|시민할인|지역주민|마니아|매니아|선택형|옵션별", page_text)
                    and len(re.findall(r"[0-9,]{4,}\s*원",page_text)) >= 2):
                regional = guides.regional_prices(page_text)
                try:
                    guide = guides.read_text(page_text, cache)
                    if (_accept_guide(guide, race, detail, remaining, state)
                            and state["payload"].get("distances")):
                        remaining.discard("distances")
                except (ValueError, RuntimeError):
                    logger.warning("선택형 참가비 판독 실패")
                if regional:
                    state["payload"]["distances"] = regional
                    remaining.discard("distances")
                if "distances" in remaining:
                    # Never promote a discount to the public fee on fallback.
                    remaining.discard("distances")
            if "schedule" in remaining:
                organizer_checks.compare_starts(race, calendar_text, page_text, landing_url, detail, state["payload"])
            if "schedule" in remaining and (kind := organizer_checks.refund_deadline(race, page_text)):
                note = _read_announcement(page, race, state, cache, "schedule",
                                          re.compile("마감|팝업|접수|close|popup", re.I))
                organizer_checks.deadline_evidence(race, state["payload"], page_text, note, kind, detail)
            _harvest(page, race, remaining, state, cache)
        rows = state["payload"].get("distances", [])
        fees = []
        if ("distances" in race["missing"] and not any(r.get("feeOptions") for r in rows)
                and (not rows or not all(r.get("fee") for r in rows))):
            fees = _candidate_links(page, {"fee"}, detail, race, specific=True)
        images = remaining.intersection({"course_images", "giveaway_images"})
        if race.get("courseRefresh") and "course_images" in race["missing"]:
            # A guide can show one map and link all the other distances separately.
            images.add("course_images")
        scan_names = "giveaways" in race["missing"]
        if images or scan_names:
            labels = {}
            requested = images | ({"giveaway_images"} if scan_names else set())
            children = _candidate_links(page, requested, detail, race, specific=True, labels=labels)
            for child in children:
                if not _related_page(detail, child):
                    continue
                label = labels.get(child, "")
                section = organizer_media.image_field(label) or organizer_media.image_field(urlparse(child).path)
                if not _visit(page, child, race, state):
                    if race.get("courseRefresh") and section == "course_images":
                        state["report"]["course_images"] = "NAVIGATION_LIMIT" if state.get("limited") else "PAGE_LOAD_FAILED"
                    continue
                text = _page_text(page)
                if re.search(r"코스\s*(?:안내|지도|도)?\s*준비\s*중|코스는\s*확정되는\s*대로", text):
                    if "course_images" in images:
                        organizer_media.not_announced(race, state, "course_images", page.url, text)
                    continue
                if (_related_page(detail, page.url) and
                        (not re.search(r"대\s*회\s*명|대회일시", text) or _matches_event(text, race))):
                    if organizer_media.kit_page(label):
                        if re.search(r"사이즈|치수|size", label, re.I):
                            if scan_names and not state["payload"].get("giveaways"):
                                note = _read_announcement(page, race, state, cache, "giveaways")
                                organizer_checks.size_chart(race, note, page.url)
                            continue
                        _gift_page_names(text, race, state)
                        if "giveaway_images" in images and organizer_media.waiting_for_kit(label, text):
                            organizer_media.not_announced(race, state, "giveaway_images", page.url, text)
                            continue
                    if images:
                        state["section"] = section
                        # Distance tabs each carry their own map. A match must not retire later tabs.
                        wanted = images & {section} if section else images.copy()
                        if wanted:
                            _harvest(page, race, wanted, state, cache)
                        state.pop("section", None)
                        if "giveaway" in state["downloads"]:
                            images.discard("giveaway_images")
                if not images and (not scan_names or state["payload"].get("giveaways")):
                    break
            # A shared organizer notice can only illustrate a product already
            # named in this event's own guide. Never import courses from it.
            names = state["payload"].get("giveaways") or race.get("giveaways") or []
            products = {_compact(n).removeprefix("완주") for n in names if isinstance(n, str)}
            products -= {"기념품", "사은품", "참가기념품", "메달", "티셔츠"}
            for notice in notices:
                if "giveaway_images" not in images or not products:
                    break
                if notice in children or notice == detail:
                    continue
                if not _visit(page, notice, race, state):
                    continue
                text = _compact(_page_text(page))
                if _same_site(page.url, detail) and any(len(p) >= 3 and p in text for p in products):
                    _classify_images(page, race, {"giveaway_images"}, state, cache)
                    if "giveaway" in state["downloads"]:
                        break
        for link in fees:
            if not _related_page(detail, link):
                continue
            if not _visit(page, link, race, state):
                continue
            text = _page_text(page)
            if not _related_page(detail, page.url):
                continue
            if re.search(r"대회일(?:시)?\s*[:：]?\s*\d{4}", text) and not re.search(
                r"대회일(?:시)?\s*[:：]?\s*" + _event_date_pattern(race), text,
            ):
                continue
            table = _fee_table(identity.course_section(race, text))
            known = {_course_key(d["name"]) for d in [*rows, *state["existing"]] if d.get("name")}
            if table and known.intersection(_course_key(d["name"]) for d in table):
                combined = {_course_key(row["name"]): row for row in rows}
                combined.update({_course_key(row["name"]): row for row in table})
                state["payload"]["distances"] = list(combined.values())[:20]
                break
        if "distances" in race["missing"] and matched:
            _check_unlabelled_prices(state, identity.course_section(race, page_text))
        _check_entry_prices(page, race, state, cards)
        for title, href in alerts:
            if not _visit(page, href, race, state):
                continue
            text = page.inner_text("body")[:PAGE_TEXT_LIMIT]
            if (not _related_page(detail, page.url) or title not in text
                    or (re.search("대회명|대회일시", text) and not _matches_event(_WS.sub(" ",text),race))):
                continue
            if registration_notices.cancelled(title):
                # A shared bulletin board can display other events and past editions.
                # The matched guide by itself cannot authenticate a cancellation.
                evidence = _cancellation(page, race)
                if not evidence:
                    continue
                _attempt(page, race, state, "CANCELLATION_REVIEW", text, evidence=evidence)
                state["payload"].update(cancellation=evidence, noticeUrl=page.url)
                return
            registration_notices.observe(state["payload"], title, text, page.url, None)
        return


def _open_root(page, url, race, state):
    if _visit(page, url, race, state):
        return True
    if not race.get("identity") or url != race.get("officialUrl"):
        return False
    if state.get("status") == 404:
        # Some SPAs serve a real guide on /, but return 404 on a direct deep link.
        # Retry the origin once. The failed document can never attest to this edition.
        try:
            root = urlparse(url)
            if (root.scheme not in {"http", "https"} or not root.hostname or root.username is not None
                    or root.port is not None or root.query or root.params or root.path in {"", "/"}
                    or not _related_page(url, page.url) or urldefrag(url).url != urldefrag(page.url).url
                    or re.match(r"^/(?:comp|competitions|event|race|races)/", root.path, re.I)):
                return False
            home = root._replace(path="/", fragment="").geturl()
            if not _visit(page, home, race, state) or state["status"] != 200:
                return False
            return _same_site(url, page.url) and urlparse(page.url).path in {"", "/"}
        except (UnicodeError, ValueError):
            return False
    # Only an HTTP denial at the registered origin permits an HTTPS retry.
    if state.get("status") != 403 or getattr(page, "_race_plain_denial", None) is False:
        return False
    try:
        root = urlparse(url)
        actual = urlparse(page.url)
        if (root.scheme != "http" or root.port is not None or root.username is not None
                or actual.scheme != "http" or actual.port is not None or actual.username is not None
                or not root.hostname or root.hostname != actual.hostname or root.fragment != actual.fragment
                or (root.path or "/", root.params, root.query) != (actual.path or "/", actual.params, actual.query)):
            return False
    except (ValueError, UnicodeError):
        return False
    secure = root._replace(scheme="https").geturl()
    return _visit(page, secure, race, state) and urlparse(page.url).scheme == "https"


def enrich_race(page: Page, race: dict, cache: dict) -> tuple[dict, dict]:
    """서버에 보낼 관측값과 종류별 이미지 파일을 반환한다."""
    url = race.get("officialUrl") or race.get("sourceUrl")
    race["_report"] = {}
    race["_trace"] = []
    race["_media"] = []
    race["_checks"] = []
    race["_period"] = {}
    locked = set(race.get("lockedFields") or [])
    if race.get("autoUpdateEnabled") is False:
        return {}, {}
    for kind in ("giveaway", "course"):
        if f"{kind}_image_uploads" in locked:
            locked.add(f"{kind}_images")
    race = {**race, "missing": [k for k in race["missing"] if k not in locked]}
    remaining = set(race["missing"])
    state: dict = {
        "payload": {},
        "downloads": {},
        "report": race.setdefault("_report", {}),
        "existing": [dict(d) for d in (race.get("distances") or []) if isinstance(d, dict)],
    }

    if isinstance(page, Page):
        page._race_budget = {"until": time.monotonic() + NAVIGATION_SECONDS, "visits": 0, "actions": 0}
    with ExitStack() as stack:
        if not _open_root(page, url, race, state):
            page = _retry_denied_root(page, race, state, stack)
            if page is None:
                for field in remaining:
                    state["report"].setdefault(field, "PAGE_LOAD_FAILED")
                return {}, {}
        return _collect_loaded(page, url, race, remaining, locked, state, cache)


def _retry_denied_root(page, race, state, stack):
    if (not isinstance(page, Page) or not race.get("identity") or not race.get("officialUrl")
            or state.get("status") != 403 or not getattr(page, "_race_plain_denial", False)
            or any(entry["status"] != 403 for entry in race["_trace"])):
        return None
    secure = retry_url(race["officialUrl"], page.url)
    if not secure or time.monotonic() >= page._race_budget["until"]:
        return None
    try:
        fresh = stack.enter_context(_ordinary_page(page))
    except (ImportError, OSError, RuntimeError, PlaywrightError) as exc:
        logger.warning("  [%s] 일반 브라우저 실행 실패 (%s)", race["slug"], type(exc).__name__)
        return None
    fresh._race_budget = page._race_budget
    if (_visit(fresh, secure, race, state) and state["status"] == 200
            and retry_url(secure, fresh.url) == secure):
        return fresh
    return None


def _collect_loaded(page, url, race, remaining, locked, state, cache):
    if race.get("identity") and event_id(url):
        pages = kma.collect(page, race, _goto, read_public, _download_image, state, cache, _classify_images)
        if not pages or not state["payload"].get("identity"):
            return {}, {}
        for field in ("start_time", "gathering_time", "registration_end", "registration_end_time"):
            if field in locked:
                state["payload"].pop(re.sub("_([a-z])", lambda m: m[1].upper(), field), None)
        if "registration_end" in locked:
            state["payload"].pop("registrationEndTime", None)
            state["payload"].pop("registrationState", None)
        return _observations(state, race)
    if race.get("identity"):
        _official_detail(page, race, remaining, state, cache)
        if not state["payload"]:
            reasons = [step["reason"] for step in race["_trace"]]
            reason = next((r for r in reversed(reasons) if r not in {"MENU_DISCOVERY_FAILED", "PAGE_EMPTY"}),
                          reasons[-1] if reasons else "OUT_OF_SCOPE")
            for field in remaining:
                state["report"].setdefault(field, reason)
        return _observations(state, race)
    try:
        _harvest(page, race, remaining, state, cache)
    except Exception as exc:
        logger.warning("  [%s] 랜딩 페이지 추출 실패 — 하위 페이지로 계속 (%s)", race["slug"], exc)

    if remaining:
        # 리다이렉트 후 실제 도메인(page.url) 기준으로 같은 사이트 여부를 판정한다
        for sub_url in _candidate_links(page, remaining, page.url, race):
            if not remaining:
                break
            logger.info("  [%s] 하위 페이지 탐색: %s", race["slug"], sub_url)
            try:
                if not _visit(page, sub_url, race, state):
                    continue
                _harvest(page, race, remaining, state, cache)
            except Exception as exc:
                logger.info("  [%s] 하위 페이지 실패 (%s): %s", race["slug"], sub_url, exc)

    return state["payload"], state["downloads"]


def _observations(state, race):
    payload = state["payload"]
    if "cancellation" in payload:
        state["report"].update(dict.fromkeys(race["missing"], "CANCELLATION_REVIEW"))
        return {k: payload[k] for k in ("identity", "detailUrl", "noticeUrl", "cancellation")}, {}
    if payload.get("provisionalDate"):
        for key in ("startTime", "gatheringTime"):
            payload.pop(key, None)
    return payload, state["downloads"]


def _patch(race: dict, payload: dict) -> dict:
    if race.get("identity"):
        resp = requests.post(_api(f"/api/v1/admin/races/{race['slug']}/enrichment/"),
                             json=payload, headers=_headers(), timeout=30)
        resp.raise_for_status()
        return resp.json()
    resp = requests.patch(_api(f"/api/v1/admin/races/{race['slug']}/"),
                          json=payload, headers=_headers(), timeout=30)
    resp.raise_for_status()
    return {"changed": list(payload)}


def _audit_courses(race: dict, dry_run: bool) -> str | None:
    audit = race["courseAudit"]
    exclude = []
    for index, url in enumerate(audit["urls"]):
        image = _download_image(url, race.get("officialUrl") or url)
        if not image:
            return
        kind = classify_image(image[1], race["title"], race.get("raceDate"))
        # "other" also covers a route whose printed title could not be matched.
        if kind == "unknown" or (race.get("courseRefresh") and kind == "other"):
            return
        if kind != "course":
            exclude.append(index)
    if dry_run:
        logger.info("[%s] 기존 코스 이미지 검토 후보 %s", race["slug"], exclude)
        return
    resp = requests.post(_api(f"/api/v1/admin/races/{race['slug']}/course-audit/"),
                         json={"token": audit["token"], "exclude": exclude},
                         headers=_headers(), timeout=30)
    resp.raise_for_status()
    return "PENDING_REVIEW" if exclude else "UNCHANGED"


def field_results(race, payload, uploads, result):
    saved = set(result.get("changed", [])) | {f"{k}_images" for k, files in uploads.items() if files}
    pending = set(result.get("pending", []))
    locked = set(race.get("lockedFields") or [])
    fields = set(race["missing"]) | saved | pending
    statuses = {}
    for field in sorted(fields):
        if field in locked:
            status = "LOCKED"
        elif race.get("_report", {}).get(field) == "FEE_CONFLICT":
            status = "FEE_CONFLICT"
        elif field in pending:
            status = "PENDING_REVIEW"
        elif field in saved:
            status = "SAVED"
        elif field in race.get("_report", {}):
            status = race["_report"][field]
        elif not payload:
            status = race.get("_error") or "IDENTITY_INSUFFICIENT"
        elif field in payload:
            status = "UNCHANGED"
        else:
            status = race.get("_error") or "NO_CANDIDATE"
        statuses[field] = status
    if race.get("_error"):
        statuses["error"] = race["_error"]
    return statuses


def record_result(race, payload, results):
    if not race.get("identity"):
        return
    report = {k: payload[k] for k in ("sources", "notice", "reviewNotices") if k in payload}
    if payload.get("cancellation"):
        report["notice"] = payload["cancellation"]
        report["sources"] = list(dict.fromkeys((payload["noticeUrl"], payload["detailUrl"])))
    report.update(identity=race["identity"], detailUrl=payload.get("detailUrl", race["officialUrl"]), report=results)
    if race.get("_trace"):
        report["trace"] = race["_trace"]
    if race.get("_period"):
        report["periodRace"] = race["_period"]
    if race.get("_checks"):
        report["checks"] = race["_checks"]
    if race.get("_media"):
        report["media"] = race["_media"]
    _patch(race, report)


def run(limit: int | None = None, dry_run: bool = False, race_ids=None) -> dict:
    """잡 1회 실행. 요약 카운트를 반환한다."""
    if not config.ADMIN_SECRET:
        raise RuntimeError("ADMIN_SECRET 미설정 — 환경변수로 지정 필요")
    config.require_llm_key()

    targets = fetch_targets(limit, race_ids) if race_ids else fetch_targets(limit)
    if race_ids:
        targets = [r for r in targets if r["id"] in race_ids]
    return run_targets(targets, dry_run)


def run_targets(targets: list[dict], dry_run: bool) -> dict:
    config.require_llm_key()
    summary = {"total": 0, "filled": 0, "unfilled": 0, "errors": 0}
    cache: dict = {}                     # 이미지 해시 -> vision 결과 (이번 실행 동안)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for race in targets:
            summary["total"] += 1
            failed = False
            refresh = race.get("identity") and race.get("courseRefresh")
            maps_only = refresh and not race["missing"]
            if refresh:
                # Look for a full replacement before considering an exclusion-only audit.
                race = {**race, "missing": [*race["missing"], "course_images"]}
            elif race.get("courseAudit"):
                try:
                    _audit_courses(race, dry_run)
                except Exception:
                    logger.exception("[%s] 기존 코스 이미지 재검사 실패", race["slug"])
                    failed = True
                if not race["missing"]:
                    summary["errors"] += failed
                    continue
            # 대회마다 새 컨텍스트를 쓴다. page 하나를 재사용하면 앞 대회의 지연
            # 리다이렉트(meta refresh 등)가 뒤늦게 발동해 다음 대회의 goto 를
            # "interrupted by another navigation" 으로 가로챈다 — 한 사이트가
            # 다음 대회를 연쇄로 망가뜨리던 실패의 주원인이었다.
            context = None
            try:
                if not browser.is_connected():
                    browser = p.chromium.launch()
                context = browser.new_context(service_workers="block")
                protect_browser(context)
                page = context.new_page()
                with provider_errors() as failures:
                    payload, downloads = enrich_race(page, race, cache)
                if failures:
                    # Save what was found, but never report an unread page as having no candidate.
                    race["_error"] = type(failures[0]).__name__
                    failed = True
                incomplete = _incomplete_courses(race) if refresh else None
                if incomplete:
                    # Never turn a partially read gallery into a smaller replacement.
                    downloads.pop("course", None)
                    race.setdefault("_report", {})["course_images"] = incomplete
                if not payload and not downloads:
                    if not dry_run:
                        record_result(race, {}, field_results(race, {}, {}, {}))
                    summary["unfilled"] += not failed
                    continue
                filled = list(payload)
                for kind, files in downloads.items():
                    filled.append(f"{kind}_images({len(files)})")
                if dry_run:
                    logger.info("  [%s] [dry-run] 채울 필드: %s → %s", race["slug"], filled,
                                json.dumps(payload, ensure_ascii=False)[:200])
                    applied = bool(downloads or set(payload).difference({"identity","detailUrl","sources","notice","reviewNotices"}))
                else:
                    if refresh and payload.get("location"):
                        payload = {**payload, "courseRefresh": refresh}
                    proof_only = maps_only and set(payload) <= {"identity", "detailUrl", "sources", "corroboratingUrl"}
                    result = _patch(race, payload) if payload and not proof_only else {}
                    if race.get("identity") and "location" in result.get("changed", []):
                        # The venue is part of the optimistic concurrency token.
                        race["identity"] = payload["identity"] = result["identity"]
                        if refresh and result.get("courseRefresh"):
                            race["courseRefresh"] = result["courseRefresh"]
                    course_result = None
                    if refresh and downloads.get("course"):
                        course_result = _review_course_maps(race, payload, downloads.pop("course"))
                    elif (refresh and race.get("courseAudit") and not incomplete
                          and payload.get("identity") == race["identity"] and not payload.get("cancellation")
                          and "location" not in result.get("changed", [])):
                        course_result = _audit_courses(race, dry_run=False)
                    for kind, files in downloads.items():
                        _upload_course_images(race["slug"], files, kind, payload if race.get("identity") else None)
                    outcomes = field_results(race, payload, downloads, result)
                    if course_result:
                        outcomes["course_images"] = course_result
                    record_result(race, payload, outcomes)
                    applied = bool(result.get("changed")) or "SAVED" in outcomes.values()
                    logger.info("  [%s] 항목별 결과 %s", race["slug"], outcomes)
                if applied or not failed:
                    summary["filled" if applied else "unfilled"] += 1
            except Exception as exc:
                logger.exception("  [%s] 보강 실패", race.get("slug"))
                failed = True
                if not dry_run:
                    try:
                        record_result(race, {}, {"error": type(exc).__name__})
                    except Exception:
                        logger.warning("결과 기록 실패")
            finally:
                summary["errors"] += failed
                try:
                    if context:
                        context.close()
                except Exception:
                    pass
        try:
            browser.close()
        except Exception:
            pass

    logger.info("=== enrich 완료: %s ===", summary)
    return summary
