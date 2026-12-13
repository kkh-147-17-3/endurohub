"""Read the public race information behind a link, without relying on a dated caption."""

from dataclasses import dataclass
import re
from unicodedata import normalize
from urllib.parse import parse_qs, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .instagram_links import normalize_link, source_info
from .instagram_official import _period
from .official_source import OfficialFetcher, OfficialPage


_GUIDE = re.compile(r"(?:대회|행사|참가|신청|모집|접수|참가접수|참가신청)(?:요강|개요|안내|정보|자격|규정)|RaceInfo|Overview", re.I)
_SIGNUP = re.compile(r"(?:참가|개인|일반)?(?:신청|접수|등록)(?:하기|바로가기)?|Register", re.I)
_POSTER = re.compile(r"포스터|요강|참가안내|대회안내|poster|race[_-]?info|/up_file/|/attach/|/data/editor/", re.I)
_DECORATION = re.compile(r"logo|icon|sprite|sponsor|blank|pixel|로고|협찬|배너광고", re.I)
_STATUS = {"접수마감": "closed", "접수종료": "closed", "정원마감": "sold_out", "접수중": "open", "접수예정": "upcoming"}
_REGISTRATION = re.compile(
    r"(?:접수|신청|모집)\s*(?:기간|일정)\s*[:：]?\s*(20\d{2}[\d년월화수목금토일./~–():\s-]{4,78})"
)
_WEB_ADDRESS = re.compile(r"(?:https?://|www\.)\S+", re.I)
_YEAR = re.compile(r"(?<!\d)20\d{2}(?!\d)")
_EDITION = re.compile(r"제\s*(\d+)\s*회")
_SPORTS = {
    "triathlon": r"트라이애슬론|철인3종|triathlon|아이언맨|ironman",
    "duathlon": r"듀애슬론|듀에슬론|duathlon",
    "aquathlon": r"아쿠아슬론|아쿠아애슬론|aquathlon",
    "trail_running": r"트레일|trail|산악마라톤",
    "cycling": r"사이클|자전거|폰도|fondo|mtb|cycling",
    "swimming": r"수영|오픈워터|스위밍|swimming",
    "marathon": r"마라톤|marathon|러닝|기부런",
}


def _compact(value: str) -> str:
    return "".join(normalize("NFKC", value).casefold().split())


def _discipline(title: str, sports: set[str]) -> str | None:
    found = {sport for sport, pattern in _SPORTS.items() if re.search(pattern, _compact(title))}
    if "trail_running" in found:
        found.discard("marathon")
    if found and found.isdisjoint(sports):
        return None
    possible = found or sports
    return next(iter(possible)) if len(possible) == 1 else ""


def _registration(text: str) -> tuple[str | None, str | None, bool]:
    # Only compare complete ranges. An isolated deadline is not an opening date.
    windows = set()
    for value in _REGISTRATION.findall(text):
        dates = _period("대회일시 " + value)
        if dates and dates[1]:
            windows.add(dates)
    if len(windows) != 1:
        return None, None, len(windows) > 1
    start, end = windows.pop()
    return start, end, False


def _same_site(base: str, href: str) -> str | None:
    if not href or href.startswith("#") or "\\" in href:
        return None
    try:
        target = normalize_link(urljoin(base, href))
    except ValueError:
        return None
    if target and target != base and urlsplit(target).hostname == urlsplit(base).hostname:
        return target
    return None


def _guide_matches_url(base: str, detail: str) -> bool:
    left, right = urlsplit(base), urlsplit(detail)
    first, second = parse_qs(left.query), parse_qs(right.query)
    for key in ("tourcd", "game_code", "r_idx", "wr_id", "idx", "id", "no", "seq", "sYear"):
        if key in first and second.get(key) != first[key]:
            return False
    years = _YEAR.findall(left.path)
    return not years or not _YEAR.search(right.path) or years == _YEAR.findall(right.path)


def _title(soup: BeautifulSoup, main: Tag, organizer: str) -> str | None:
    names = set()
    for key in main.select("tr > th, tr > td:first-child, dt"):
        if _compact(key.get_text()).rstrip(":") in {"대회명", "행사명"}:
            if value := key.find_next_sibling(["td", "dd"]):
                names.add(value.get_text(" ", strip=True))
    if len(names) > 1:
        return None
    if names:
        return names.pop()
    headings = {h.get_text(" ", strip=True) for h in main.select("h1")}
    if len(headings) > 1:
        return None
    for tag in (main.select_one("h1, .jx-ttl"), soup.select_one('meta[property="og:title"]'), soup.title):
        if tag:
            title = str(tag.get("content") or tag.get_text(" ", strip=True)).strip()
            for part in re.split(r"\s+[|>·]\s+", title):
                name = _compact(part)
                if (name and len(part) <= 200 and name != _compact(organizer) and not _GUIDE.fullmatch(name)
                        and not _SIGNUP.fullmatch(name) and name not in {"홈", "home", "메인", "공지사항"}):
                    return part
    return ""


@dataclass
class _Content:
    title: str
    text: str
    images: list[str]
    signup: str | None
    guides: list[str]
    statuses: set[str]
    dates: tuple[str, str | None] | None


def _read(soup: BeautifulSoup, url: str, organizer: str) -> _Content | None:
    for tag in soup.select("script, style, form, noscript, iframe, footer, aside, [hidden], [aria-hidden=true]"):
        tag.decompose()
    for tag in soup.select("[style]"):
        if tag.attrs and "display:none" in _compact(str(tag.get("style", ""))):
            tag.decompose()
    guides: dict[str, set[str]] = {}
    signups = set()
    for anchor in soup.select("a[href]"):
        label = _compact(anchor.get_text(" ", strip=True))
        if not (_GUIDE.fullmatch(label) or _SIGNUP.fullmatch(label)):
            continue
        link = _same_site(url, str(anchor["href"]))
        if link and _guide_matches_url(url, link):
            if _GUIDE.fullmatch(label):
                guides.setdefault(label, set()).add(link)
            else:
                signups.add(link)
    # Repeated labels pointing to different races usually belong to a site-wide menu.
    details = [next(iter(links)) for links in guides.values() if len(links) == 1]
    for tag in soup.select("header, nav"):
        tag.decompose()
    main = soup.select_one("main, [role=main]") or soup.body or soup
    title = _title(soup, main, organizer)
    if title is None:
        return None
    title = _WEB_ADDRESS.sub("", title).strip()
    text = _WEB_ADDRESS.sub("", "\n".join(main.stripped_strings)).strip()
    statuses = {_STATUS[_compact(label)] for label in main.stripped_strings if _compact(label) in _STATUS}
    # A missing date can be supplied by a poster, but conflicting editions must never be mixed.
    dates = _period(text)
    if not dates and len(re.findall(r"(?:대회|행사)\s*(?:일시|일정|기간|일자|일)\s*[:：]?\s*20\d\d", text)) > 1:
        return None
    if dates and _YEAR.search(title) and dates[0][:4] not in _YEAR.findall(title):
        return None
    images = []
    candidates = main.select("img")
    for img in [*candidates, *soup.select('meta[property="og:image"]')]:
        src = str(img.get("data-src") or img.get("src") or img.get("content") or "")
        if not re.search(r"\.(?:jpe?g|png|webp)(?:$|[?#])", src, re.I):
            continue
        hint = src + " " + str(img.get("alt", ""))
        standalone = img.name == "img" and len(candidates) == 1 and len(text) <= 200
        if _DECORATION.search(hint) or not (_POSTER.search(hint) or standalone):
            continue
        target = _same_site(url, src)
        if target and target not in images:
            images.append(target)
            if len(images) == 2:
                break
    if not text and not images and not details:
        return None
    return _Content(title, text, images, next(iter(signups)) if len(signups) == 1 else None,
                    list(dict.fromkeys(details)), statuses, dates)


def _same_race(first: _Content, other: _Content) -> bool:
    # Match the edition first so the caller can flag conflicting schedules for review.
    if not first.title:
        # A generic landing screen can point to a single named event guide.
        return bool(other.title and len(first.guides) == 1 and not first.dates and not first.images)
    if not other.title:
        return _compact(first.title) in _compact(other.text)
    for pattern in (_YEAR, _EDITION):
        a, b = pattern.findall(first.title), pattern.findall(other.title)
        if a and b and a != b:
            return False
    for page, guide in ((first, other), (other, first)):
        if page.dates and _YEAR.search(guide.title) and page.dates[0][:4] not in _YEAR.findall(guide.title):
            return False

    def event_name(title: str) -> str:
        title = _EDITION.sub("", _YEAR.sub("", title))
        return _GUIDE.sub("", _compact(title)).strip("-:|·")

    name = event_name(first.title)
    return bool(name and name == event_name(other.title))


def read_link_page(url: str, organizer: str, sports: set[str], fetch: OfficialFetcher) -> OfficialPage | None:
    """Follow only direct same-site guides, leaving unconfirmed fields for official assessment."""
    root = normalize_link(url)
    if not root or not (info := source_info(root)):
        return None
    choices = sports.intersection(info[1])
    if not choices:
        return None
    first = _read(fetch(root), root, organizer)
    if not first:
        return None
    evidence = []
    images = list(first.images)
    statuses = set(first.statuses)
    texts = [first.text[:14000]]
    title, dates, signup = first.title, first.dates, first.signup
    for guide in first.guides[:2]:
        found = source_info(guide)
        if not found or not choices.intersection(found[1]):
            continue
        other = _read(fetch(guide), guide, organizer)
        if not other:
            continue
        if not _same_race(first, other):
            continue
        if dates and other.dates and dates != other.dates:
            return None
        title = title or other.title
        evidence.append(guide)
        statuses.update(other.statuses)
        texts.append(other.text[:6800])
        images.extend(other.images)
        signup = signup or other.signup
        dates = dates or other.dates
    discipline = _discipline(title, set(info[1]))
    if discipline is None or (discipline and discipline not in choices):
        return None
    start, end = dates or (None, None)
    if start and _YEAR.search(title) and start[:4] not in _YEAR.findall(title):
        return None
    text = "\n".join(texts)
    reg_start, reg_end, conflicting_windows = _registration(text)
    return OfficialPage(
        discipline=discipline, organizer=organizer, url=root, title=title, text=text,
        registration_start=reg_start, registration_end=reg_end,
        registration_conflict=conflicting_windows or len(statuses) > 1,
        status=next(iter(statuses)) if len(statuses) == 1 else "unknown",
        event_date=start, event_end_date=end, registration_url=signup, evidence_urls=tuple(evidence),
        image_urls=tuple(dict.fromkeys(images))[:2],
    )
