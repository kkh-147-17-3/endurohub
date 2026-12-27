"""Discover domestic amateur cycling events from organizers and entry operators."""

from collections.abc import Callable, Iterator
from datetime import date
import re
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag

from .official_calendars import cycling
from .official_source import OfficialPage, allowed_url

HOSTS = {"www.speedagency.kr", "bikelife.cycling.or.kr", "www.thebike.co.kr"}
HOSTS.update({"www.xcworks.com", "www.binggraegranfondo.com", "jtvplus.com"})
_SPEED = "https://www.speedagency.kr/info2.html"
_FEDERATION = "https://bikelife.cycling.or.kr/events/tour/"
_BIKE = "https://www.thebike.co.kr/race/race"
_RACE = re.compile(r"폰도|fondo|MTB|힐클라임|자전거대회|사이클대회|타임트라이얼|생활체육대축전", re.I)
_EXCLUDE = re.compile(r"트레일런|트레일러닝|투어|여행|행진|트레킹|선발전|프로전용|전문선수전용|엘리트전용|MCT\b", re.I)
_DATE = re.compile(r"(?<!\d)(20\d\d)[.-](\d{1,2})[.-](\d{1,2})(?!\d)")
Fetch = Callable[[str], BeautifulSoup]


def _is_race(title: str) -> bool:
    key = "".join(title.split())
    return bool(_RACE.search(key) and not _EXCLUDE.search(key))


def _dates(value: str) -> tuple[str | None, str | None]:
    try:
        days = [date(int(year), int(month), int(day)) for year, month, day in _DATE.findall(value)]
        if len(days) == 1 and (last := re.fullmatch(r"20\d\d\.\d{1,2}\.\d{1,2}-(\d{1,2})", value)):
            days.append(days[0].replace(day=int(last[1])))
    except ValueError:
        return None, None
    if not days or days[-1] < days[0]:
        return None, None
    return days[0].isoformat(), days[-1].isoformat() if len(days) > 1 else None


def _posters(root: Tag, selector: str, url: str) -> tuple[str, ...]:
    images = []
    for img in root.select(selector):
        src = quote(img["src"].strip(), safe="/?=&%:._-")
        try:
            target = urljoin(url, src)
        except ValueError:
            continue
        if allowed_url(target, {urlsplit(url).hostname}) and target not in images:
            images.append(target)
    return tuple(images[:2])


def _speedagency(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    for card in fetch(_SPEED).select(".sposter_container"):
        fields = {}
        for item in card.select(".sposterinfo_flip-card-front li"):
            label, _, value = item.get_text(" ", strip=True).partition(":")
            fields[label.strip()] = value.strip()
        title = fields.get("대회명", "")
        start, end = _dates(fields.get("대회일시", ""))
        link = card.select_one('a[href*="more.html?game_code="]')
        if not start or int(start[:4]) not in years or not link or not _is_race(title):
            continue
        match = re.fullmatch(r"(?:\./)?more\.html\?game_code=([0-9]+)", link["href"])
        if not match:
            continue
        url = urljoin(_SPEED, f"more.html?game_code={match[1]}")
        detail = fetch(url)
        menu = detail.select_one(".moreinfo_qmenu")
        if not menu or title not in menu.get_text(" ", strip=True):
            continue
        buttons = {a.get_text(strip=True) for a in menu.select(".qmenusub a")}
        status = "closed" if {"개인접수마감", "단체접수마감"} <= buttons else "unknown"
        registration_start, registration_end = _dates(fields.get("접수일정", ""))
        text = "\n".join(f"{key}: {value}" for key, value in fields.items())
        # The overview poster carries the actual eligibility rules and individual fee.
        images = _posters(detail, '.moreinfo_container img[src*="up_file/"]', url)
        yield OfficialPage(
            discipline="cycling", organizer="스피드에이전시", title=title, url=url,
            text=f"{text}\n{menu.get_text(' ', strip=True)}", evidence_urls=(_SPEED,),
            event_date=start, event_end_date=end, location=fields.get("대회장소"),
            registration_start=registration_start, registration_end=registration_end,
            status=status, image_urls=images,
        )


def _federation(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    for year in sorted(years, reverse=True):
        listing = f"{_FEDERATION}?sYear={year}"
        for row in fetch(listing).select(".eventList .list .con"):
            link = row.select_one("h4 a[href]")
            period = row.select_one(".date")
            if not link or not period:
                continue
            title = link.get_text(" ", strip=True)
            start, end = _dates(period.get_text(" ", strip=True))
            code = re.search(r"[?&]tourcd=([0-9]+)(?:&|$)", link["href"])
            if not start or int(start[:4]) != year or not _is_race(title) or not code:
                continue
            url = f"{_FEDERATION}info/?mode=info&tourcd={code[1]}"
            detail = fetch(url).select_one(".eventView")
            if not detail or title not in detail.get_text(" ", strip=True):
                continue
            labels = {}
            for item in row.select("p.mt5"):
                label, _, value = item.get_text(" ", strip=True).partition("|")
                labels[label.strip()] = value.strip()
            yield OfficialPage(
                discipline="cycling", organizer=labels.get("주최") or "대한사이클연맹 생활체육",
                title=title, url=url, text=detail.get_text(" ", strip=True), evidence_urls=(listing,),
                event_date=start, event_end_date=end if end != start else None, location=labels.get("장소"),
                image_urls=_posters(detail, '.viewDetail img[src*="/attach/"]', url),
            )


def _thebike(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    # The entry board also advertises tours and third-party links. Only inspect its own race pages.
    for heading in fetch(_BIKE).select("td h4.entry-titles"):
        title = next(heading.stripped_strings, "")
        link = heading.parent.select_one('a[href^="view?r_idx="], a[href^="view.php?r_idx="]')
        if not title or not _is_race(title) or not link:
            continue
        match = re.fullmatch(r"view(?:\.php)?\?r_idx=([0-9]+)", link["href"])
        period = heading.parent.find("p")
        if not match or not period:
            continue
        start, end = _dates(period.get_text(" ", strip=True))
        if not start or int(start[:4]) not in years:
            continue
        url = urljoin(_BIKE, f"view.php?r_idx={match[1]}")
        detail = fetch(url)
        header = detail.select_one("h3.entry-titles")
        if not header or title not in header.get_text(" ", strip=True):
            continue
        text = "\n".join(node.get_text(" ", strip=True) for node in (
            header.parent, *detail.select("#tab_default_1, #tab_default_3, #tab_default_5"),
        ))
        badge = header.find("span")
        status = {"종료": "closed", "접수종료": "closed", "접수중": "open"}.get(
            badge.get_text(strip=True) if badge else "", "unknown",
        )
        yield OfficialPage(
            discipline="cycling", organizer="더바이크", title=title, url=url, text=text,
            evidence_urls=(_BIKE,), event_date=start, event_end_date=end if end != start else None,
            status=status, image_urls=_posters(detail, '#tab_default_1 img[src*="/data/editor/"]', url),
        )


def matches_reviewed_batch(pages, poster, hashes):
    """Revalidate the two operator-reviewed guides just before the December 2026 repair."""
    from hashlib import sha256

    by_url = {page.url: page for page in pages}
    base = "https://www.speedagency.kr/more.html?game_code="
    a, b = by_url.get(base + "119"), by_url.get(base + "120")
    return bool(a and b and a.title == "2027 WINSPACE 공룡나라 그란폰도"
                and a.event_date == "2027-04-03" and a.location == "경상남도 고성군 종합운동장"
                and a.registration_start == a.registration_end == "2026-11-24" and a.status == "closed"
                and b.title == "제13회 여수시장배 여자만 메디오폰도" and b.event_date == "2027-03-27"
                and b.registration_start == "2026-12-10" and b.registration_end == "2026-12-29"
                and "개인참가신청" in b.text and "단체참가신청" in b.text and "접수마감" not in b.text
                and all(not p.event_end_date and len(p.image_urls) == 1
                        and sha256(poster(p.image_urls[0])).hexdigest() == hashes[p.url] for p in (a, b)))


def discover(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    yield from _speedagency(fetch, years)
    yield from _federation(fetch, years)
    yield from _thebike(fetch, years)
    yield from cycling(fetch, years)
