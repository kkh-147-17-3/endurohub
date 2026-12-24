"""공식 요강에서 대회명·일자·장소를 대조한 뒤 종목, 참가비, 기념품, 이미지를 보강한다.

공식 사이트가 없는 경우 기존 누락 필드만 보강한다. 공식 관측값은 저장 직전에
서버에서 잠금과 기존 값을 다시 대조한다. 기존 이미지의 제외는 승인 후에만 반영한다.
"""
import hashlib
import json
import logging
import time
import re
from urllib.parse import parse_qs, urljoin, urlparse

import requests
from playwright.sync_api import (
    sync_playwright, Page, Error as PlaywrightError, TimeoutError as PlaywrightTimeout,
)

from . import config, kma, guides, notices as registration_notices
from .navigation import event_id, expanded_links
from .public_assets import read_public, protect_browser
from urllib3.exceptions import HTTPError
from .extraction_api import classify_image, extract_poster, extract_text
from .models import EnrichExtraction
from .extract import _pick_image_el

logger = logging.getLogger("marathon_crawler")

PAGE_TEXT_LIMIT = 6000
MIN_PAGE_TEXT = 200
MAX_GIVEAWAYS = 10
FEE_MIN, FEE_MAX = 1_000, 2_000_000        # 참가비 상식 범위 (원)
COURSE_IMG_KEYWORDS = ("코스", "course", "map", "지도")
ICON_MIN_SIDE = 80                          # 렌더 크기가 이보다 작으면 아이콘으로 보고 배제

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
    if re.search(r"\d+(?:[.,]\d+)?\s*(?:km|k|m)\b", name, re.IGNORECASE):
        return True
    return any(k in name for k in _DIST_KEYWORDS)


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
        if not (2 <= len(v) <= 30) or v in seen:
            continue
        if page_text is not None and not _in_page(v, page_text):
            continue
        seen.add(v)
        out.append(v)
    return out


# ── 페이지 읽기 (Playwright) ──
def _page_text(page: Page) -> str:
    try:
        return _WS.sub(" ", page.inner_text("body")).strip()[:PAGE_TEXT_LIMIT]
    except Exception:
        return ""


_COLLECT_IMGS_JS = """els => els.map(e => {
    const r = e.getBoundingClientRect();
    const block = e.closest('figure,li,td,section,article') || e.parentElement;
    return {
        context: [block?.previousElementSibling?.innerText?.slice(-60),
                  block?.innerText?.slice(0, 120)].filter(Boolean).join(' '),
        meta: [e.getAttribute('alt'), e.getAttribute('src'), e.getAttribute('class')]
            .filter(Boolean).join(' ').toLowerCase(),
        oversize: e.naturalWidth * e.naturalHeight > 64000000,
        src: (() => {
            const lazy = e.dataset.src || e.dataset.original || e.dataset.lazySrc;
            const src = lazy || e.currentSrc || e.getAttribute('src');
            try { return src ? new URL(src, e.baseURI).href : ''; } catch { return ''; }
        })(),
        w: r.width || e.naturalWidth, h: r.height || e.naturalHeight,
    };
})"""


def _course_image_urls(page: Page) -> list[str]:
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
    try:
        resp = read_public(url, limit=IMG_MAX_BYTES, headers={
            "User-Agent": "Mozilla/5.0 (compatible; EnduroHubBot/1.0)",
            "Referer": requests.Request("GET", referer).prepare().url,
        })
    except (ValueError, OSError, HTTPError, requests.RequestException) as exc:
        logger.info("  이미지 다운로드 실패: %s (%s)", url, exc)
        return None
    mime = (resp.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    ext = _EXT_BY_MIME.get(mime)
    if not ext or not (IMG_MIN_BYTES <= len(resp.content) <= IMG_MAX_BYTES):
        return None
    return f"course{ext}", resp.content, mime


def _upload_course_images(slug: str, downloads: list[tuple[str, bytes, str]],
                          kind: str = "course", proof: dict | None = None) -> None:
    files = [("images", (f"{kind}_{i}{name[name.rfind('.'):]}", data, mime))
             for i, (name, data, mime) in enumerate(downloads)]
    headers, form = _headers(), {"kind": kind}
    if proof:
        headers["X-EnduroHub-Enrich"] = "2"
        form.update(identity=proof["identity"], detailUrl=proof["detailUrl"])
    resp = requests.post(_api(f"/api/v1/admin/races/{slug}/images/"),
                         headers=headers, data=form,
                         files=files, timeout=120)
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
    return re.sub(r"^(\d+(?:\.\d+)?)km?$", r"\1km", value)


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
    "giveaway_images": ("기념품", "사은품", "완주품", "souvenir", "giveaway", "merchandise"),
}


def _same_site(href: str, base_url: str) -> bool:
    a, b = urlparse(href).hostname, urlparse(base_url).hostname
    return bool(a and b and a.removeprefix("www.") == b.removeprefix("www."))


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
        return {text: (e.innerText || '').trim().slice(0, 60),
                href: path ? new URL(path, location.origin).href : e.href};
    });
}"""


def _candidate_links(page: Page, remaining: set[str], base_url: str, race: dict,
                     *, specific: bool = False) -> list[str]:
    """링크 텍스트/href를 키워드 스코어링해 방문할 하위 페이지 URL을 고른다."""
    try:
        links = page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS)
        if isinstance(page, Page):
            links += expanded_links(page)
    except Exception:
        return []
    field_keywords = {k for f in remaining for k in LINK_KEYWORDS_BY_FIELD.get(f, ())}
    scored: dict[str, int] = {}
    key = _title_key(race)
    for link in links:
        href = link.get("href") or ""
        if (not href.startswith(("http://", "https://"))
                or href.rstrip("/") == page.url.rstrip("/")
                or not _related_page(base_url, href)):
            continue
        label = link.get("text", "")
        years = re.findall(r"(?<!\d)20\d{2}(?!\d)", label)
        if years and race["raceDate"][:4] not in years:
            continue
        meta = f"{label.replace(' ', '')} {href}".lower()
        if specific and not any(k in meta for k in field_keywords):
            continue
        score = (3 * sum(1 for k in LINK_KEYWORDS_ANY if k in meta)
                 + 2 * sum(1 for k in field_keywords if k in meta))
        if key and key in _compact(label):
            score += 100 if key == _compact(label) else 80
        if score > 0:
            scored[href] = max(scored.get(href, 0), score)
    ranked = sorted(scored.items(), key=lambda t: t[1], reverse=True)
    return [href for href, _ in ranked[:MAX_SUBPAGES]]


def _goto(page: Page, url: str, slug: str) -> None:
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
    try:
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=4000 if event_id(url) else 20_000)
        except PlaywrightError:
            if not (event_id(url) and url.startswith("http://")):
                raise
            page.goto("https://" + url[7:], wait_until="domcontentloaded", timeout=12_000)
        page.wait_for_load_state("load", timeout=10_000)
    except PlaywrightTimeout:
        logger.info("  [%s] 페이지 로드 타임아웃 — 부분 로드로 진행 (%s)", slug, url)
    except PlaywrightError as exc:
        logger.info("  [%s] 페이지 로드 중단 — 부분 로드로 진행 (%s: %s)", slug, url, exc)
    try:
        if event_id(url):
            page.locator('img[alt*="대회"], h1:not(:empty)').first.wait_for(state="attached", timeout=2000)
            return
        if isinstance(page, Page):
            page.wait_for_function("document.body && (document.body.innerText.trim().length>3 || document.images.length>0)",
                                   timeout=1800)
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


def image_candidates(page):
    """Keep source-document URL resolution even for srcdoc and external styles."""
    if not isinstance(page, Page):
        return page.eval_on_selector_all("img", _COLLECT_IMGS_JS)
    found = []
    for frame in page.frames[:10]:
        if frame != page.main_frame and frame.url != "about:srcdoc" and not _related_page(page.url, frame.url):
            continue
        try:
            images = frame.eval_on_selector_all("img", _COLLECT_IMGS_JS)
            for idx, img in enumerate(images):
                src = img["src"]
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
                    result.push({w,h,src:m[1],meta:(el.className||"")+" "+m[1],context:(el.innerText||"").slice(0,120)});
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


def _classify_images(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    fields = remaining.intersection({"course_images", "giveaway_images"})
    if not fields:
        return
    keywords = {k for field in fields for k in LINK_KEYWORDS_BY_FIELD[field]}
    ranked = []
    inline = {}
    for img in image_candidates(page):
        if not img["src"] or min(img["w"], img["h"]) < ICON_MIN_SIDE:
            continue
        url = urljoin(page.url, img["src"])
        if content := img.get("inline"):
            inline[url] = ("preview.png", content, "image/png")
        elif not url.startswith(("http://", "https://")):
            continue
        context = f"{img['meta']} {img.get('context', '')}".strip()[:240]
        relevant = any(k in context.lower() for k in keywords)
        if event_id(page.url) and not relevant:
            continue
        if relevant or max(img["w"], img["h"]) >= 320:
            priority = relevant and not re.search("주차장|오시는 길|찾아오는 길|추첨|시상", context)
            ranked.append((priority, img["w"] * img["h"], url, context))
    seen = state.setdefault("seen", set())
    for _, _, url, context in sorted(ranked, reverse=True)[:6]:
        if len(seen) >= 18 or url in seen:
            continue
        seen.add(url)
        image = inline.get(url) or _download_image(url, page.url)
        if not image:
            state.setdefault("report", {}).update(dict.fromkeys(fields, "IMAGE_READ_FAILED"))
            continue
        key = (race["identity"], config.EXTRACTION_MODEL, "map-v2", hashlib.sha256(image[1]).digest())
        hashes = state.setdefault("classified", set())
        if key in hashes:
            continue
        prompt = f"{race['title']} {race['raceDate']} {context}"
        try:
            if key not in cache:
                cache[key] = classify_image(image[1], prompt)
            hashes.add(key)
        except Exception as exc:
            state.setdefault("report", {}).update(dict.fromkeys(fields, "IMAGE_READ_FAILED"))
            logger.warning("이미지 분류 실패: %s", exc)
            continue
        kind = cache[key]
        if kind == "placeholder":
            state.setdefault("report", {}).update(dict.fromkeys(fields, "NOT_ANNOUNCED"))
        if kind in ("course", "giveaway") and f"{kind}_images" in fields:
            state["downloads"].setdefault(kind, []).append(image)
    for kind in state["downloads"]:
        remaining.discard(f"{kind}_images")


def _fee_table(text: str) -> list[dict]:
    """Only pair a price with the course directly beside it in the entry fee section."""
    matches = re.search(r"(?:참가|접수)\s*(?:비용|비|요금)", text)
    if not matches:
        return []
    section = re.split(r"환불|할인|시상|경품|참가자격|문의|입금계좌", text[matches.end():][:450])[0]
    pairs = re.findall(
        r"(?<![\d.])(\d+(?:\.\d+)?\s*km?|풀(?:코스|마라톤)?|하프(?:코스)?)"
        r"\s*[:：-]?\s*(\d[\d,]*(?:\.\d+)?\s*만?)\s*원", section, re.I,
    )
    table: dict[str, dict] = {}
    for name, amount in pairs:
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
    cash = r"(\d[\d,]*(?:\.\d+)?\s*(?:만(?:\s*\d천)?)?)\s*원"
    base_prices = re.sub(r"[+＋]\s*" + cash, "", text)
    amounts = {_parse_fee(v) for v in re.findall(cash, base_prices)}
    common = re.findall(r"참가비\s*[:：]?\s*" + cash, text)
    for row in rows:
        if row.get("fee") not in amounts or len(amounts) > 1:
            row.pop("fee", None)
        if len(common) == 1 and len(amounts) == 1 and _fee_ok(fee := _parse_fee(common[0])):
            row["fee"] = fee
    by_name = {_course_key(row["name"]): row for row in rows}
    by_name.update({_course_key(row["name"]): row for row in _fee_table(text)})
    return list(by_name.values())[:20]


def _guide_gifts(text: str, items: list[str]) -> list[str]:
    item = re.search(r"기념품(?:은|는|[:：])\s*([가-힣A-Za-z0-9 ]{2,30}?)입니다", text)
    if item and not re.search("미정|예정|준비|추첨|시상|없음", item[1]):
        items = [item[1].strip(), *items]
    return list(dict.fromkeys(
        v for v in items if _compact(v) not in {"기념품", "완주기념품", "사은품", "참가기념품"}
        and not re.search(r"(?:추첨|시상|경품|입상자)[^.\-]{0,16}" + re.escape(v), text)
    ))[:MAX_GIVEAWAYS]


def _harvest(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    """현재 페이지에서 아직 못 채운 필드만 추출해 state 에 누적한다.

    state: {'payload': dict, 'downloads': list, 'existing': list}  (existing = fee 병합용 distances 사본)
    """
    text = _page_text(page)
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
        if not distances:                                   # vision 폴백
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
        if not changed:                                     # vision 폴백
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
        for u in _course_image_urls(page):
            dl = _download_image(u, page.url)
            if dl and classify_image(dl[1], race["title"]) == "course":
                state["downloads"].setdefault("course", []).append(dl)
        if state["downloads"]:
            remaining.discard("course_images")


# ── 대회 1건 처리 ──
def _event_date_pattern(race: dict) -> str:
    year, month, day = map(int, race["raceDate"].split("-"))
    return rf"(?<!\d){year}\s*[년./-]\s*0?{month}\s*[월./-]\s*0?{day}(?!\d)"


def _matches_event(text: str, race: dict) -> bool:
    """Require title, race day and venue on the same page, not just a menu match."""
    date_pattern = _event_date_pattern(race)
    venue = _compact(race.get("location") or "")
    if len(venue) < 2:
        return False
    date_label = re.search(
        r"(?:(?:대\s*회|행사|개최)\s*(?:일\s*[시자정]|일|날짜)|(?<!\S)일\s*[시정])\s*[:：]?\s*(?=\d{4})", text,
    )
    if date_label:
        if not re.match(date_pattern, text[date_label.end():]):
            return False
    elif (not re.search(date_pattern, text)
          or len(re.findall(r"(?<!\d)20\d\d\s*[년./-]\s*\d{1,2}\s*[월./-]\s*\d{1,2}", text)) != 1):
        return False
    place_label = re.search(r"(?:(?:대회|행사|집결|개최)\s*|(?<!\S))장\s*소\s*[:：]?\s*", text)
    place = re.split(r"참가|주최|주관|접수|신청|코스|일시|문의", text[place_label.end():][:80])[0] if place_label else text
    if venue not in _compact(place):
        return False
    title = re.search(r"대\s*회\s*명\s*[:：]?\s*(.{1,100}?)(?=\s*(?:대회일|일\s*[시정]|접수|장\s*소|주최|참가|$))", text)
    label = title.group(1) if title else text
    parts = re.findall(r"[가-힣a-z0-9]+", re.sub(r"\b20\d{2}년?", "", race["title"].lower()))
    return bool(parts and re.search(".{0,3}".join(parts), _compact(label)))


def _related_page(detail: str, child: str) -> bool:
    if event_id(detail) and event_id(child) != event_id(detail):
        return False
    if not _same_site(child, detail):
        return False
    first, second = (parse_qs(urlparse(u).query, keep_blank_values=True) for u in (detail, child))
    return all(first[k] == second[k] for k in first.keys() & second.keys()
               if k.lower() in {"id", "wma", "race", "raceid", "race_id", "event", "event_id", "year"})


def _matched_guide(page, race, remaining, state, cache):
    if not isinstance(page, Page):
        return False
    for image in image_candidates(page):
        if not re.search(r"대회\s*(요강|안내|개요)|포스터|(?:guide|poster)\.", image["meta"], re.I):
            continue
        if min(image["w"],image["h"]) < 240:
            continue
        data = image.get("inline")
        if not data:
            asset = _download_image(image["src"], page.url)
            data = asset[1] if asset else None
        if not data:
            continue
        try:
            guide = guides.read(data, cache)
        except (ValueError, RuntimeError, OSError):
            continue
        if not _accept_guide(guide, race, page.url, remaining, state):
            continue
        _classify_images(page, race, remaining, state, cache)
        return True
    return False


def _accept_guide(guide, race, url, remaining, state):
    if not guide.title or not guide.venue or guide.date != race["raceDate"]:
        return False
    if not _matches_event(f"대회명 {guide.title} 대회일시 {guide.date} 장소 {guide.venue}", race):
        return False
    payload = state["payload"]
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


def _official_detail(page: Page, race: dict, remaining: set[str], state: dict, cache: dict) -> None:
    base = race["officialUrl"]
    if not _same_site(page.url, base):
        return
    links = _candidate_links(page, remaining, page.url, race)
    notices = (_candidate_links(page, {"giveaway_images"}, page.url, race, specific=True)
               if "giveaway_images" in remaining else [])
    queue = [(None, 0), *((u, 1) for u in links)]
    scheduled = set(links) | {page.url}
    for url, depth in queue:
        if url and urlparse(url).path.lower().endswith(".pdf"):
            if _linked_guide(url, race, remaining, state, cache):
                return
            continue
        if url:
            _goto(page, url, race["slug"])
        if not _related_page(base, page.url):
            continue
        page_text = _page_text(page)
        matched = _matches_event(page_text, race)
        if not matched and (not isinstance(page, Page) or len(page_text) > 1500
                            or not _matched_guide(page, race, remaining, state, cache)):
            if (isinstance(page, Page) and depth in (1, 2) and len(scheduled) < 1 + MAX_SUBPAGES
                    and not re.search(r"대회명|대회일시|20\d\d[.년/-]", page_text)):
                for link in _candidate_links(page, remaining, page.url, race):
                    if link not in scheduled and len(scheduled) < 1 + MAX_SUBPAGES:
                        queue.append((link, depth+1))
                        scheduled.add(link)
            continue
        detail = page.url
        alerts = []
        if isinstance(page, Page):
            alerts = [(link["text"], link["href"]) for link in page.eval_on_selector_all("a[href]", _COLLECT_LINKS_JS)
                      if registration_notices.CHANGE.search(link["text"])
                      and _related_page(detail, link["href"]) and link["href"] != detail][:3]
        state["payload"].update(identity=race["identity"], detailUrl=detail)
        if matched:
            if ("distances" in remaining and re.search("군민|시민할인|지역주민|마니아|매니아|선택형|옵션별", page_text)
                    and len(re.findall(r"[0-9,]{4,}\s*원",page_text)) >= 2):
                try:
                    guide = guides.read_text(page_text, cache)
                    if (_accept_guide(guide, race, detail, remaining, state)
                            and state["payload"].get("distances")):
                        remaining.discard("distances")
                except (ValueError, RuntimeError):
                    logger.warning("선택형 참가비 판독 실패")
                if "distances" in remaining:
                    # Never promote a discount to the public fee on fallback.
                    remaining.discard("distances")
            _harvest(page, race, remaining, state, cache)
        rows = state["payload"].get("distances", [])
        fees = []
        if ("distances" in race["missing"] and not any(r.get("feeOptions") for r in rows)
                and (not rows or not all(r.get("fee") for r in rows))):
            fees = _candidate_links(page, {"fee"}, detail, race, specific=True)
        images = remaining.intersection({"course_images", "giveaway_images"})
        if images:
            children = _candidate_links(page, images, detail, race, specific=True)
            for child in children:
                if not _related_page(detail, child):
                    continue
                _goto(page, child, race["slug"])
                text = _page_text(page)
                if re.search(r"코스\s*(?:안내|지도|도)?\s*준비\s*중|코스는\s*확정되는\s*대로", text):
                    state["report"]["course_images"] = "NOT_ANNOUNCED"
                    continue
                if (_related_page(detail, page.url) and
                        (not re.search(r"대\s*회\s*명|대회일시", text) or _matches_event(text, race))):
                    _harvest(page, race, images, state, cache)
                if not images:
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
                _goto(page, notice, race["slug"])
                text = _compact(_page_text(page))
                if _same_site(page.url, detail) and any(len(p) >= 3 and p in text for p in products):
                    _classify_images(page, race, {"giveaway_images"}, state, cache)
                    if "giveaway" in state["downloads"]:
                        break
        for link in fees:
            if not _related_page(detail, link):
                continue
            _goto(page, link, race["slug"])
            text = _page_text(page)
            if not _related_page(detail, page.url):
                continue
            if re.search(r"대회일(?:시)?\s*[:：]?\s*\d{4}", text) and not re.search(
                r"대회일(?:시)?\s*[:：]?\s*" + _event_date_pattern(race), text,
            ):
                continue
            table = _fee_table(text)
            known = {_course_key(d["name"]) for d in [*rows, *state["existing"]] if d.get("name")}
            if table and known.intersection(_course_key(d["name"]) for d in table):
                combined = {_course_key(row["name"]): row for row in rows}
                combined.update({_course_key(row["name"]): row for row in table})
                state["payload"]["distances"] = list(combined.values())[:20]
                break
        for title, href in alerts:
            _goto(page, href, race["slug"])
            text = page.inner_text("body")[:PAGE_TEXT_LIMIT]
            if (not _related_page(detail, page.url) or title not in text
                    or (re.search("대회명|대회일시", text) and not _matches_event(_WS.sub(" ",text),race))):
                continue
            registration_notices.observe(state["payload"], title, text, page.url, None)
        return


def enrich_race(page: Page, race: dict, cache: dict) -> tuple[dict, dict]:
    """서버에 보낼 관측값과 종류별 이미지 파일을 반환한다."""
    url = race.get("officialUrl") or race.get("sourceUrl")
    race["_report"] = {}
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
        page._race_budget = {"until": time.monotonic() + NAVIGATION_SECONDS, "visits":0, "actions":0}
    _goto(page, url, race["slug"])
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
        return state["payload"], state["downloads"]
    if race.get("identity"):
        _official_detail(page, race, remaining, state, cache)
        return state["payload"], state["downloads"]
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
                _goto(page, sub_url, race["slug"])
                _harvest(page, race, remaining, state, cache)
            except Exception as exc:
                logger.info("  [%s] 하위 페이지 실패 (%s): %s", race["slug"], sub_url, exc)

    return state["payload"], state["downloads"]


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


def _audit_courses(race: dict, dry_run: bool) -> None:
    audit = race["courseAudit"]
    exclude = []
    for index, url in enumerate(audit["urls"]):
        image = _download_image(url, race.get("officialUrl") or url)
        if not image:
            return
        kind = classify_image(image[1], race["title"])
        if kind == "unknown":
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


def field_results(race, payload, uploads, result):
    saved = set(result.get("changed", [])) | {f"{k}_images" for k, files in uploads.items() if files}
    pending = set(result.get("pending", []))
    locked = set(race.get("lockedFields") or [])
    fields = set(race["missing"]) | saved | pending
    statuses = {}
    for field in sorted(fields):
        if field in locked:
            status = "LOCKED"
        elif field in pending:
            status = "PENDING_REVIEW"
        elif field in saved:
            status = "SAVED"
        elif field in race.get("_report", {}):
            status = race["_report"][field]
        elif not payload:
            status = "IDENTITY_INSUFFICIENT"
        elif field in payload:
            status = "UNCHANGED"
        else:
            status = "NO_CANDIDATE"
        statuses[field] = status
    return statuses


def record_result(race, payload, results):
    if not race.get("identity"):
        return
    report = {k: payload[k] for k in ("sources", "notice", "reviewNotices") if k in payload}
    report.update(identity=race["identity"], detailUrl=payload.get("detailUrl", race["officialUrl"]), report=results)
    _patch(race, report)


def run(limit: int | None = None, dry_run: bool = False, race_ids=None) -> dict:
    """잡 1회 실행. 요약 카운트를 반환한다."""
    if not config.ADMIN_SECRET:
        raise RuntimeError("ADMIN_SECRET 미설정 — 환경변수로 지정 필요")
    config.require_llm_key()

    summary = {"total": 0, "filled": 0, "unfilled": 0, "errors": 0}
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
            if race.get("courseAudit"):
                try:
                    _audit_courses(race, dry_run)
                except Exception:
                    logger.exception("[%s] 기존 코스 이미지 재검사 실패", race["slug"])
                if not race["missing"]:
                    continue
            # 대회마다 새 컨텍스트를 쓴다. page 하나를 재사용하면 앞 대회의 지연
            # 리다이렉트(meta refresh 등)가 뒤늦게 발동해 다음 대회의 goto 를
            # "interrupted by another navigation" 으로 가로챈다 — 한 사이트가
            # 다음 대회를 연쇄로 망가뜨리던 실패의 주원인이었다.
            context = browser.new_context(service_workers="block")
            protect_browser(context)
            page = context.new_page()
            try:
                payload, downloads = enrich_race(page, race, cache)
                if not payload and not downloads:
                    if not dry_run:
                        record_result(race, {}, field_results(race, {}, {}, {}))
                    summary["unfilled"] += 1
                    continue
                filled = list(payload)
                for kind, files in downloads.items():
                    filled.append(f"{kind}_images({len(files)})")
                if dry_run:
                    logger.info("  [%s] [dry-run] 채울 필드: %s → %s", race["slug"], filled,
                                json.dumps(payload, ensure_ascii=False)[:200])
                    applied = bool(downloads or set(payload).difference({"identity","detailUrl","sources","notice","reviewNotices"}))
                else:
                    result = _patch(race, payload) if payload else {}
                    for kind, files in downloads.items():
                        _upload_course_images(race["slug"], files, kind, payload if race.get("identity") else None)
                    outcomes = field_results(race, payload, downloads, result)
                    record_result(race, payload, outcomes)
                    applied = "SAVED" in outcomes.values()
                    logger.info("  [%s] 항목별 결과 %s", race["slug"], outcomes)
                summary["filled" if applied else "unfilled"] += 1
            except Exception as exc:
                logger.exception("  [%s] 보강 실패", race.get("slug"))
                summary["errors"] += 1
                if not dry_run:
                    try:
                        record_result(race, {}, {"error": type(exc).__name__})
                    except Exception:
                        logger.warning("결과 기록 실패")
            finally:
                try:
                    context.close()
                except Exception:
                    pass
        browser.close()

    logger.info("=== enrich 완료: %s ===", summary)
    return summary
