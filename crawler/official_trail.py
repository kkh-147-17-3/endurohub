"""Korean trail organizers' public race pages and linked registration rules."""

import re
from collections.abc import Callable, Iterable, Iterator
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag

from .official_calendars import trail
from .official_source import OfficialPage

HOSTS = {"rocknrun.kr", "ktra.kr", "daegwallyeongrun.com"}
HOSTS.update({"www.osk.run", "korea50k.com", "www.jejutrail.com", "www.jejuoreumtrailrunning.com"})
_ROCK = "https://rocknrun.kr/JTR"
_ROCK_HOME = "https://rocknrun.kr/"
# Only reviewed race and registration pages. Captions can select a race, never supply its URL.
_ROCK_RACES = {
    _ROCK: (("장수트레일레이스", "jangsutrailrace"), "JTR_registration"),
    _ROCK_HOME + "2026NTR_INFO": (("남해트레일레이스", "namhaetrailrace"), "2026NTR_REGISTRATION"),
    _ROCK_HOME + "jangsunighttrail-info": (("장수나이트트레일", "jangsunighttrail"), "JANGSUNIGHTTRAIL-Registration"),
    _ROCK_HOME + "coolvalleytrailrace_info": (("쿨밸리트레일레이스", "coolvalleytrailrace"),
                                             "coolvalleytrailrace_registration"),
    _ROCK_HOME + "YEOSUTRAILRACE_info": (("여수트레일레이스", "진달래트레일레이스", "yeosutrailrace"),
                                         "YEOSUTRAILRACE_registration"),
}
_KTRA = "https://ktra.kr/"
_DGL = "https://daegwallyeongrun.com/ko"
Fetch = Callable[[str], BeautifulSoup]
_DAY = re.compile(r"(\d{4})[년./-]\s*(\d{1,2})[월./-]\s*(\d{1,2})(?!\d)")
_END = re.compile(r"[일.]?\s*(?:\([월화수목금토일]\))?\s*[-–~]\s*(?:(\d{1,2})[월./-]\s*)?(\d{1,2})(?!\d)")
_QUALIFICATION = re.compile(r"만\s*\d+\s*세|누구나|일반부|동호인|참가\s*자격|접수\s*일정|선수\s*전용|엘리트")


def _period(value: str) -> tuple[str | None, str | None]:
    """Accept only explicit years, including Korean same-month ranges such as 6월6일(토)-7일(일)."""
    matches = list(_DAY.finditer(value))
    if not matches:
        return None, None
    try:
        start = date(*map(int, matches[0].groups()))
        if len(matches) > 1:
            end = date(*map(int, matches[1].groups()))
        elif match := _END.match(value, matches[0].end()):
            end = date(start.year, int(match[1] or start.month), int(match[2]))
        else:
            end = start
    except ValueError:
        return None, None
    if end < start:
        return None, None
    return start.isoformat(), end.isoformat() if start != end else None


def _text(node: Tag) -> str:
    return " ".join(node.get_text(" ", strip=True).split())


def _table_fields(soup: BeautifulSoup) -> dict[str, str]:
    fields = {}
    for row in soup.select("main tr"):
        cells = row.find_all(["th", "td"], recursive=False)
        if len(cells) == 2:
            fields.setdefault(_text(cells[0]).replace(" ", ""), _text(cells[1]))
    return fields


def _overview(soup: BeautifulSoup) -> tuple[str, str, str, str]:
    # The Jangsu landing page uses cards. Other Rocknrun and KTRA races use tables.
    heading = soup.select_one(".jx-ttl")
    if heading and soup.select_one("#jx-ov"):
        cards = {_text(key): _text(value) for key in soup.select("#jx-ov small")
                 if (value := key.find_next_sibling("strong"))}
        return _text(heading), cards.get("DATE", ""), cards.get("VENUE", ""), cards.get("REGISTRATION", "")
    fields = _table_fields(soup)
    return (fields.get("대회명", ""), fields.get("대회일정", ""),
            fields.get("대회장소", ""), fields.get("접수일정", ""))


def _evidence(soup: BeautifulSoup) -> str:
    lines = [line for node in soup.select("main") for line in node.stripped_strings]
    # The rules can run to dozens of pages. Preserve eligibility and exceptions beyond the opening summary.
    summary = " ".join(lines)[:1800]
    qualifications = dict.fromkeys(line for line in lines if line not in summary and _QUALIFICATION.search(line))
    return "\n".join([summary, *qualifications])


def _organizer_links(soup: BeautifulSoup, base: str) -> dict[str, str | None]:
    """Pair each race with its own registration tab, avoiding cross-race navigation links."""
    links = {}
    for menu in soup.select("li.depth-02"):
        name = menu.select_one("a")
        if not name or not re.search(r"trail|트레일|SNTR", _text(name), re.I):
            continue
        navigation = {_text(a): urljoin(base, a["href"]) for a in menu.select("a[href]")
                      if re.fullmatch(r"/[\w-]+", a["href"])}
        info = navigation.get("대회안내") or navigation.get("대회개요")
        if info:
            links[info] = next((url for label, url in navigation.items() if label.startswith("참가접수")), None)
    return links


def _imweb_races(fetch: Fetch, years: set[int], base: str, organizer: str, *,
                 only_base: bool = False) -> Iterator[OfficialPage]:
    index = fetch(base)
    links = {} if only_base else _organizer_links(index, base)
    promoted = {}
    if base in _ROCK_RACES:
        links.setdefault(base, _ROCK_HOME + _ROCK_RACES[base][1])
    else:
        # KTRA promotes its current event at the top level, above archived editions.
        for anchor in index.select("li.depth-01 > a[href]"):
            if re.fullmatch(r"\d{4}\s+(?:SNTR|.*트레일.*)", _text(anchor)) and re.fullmatch(r"/\d+", anchor["href"]):
                detail = urljoin(base, anchor["href"])
                if int(_text(anchor)[:4]) in years:
                    links.setdefault(detail, None)
                    promoted[detail] = _text(anchor)
    for url, registration in links.items():
        soup = index if url == base else fetch(url)
        title, period, location, signup = _overview(soup)
        start, end = _period(period)
        if url in promoted and not start:
            # A new edition may have only an image banner and no dated program yet.
            yield OfficialPage("trail_running", organizer, url, promoted[url], "", evidence_urls=(base,))
            continue
        if not title or not start or int(start[:4]) not in years:
            continue
        text = _evidence(soup)
        evidence_urls = ()
        if registration:
            rules = _evidence(fetch(registration))
            # Permanent links may be updated at different times for the next edition.
            if title.replace(" ", "") in rules.replace(" ", ""):
                text += "\n" + rules
                evidence_urls = (registration,)
                if not signup and (match := re.search(r"접수\s*일정\s*:\s*(\d{4}년\s*\d+월\s*\d+일)", rules)):
                    signup = match[1]
        reg_start, reg_end = _period(signup)
        yield OfficialPage(
            discipline="trail_running", organizer=organizer, url=url, title=title,
            text=text, evidence_urls=evidence_urls, event_date=start, event_end_date=end,
            registration_url=registration if evidence_urls else None,
            registration_start=reg_start, registration_end=reg_end, location=location or None,
        )


def _daegwallyeong(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    index = fetch(_DGL)
    paths = dict.fromkeys(a["href"] for a in index.select('a[href^="/ko/races/"]')
                          if "트레일런" in _text(a) and re.fullmatch(r"/ko/races/[\w-]+", a["href"]))
    yield from _series_details(fetch, years, paths)


def _series_details(fetch: Fetch, years: set[int], paths: Iterable[str]) -> Iterator[OfficialPage]:
    for path in paths:
        url = urljoin(_DGL, path)
        page = fetch(url)
        # "지난 대회" cards remain visible even if no upcoming dates are announced.
        info = {_text(label): _text(value) for label in page.select("main dt")
                if (value := label.find_next_sibling("dd"))}
        title = info.get("대회명", "")
        start, end = _period(info.get("일정", ""))
        if "트레일런" not in title or not start or int(start[:4]) not in years:
            continue
        reg_start, reg_end = _period(info.get("접수 기간", ""))
        text = "\n".join(_text(section) for section in page.select("main section")
                         if section.find("h2") and _text(section.h2) in {"다음 대회", "대회 요강"})
        status = "unknown"
        registration = None
        for card in page.select("main article"):
            if card.h3 and _text(card.h3) == title:
                link = card.find_parent("a", href=True) or card.find("a", href=True)
                if link and re.fullmatch(r"https://order\.doortoout\.com/(?:\d+/)*\d+/?", link["href"]):
                    registration = link["href"]
                states = {"접수 중": "open", "접수 마감": "closed", "접수 예정": "upcoming", "매진": "sold_out"}
                status = next((states[line] for line in card.stripped_strings if line in states), "unknown")
        yield OfficialPage(
            discipline="trail_running", organizer="대관령 시리즈", url=url, title=title, text=text,
            event_date=start, event_end_date=end, location=info.get("장소"),
            registration_start=reg_start, registration_end=reg_end, status=status, registration_url=registration,
        )


def _rock_names(value: str) -> set[str]:
    name = re.sub(r"[\s_-]+", "", value.casefold())
    matches = {url for url, (aliases, _) in _ROCK_RACES.items() if any(alias in name for alias in aliases)}
    if re.search(r"(?<![a-z])jtr(?![a-z])", value, re.I):
        matches.add(_ROCK)
    return matches


def _seasons(value: str) -> set[str]:
    return {season for season, pattern in (("spring", r"spring|스프링|봄"), ("fall", r"fall|autumn|가을"))
            if re.search(pattern, value, re.I)}


def _rock_target(targets: set[str], caption: str, fetch: Fetch) -> str | None:
    """Resolve a multi-race menu with independent name and edition evidence."""
    caption = re.sub(r"(?:https?://|www\.|rocknrun\.kr)\S*", "", caption, flags=re.I)
    names = _rock_names(caption)
    if len(names) != 1 or not names <= targets:
        return None
    # An untracked second race in the same menu must not make the one known name look unique.
    if re.search(r"캐니크로스|canicross|포레스티벌|레드푸드레이스|redfoodrace|장수트레일투어|jangsutrailtour",
                 re.sub(r"\s+", "", caption.casefold())):
        return None
    target = names.pop()
    title, period, _, _ = _overview(fetch(target))
    start, end = _period(period)
    if not start or _rock_names(title) != {target}:
        return None

    # Registration can open in the preceding year. It is not evidence of an event date.
    title_years = set(re.findall(r"(?<!\d)20\d{2}(?!\d)", title))
    years, dates = set(), set()
    for line in caption.splitlines():
        if _rock_names(line):
            years.update(re.findall(r"(?<!\d)20\d{2}(?!\d)", _DAY.sub("", line)))
        if _DAY.search(line):
            if re.search(r"접수|신청|모집|오픈|등록|registration", line, re.I) and not _rock_names(line):
                continue
            dates.add(_period(line))
    if (title_years | years) - {start[:4]}:
        return None
    if not dates and not years:
        return None
    if any(day != start or (last and last != end) for day, last in dates):
        return None
    season, mentioned = _seasons(title), _seasons(caption)
    if len(season) > 1 or (mentioned and season != mentioned) or (season and not mentioned and not dates):
        return None
    return target


def landing_target(url: str, fetch: Fetch, caption: str = "") -> str | None:
    """A homepage can designate one race even when navigation lists other editions."""
    if url == _ROCK_HOME:
        labels = {"대회안내", "대회개요"}
        allowed = set(_ROCK_RACES)
    elif url in {_DGL, "https://daegwallyeongrun.com/"}:
        labels = {"대회페이지에서자세히보기"}
        allowed = {_DGL + "/races/go-winter", _DGL + "/races/go-summer"}
    else:
        return url
    soup = fetch(url)
    for hidden in soup.select("noscript, [hidden], [aria-hidden=true]"):
        hidden.decompose()
    try:
        targets = {urljoin(url, anchor["href"]) for anchor in soup.select("a[href]")
                   if _text(anchor).replace(" ", "") in labels}
    except ValueError:
        return None
    if len(targets) > 1:
        return _rock_target(targets, caption, fetch) if url == _ROCK_HOME else None
    if targets and targets <= allowed:
        return targets.pop()
    return url


def linked_race(url: str, fetch: Fetch, years: set[int]) -> OfficialPage | None:
    if url in _ROCK_RACES:
        return next(_imweb_races(fetch, years, url, "락앤런", only_base=True), None)
    if url in {_DGL + "/races/go-winter", _DGL + "/races/go-summer"}:
        return next(_series_details(fetch, years, [url]), None)
    return None


def discover(fetch: Fetch, years: set[int]) -> Iterator[OfficialPage]:
    yield from _imweb_races(fetch, years, _ROCK, "락앤런")
    yield from _daegwallyeong(fetch, years)
    yield from _imweb_races(fetch, years, _KTRA, "대한트레일런협회")
    yield from trail(fetch, years)
