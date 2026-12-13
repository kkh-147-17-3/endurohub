"""Read public swimming registration extensions separately from original, often stale, guides."""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import quote, urljoin, urlsplit

from .official_source import OfficialFetcher
from .official_swimming import _detail_url, _text

_JEJU = "https://www.kjaq.kr/21"
_NATIONAL = "https://www.korswim.co.kr/41"
_SEA = "https://akows.com/s5p1"
_TARGETS = {_JEJU: ("41",), _NATIONAL: ("11", "15"), _SEA: ("gcathp5",)}
_KST = timezone(timedelta(hours=9))
_MAX_DETAILS = 12
_MAX_PAGES = 5


@dataclass(frozen=True)
class SwimmingNotice:
    url: str
    title: str
    text: str
    posted_at: str | None
    registration_end: str | None
    previous_end: str | None = None
    target_urls: tuple[str, ...] = ()
    event_date: str | None = None
    division: str = ""
    reason: str = ""
    deadline: str | None = None
    previous_deadline: str | None = None


# A swimming competition can have separate payment, refund, entry and event dates.
# Require a registration extension headline and an explicit, adjacent deadline label.
_REGISTRATION = r"(?:참가신청|참가접수|접수|신청)"
_CHANGE = r"(?:연장|변경|수정|정정|단축)"
_HEADLINE = re.compile(
    rf"{_REGISTRATION}(?:기간|기한|마감|일자|일시|일정|마감일|기간을|기간이|마감기한){{0,2}}{_CHANGE}"
    rf"|{_CHANGE}(?:된)?{_REGISTRATION}|(?:대회|참가요강).*기간연장"
)
_EXCLUDE = re.compile(r"환불|입금|납부|서류제출|선수등록|훈련|강습|심판|지원자|채용|강좌|자원봉사|공모|선발")
_OTHER = r"환불|입금|납부|서류제출|선수등록|대회일|경기일|대회기간|행사일|취소기한|대진표|경기안내"
_SCOPE = re.compile(rf"{_REGISTRATION}|{_OTHER}")
_DIVISION = re.compile(
    rf"((?:일반|유아|유치|초등|중등|고등|대학|학생|성인|동호인|선수|마스터즈|남자|여자)부"
    rf"|(?:경영|원영|오리발(?:수영)?|성인)(?:\d+(?:\.\d+)?(?:km|m))?|\d+(?:\.\d+)?(?:km|m)부문)"
    rf"(?:부문|종목|참가자)?(?:만|한정|에한해|대상|의)?(?:{_REGISTRATION}|마감|연장|변경전|변경후)", re.I,
)
_OLD = r"(?:변경전|연장전|정정전|수정전|단축전|당초|기존)(?:마감일?|접수기간|신청기간|기한)?"
_NEW = rf"(?:변경후|연장후|정정후|수정후|단축후|최종마감일?|연장기한|연장마감일?|변경된마감일?|{_REGISTRATION}(?:기간|기한|마감일?)?{_CHANGE})"
_LABEL = re.compile(rf"(?P<old>{_OLD})|(?P<new>{_NEW})|(?P<plain>{_REGISTRATION}(?:기간|기한|마감일?)?)")
_EVENT = re.compile(r"(?:대회|행사|경기)(?:일시|일정|일자|기간|일)|개최일(?:시)?|(?<![가-힣])일자[:：]")
_STAMP = re.compile(
    r"(?:(?P<year>20\d{2})[년./-])?(?P<month>\d{1,2})[월./-](?P<day>\d{1,2})(?!\d)"
    r"[일.]?(?:\([월화수목금토일](?:요일)?\))?(?:(?P<ampm>오[전후])?(?P<hour>\d{1,2})"
    r"(?::(?P<minute>\d{2})(?!\d)|시(?:(?P<mins>\d{1,2})분)?))?"
)
_YEAR = re.compile(r"(?<!\d)20\d{2}(?!\d|[./-]\s*\d)")
_LIST_DATE = re.compile(r"(20\d\d)(?:\s+|[./-])(\d{1,2})[./-](\d{1,2})(?!\d)")


def _stamp(match: re.Match, default_year: int | None) -> str | None:
    if not (match["year"] or default_year):
        return None
    try:
        day = date(int(match["year"] or default_year), int(match["month"]), int(match["day"]))
        if not match["hour"]:
            return day.isoformat()
        hour = int(match["hour"])
        if match["ampm"]:
            if not 1 <= hour <= 12:
                return None
            hour = hour % 12 + (12 if match["ampm"] == "오후" else 0)
        minute = int(match["minute"] or match["mins"] or 0)
        return datetime(day.year, day.month, day.day, hour, minute, tzinfo=_KST).isoformat()
    except ValueError:
        return None


def _deadlines(compact: str, year: int | None, *, correction: bool,
               rollover: bool) -> tuple[str | None, str | None, str]:
    old: set[str] = set()
    new: set[str] = set()
    cursor = 0
    scope = ""
    # Flattened table headings and ranges do not establish which end belongs to which column.
    invalid = bool(re.search(rf"{_OLD}[:：]?{_NEW}", compact))
    # A Jeju notice can append unrelated sections after the actual change.
    for label in _LABEL.finditer(compact):
        for prior in _SCOPE.finditer(compact, cursor, label.start()):
            scope = prior[0]
        cursor = label.start()
        if label["plain"] is None and scope and re.fullmatch(_OTHER, scope) and not re.search(_REGISTRATION, label[0]):
            continue
        tail = compact[label.end():].lstrip(":：-~∼→을를이은는")
        first = _STAMP.match(tail)
        if not first:
            continue
        default_year = year + 1 if year and rollover and int(first["month"]) == 1 else year
        stamp = _stamp(first, default_year)
        suffix = tail[first.end():]
        if not stamp or re.match(r"(?:오[전후]|\d{1,2}:|시|분)", suffix):
            invalid = True
            continue
        # A lone original application range is not a correction.
        if label["plain"] and not re.match(r"(?:까지|로|으로)?(?:접수)?(?:연장|변경|수정|정정|단축)", suffix):
            continue
        if re.match("[~∼-]", suffix):
            invalid = True
            continue
        (old if label["old"] else new).add(stamp)
    previous = next(iter(old)) if len(old) == 1 else None
    if invalid or len(old) > 1 or len(new) > 1:
        return None, previous, "접수 변경 공지의 마감 날짜 또는 시각이 불명확합니다."
    if not new:
        return None, previous, "접수 연장 공지에서 변경 후 마감일을 확인하지 못했습니다."
    effective = next(iter(new))
    if previous and previous[:10] == effective[:10] and (len(previous) == 10 or len(effective) == 10):
        return None, previous, "같은 날짜의 마감 변경은 변경 전후 시각이 모두 필요합니다."
    if previous and (previous == effective or (previous > effective and not correction)):
        return None, previous, "변경 후 마감이 이전 마감보다 늦은지 확인이 필요합니다."
    return effective, previous, ""


def parse_notice(*, url: str, title: str, text: str, posted_at: str | None,
                 target_urls: tuple[str, ...] = ()) -> SwimmingNotice:
    """Retain source evidence even when a correction cannot be applied without human review."""
    compact = re.sub(r"(?<=\d)\s+(?=\d{1,2}(?:시|:))", "일", text)
    compact = re.sub(r"\s+", "", compact)
    headline = re.sub(r"\s+", "", title)
    year = int(posted_at[:4]) if posted_at else None
    dates = set()
    for label in _EVENT.finditer(compact):
        if start := _STAMP.match(compact[label.end():].lstrip(":：")):
            if event := _stamp(start, None):
                dates.add(event[:10])
    event_date = next(iter(dates)) if len(dates) == 1 else None
    event_years = set(map(int, _YEAR.findall(title)))
    if event_date:
        event_years.add(int(event_date[:4]))
    rollover = bool(posted_at and year and posted_at[5:7] == "12" and event_years == {year + 1})
    correction = bool(re.search(r"정정|단축|수정|변경", headline) and "연장" not in headline)
    deadline, previous, reason = _deadlines(headline + "\n" + compact, year, correction=correction, rollover=rollover)
    divisions = tuple(dict.fromkeys(_DIVISION.findall(headline + "\n" + compact)))
    if not posted_at:
        reason = "접수 변경 공지의 게시일을 확인하지 못했습니다."
    elif len(dates) > 1:
        reason = "접수 변경 공지의 대회 날짜가 여러 개입니다."
    elif deadline and (deadline[:10] < posted_at[:10] or (event_date and deadline[:10] > event_date)
                       or (len(deadline) > 10 and len(posted_at) > 10 and deadline < posted_at)):
        reason = "변경 후 마감일이 공지 게시일 또는 대회일과 맞지 않습니다."
    if reason:
        deadline = None
    return SwimmingNotice(
        url=url, title=title, text=text, posted_at=posted_at, target_urls=target_urls,
        event_date=event_date, division=", ".join(divisions), reason=reason,
        deadline=deadline, previous_deadline=previous,
        registration_end=deadline[:10] if deadline else None, previous_end=previous[:10] if previous else None,
    )


def _listing_date(row, board: str) -> str | None:
    if board == _NATIONAL:
        field = row.select_one(".s11-txt1")
    elif board == _SEA:
        field = row.select_one("td.time")
    else:
        field = row.select_one("td.jeju-list__cell--sbj ~ td")
    match = _LIST_DATE.fullmatch(_text(field))
    if not match:
        return None
    try:
        day = date(*map(int, match.groups()))
        if field and (time := re.fullmatch(r"(\d{2}):(\d{2})", field.get("title", ""))):
            return datetime(day.year, day.month, day.day, *map(int, time.groups()), tzinfo=_KST).isoformat()
        return day.isoformat()
    except ValueError:
        return None


def _rows(soup, board: str):
    if board == _JEJU:
        rows, anchor = "tr.jeju-list__tr", "td.jeju-list__cell--sbj a[href]"
    elif board == _SEA:
        rows, anchor = "table.bd_lst tbody tr", "td.title a.hx[href]"
    else:
        rows, anchor = "li.board_list_con", "a[href]:has(h2)"
    for row in soup.select(rows):
        link = row.select_one(anchor)
        if not link or not (url := _detail_url(board, link["href"])):
            continue
        title = _text(link.select_one("h2") or link)
        yield url, title, _listing_date(row, board)


def _targets(body, board: str) -> tuple[str, ...]:
    if not body:
        return ()
    targets = {}
    for link in body.select("a[href]"):
        for route in _TARGETS[board]:
            if url := _detail_url(urljoin(board, "/" + route), link["href"]):
                targets[url] = None
    return tuple(targets)


def _board_notices(fetch: OfficialFetcher, board: str, years: set[int]) -> Iterator[SwimmingNotice]:
    # The national board publishes hundreds of unrelated notices every year. Use its title search.
    searches = [f"{board}?sfl=wr_subject&stx={quote(term)}" for term in ("연장", "변경", "정정", "단축")] if board == _NATIONAL else [board]
    seen = set()
    posted_years = years | {year - 1 for year in years}
    for search in searches:
        page_url = search
        for page in range(1, _MAX_PAGES + 1):
            soup = fetch(page_url)
            published = set()
            for url, title, posted_at in _rows(soup, board):
                if posted_at:
                    posted = int(posted_at[:4])
                    published.add(posted)
                    if posted not in posted_years:
                        continue
                compact = re.sub(r"\s+", "", title)
                if url in seen or not _HEADLINE.search(compact) or _EXCLUDE.search(compact):
                    continue
                if (named := set(map(int, _YEAR.findall(title)))) and not named.intersection(years):
                    continue
                if len(seen) >= _MAX_DETAILS:
                    fetch.issues.append({"source_url": board, "message": "수영 접수 변경 공지 상세 조회 한도 초과"})
                    return
                seen.add(url)
                document = fetch(url)
                body = document.select_one("article .xe_content" if board == _SEA else "#bo_v_con")
                notice = parse_notice(url=url, title=title, text=_text(body), posted_at=posted_at,
                                      target_urls=_targets(body, board))
                if notice.event_date and int(notice.event_date[:4]) not in years:
                    continue
                yield notice
            if published and max(published) < min(posted_years):
                break
            page_url = f"{search}{'&' if '?' in search else '?'}page={page + 1}"
            parts = urlsplit(page_url)
            routes = {page_url, f"{parts.path}?{parts.query}", f"?{parts.query}"}
            if not any(a["href"] in routes for a in soup.select("a[href*='page=']")):
                break
        else:
            fetch.issues.append({"source_url": board, "message": "수영 접수 변경 공지 목록 조회 한도 초과"})


def discover_notices(fetch: OfficialFetcher, years: set[int], *, hosts: set[str] | None = None
                     ) -> Iterator[SwimmingNotice]:
    """Read only configured public board routes. Do not follow links from the notice body."""
    if not years:
        return
    for board in _TARGETS:
        if hosts is None or urlsplit(board).hostname in hosts:
            yield from _board_notices(fetch, board, years)
