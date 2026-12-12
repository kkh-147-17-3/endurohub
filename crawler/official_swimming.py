"""Native registration and program boards for amateur pool and open-water races."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
import re
from urllib.parse import urljoin, urlsplit

from .official_source import OfficialPage

HOSTS = {"www.korswim.co.kr", "www.kjaq.kr", "akows.com"}
_SEA = "https://akows.com/gcathp5"
_NOTICES = "https://akows.com/s5p1"
_APPLICATIONS = "https://www.korswim.co.kr/15"
_PROGRAMS = "https://www.korswim.co.kr/11"
_JEJU = "https://www.kjaq.kr/41"
_AMATEUR = re.compile(r"마스터[즈스]|동호인|생활체육|일반부|아마추어")
_EXCLUDE = re.compile(r"선발|국가대표|강습|심판|교육|수구|다이빙|아티스틱|번외경기|테스트|전문선수|엘리트")
_DIVISION = re.compile(r"\(\s*(?:경영|원영|오리발)[^()]*\)\s*$")
_DATE = re.compile(r"(\d{4})[.\-]\s*(\d{1,2})[.\-]\s*(\d{1,2})")
_STATUS = {
    "신청마감": "closed", "접수마감": "closed", "모집마감": "closed",
    "접수중": "open", "신청중": "open", "모집중": "open",
    "접수예정": "upcoming", "신청예정": "upcoming", "모집예정": "upcoming",
}


def _text(tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).split()) if tag else ""


def _period(raw: str) -> tuple[str | None, str | None]:
    try:
        days = [date(int(y), int(m), int(d)) for y, m, d in _DATE.findall(raw)]
    except ValueError:
        return None, None
    if not days or days[-1] < days[0]:
        return None, None
    return days[0].isoformat(), days[-1].isoformat() if len(days) > 1 else None


def _detail_url(board: str, href: str) -> str | None:
    # Only canonical board item URLs. A pager or tracking query must not change identity.
    try:
        target = urlsplit(urljoin(board, href))
    except ValueError:
        return None
    url = f"{target.scheme}://{target.netloc}{target.path}"
    return url if re.fullmatch(re.escape(board) + r"/\d+", url) else None


def _listings(fetch, board: str, years: set[int]) -> Iterator[OfficialPage]:
    regional = board == _JEJU
    seen = set()
    url = board
    for page in range(1, 6):
        soup = fetch(url)
        page_years = set()
        for row in soup.select("tbody tr.jeju-list__tr" if regional else "li.board_list_con"):
            link = row.select_one(".jeju-list__tit a[href]" if regional else "a[href]:has(h2)")
            if not link:
                continue
            detail = _detail_url(board, link["href"])
            if not detail or detail in seen:
                continue
            seen.add(detail)
            raw = _text(row)
            race_period = re.search(r"대회\s*(?:기간|일)\s*:?\s*(\d{4}.*)", raw)
            if not race_period:
                continue
            start, end = _period(race_period[1])
            if not start:
                continue
            year = int(start[:4])
            page_years.add(year)
            title = _text(link if regional else link.select_one("h2"))
            compact = title.replace(" ", "")
            if year not in years or _EXCLUDE.search(compact) or not _AMATEUR.search(compact):
                continue
            if not re.search(r"수영|경영|오픈워터|스위밍", compact):
                continue
            period = re.search(r"(?:접수|신청)\s*기간(.*?)대회\s*(?:기간|일)", raw)
            opens, closes = _period(period[1]) if period else (None, None)
            status = _text(row.select_one(".jeju-list__sort" if regional else ".s15-txt3"))
            location = _text(row.select_one(".jeju-list__cate--loca" if regional else ".s11-txt2 a span"))
            yield OfficialPage(
                discipline="swimming", organizer="제주특별자치도수영연맹" if regional else "대한수영연맹",
                url=detail, title=title, text=raw, event_date=start, event_end_date=end if end != start else None,
                registration_start=opens, registration_end=closes, location=location.lstrip("- ") or None,
                status=_STATUS.get(status.replace(" ", ""), "unknown"),
            )
        if not page_years or max(page_years) < min(years):
            break
        url = f"{board}?page={page + 1}"
        if not soup.select_one(f'a[href$="{urlsplit(url).path}?page={page + 1}"]'):
            break


def _key(page: OfficialPage) -> tuple[str | None, str]:
    return page.event_date, _DIVISION.sub("", page.title).replace(" ", "")


def _sea_schedule(page: OfficialPage, notices, fetch) -> OfficialPage | None:
    # Newest notice first. A postponement may supersede an earlier cancellation.
    if not page.event_date:
        return None
    original = date.fromisoformat(page.event_date)
    name = re.sub(r"^제\d+회", "", page.title.replace(" ", ""))
    for row in notices:
        link = row.select_one("td.title a.hx[href]")
        headline = _text(link)
        compact = headline.replace(" ", "")
        if not re.search(r"연기|일정변경|개최불가|대회취소", compact):
            continue
        if not _text(row.select_one("td.time")).startswith(str(original.year)):
            continue
        # The announcements may omit the edition or the end of the place name.
        place = re.sub(r"^제\d+회", "", compact.split("바다수영")[0])
        if not place or not name.startswith(place):
            continue
        notice = _detail_url(_NOTICES, link["href"])
        dates = re.findall(r"(?:(\d{1,2})월)?(\d{1,2})일", compact)
        if notice and len(dates) == 2 and not page.event_end_date and not re.search(r"취소|불가|검토|예정|미정", compact):
            old, new = dates
            if old[0] and int(old[0]) == original.month and int(old[1]) == original.day:
                try:
                    revised = original.replace(month=int(new[0] or original.month), day=int(new[1]))
                except ValueError:
                    revised = None
                if revised and revised > original:
                    return replace(
                        page, event_date=revised.isoformat(), evidence_urls=(notice,),
                        text=f"변경 공지: {headline}\n변경된 대회일: {revised}\n변경 전 요강:\n{page.text}",
                    )
        fetch.issues.append({"source_url": notice or page.url, "message": f"수영 대회 일정 재확인 필요: {headline}"})
        return None
    return page


def _sea_races(fetch, years: set[int]) -> Iterator[OfficialPage]:
    listings = fetch(_SEA).select("ol.bd_lst > li")
    if not listings:
        return
    notices = fetch(_NOTICES).select("table.bd_lst tbody tr")
    if not notices:
        fetch.issues.append({"source_url": _NOTICES, "message": "바다수영 대회 변경 공지 확인 실패"})
        return
    for row in listings:
        title = _text(row.select_one("h3"))
        link = row.select_one("a.hx[href]")
        url = _detail_url(_SEA, link["href"]) if link else None
        if not url or not title or _EXCLUDE.search(title.replace(" ", "")):
            continue
        fields = {str(item.find(string=True)).strip(): _text(item.b) for item in row.select(".info span.itm")}
        period = fields.get("일자", "")
        # The second date is often abbreviated as MM-DD.
        period = re.sub(r"~\s*(?=\d{1,2}-)", f"~ {period[:4]}-", period)
        start, end = _period(period)
        if not start or int(start[:4]) not in years:
            continue
        if not end and "~" in period:
            fetch.issues.append({"source_url": url, "message": "바다수영 대회 종료일 확인 필요"})
            continue
        opens, closes = _period(fields.get("접수", ""))
        body = _text(fetch(url).select_one("article .xe_content"))
        if not body:
            fetch.issues.append({"source_url": url, "message": "바다수영 대회 참가 요강 확인 실패"})
            continue
        page = OfficialPage(
            discipline="swimming", organizer="한국바다수영협회", url=url, title=title,
            text=f"{title}\n{_text(row.select_one('.info'))}\n{body}",
            event_date=start, event_end_date=end if end != start else None,
            registration_start=opens, registration_end=closes, location=fields.get("장소"),
        )
        verified = _sea_schedule(page, notices, fetch)
        if verified:
            yield verified


def discover(fetch, years: set[int]) -> Iterator[OfficialPage]:
    """Combine separate swim division applications with their single federation announcement."""
    programs = {_key(page): page for page in _listings(fetch, _PROGRAMS, years)}
    by_url = {program.url: key for key, program in programs.items()}
    entries = defaultdict(list)
    for application in _listings(fetch, _APPLICATIONS, years):
        body = fetch(application.url).select_one("#bo_v_con")
        key = _key(application)
        if body:
            for link in body.select("a[href]"):
                program_url = _detail_url(_PROGRAMS, link["href"])
                if program_url in by_url and by_url[program_url][0] == application.event_date:
                    key = by_url[program_url]
                    break
        entries[key].append(replace(application, text=f"{application.text}\n{_text(body)}"))

    for key in dict.fromkeys([*programs, *entries]):
        program = programs.get(key)
        divisions = entries[key]
        main = program or divisions[0]
        body = fetch(program.url).select_one("#bo_v_con") if program else None
        parts = [program.text, _text(body)] if program else []
        parts.extend(row.text for row in divisions)
        # Different application periods or closure states are not an event-wide fact.
        periods = {(row.registration_start, row.registration_end) for row in divisions}
        opens, closes = next(iter(periods)) if len(periods) == 1 else (None, None)
        statuses = {row.status for row in divisions}
        yield replace(
            main, title=_DIVISION.sub("", main.title).strip(), text="\n".join(parts),
            evidence_urls=tuple(row.url for row in divisions if row.url != main.url),
            registration_start=opens, registration_end=closes,
            status=next(iter(statuses)) if len(statuses) == 1 else "unknown",
            registration_url=divisions[0].url if len(divisions) == 1 else None,
            registration_conflict=len(periods) > 1 or len(statuses) > 1,
        )

    for page in _listings(fetch, _JEJU, years):
        body = fetch(page.url).select_one("#bo_v_con")
        yield replace(page, text=f"{page.text}\n{_text(body)}")
    yield from _sea_races(fetch, years)
