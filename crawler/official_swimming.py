"""Native registration and program boards for amateur pool and open-water races."""

from collections import defaultdict
from collections.abc import Iterator
from dataclasses import replace
from datetime import date
import re
from urllib.parse import parse_qsl, quote, unquote, urlencode, urljoin, urlsplit

from .official_calendars import SWIM_LISTS, swimming
from .official_source import OfficialAttachment, OfficialPage

HOSTS = {"www.korswim.co.kr", "www.kjaq.kr", "akows.com"}
HOSTS.update(urlsplit(url).hostname for url in SWIM_LISTS)
_SEA = "https://akows.com/gcathp5"
_NOTICES = "https://akows.com/s5p1"
_APPLICATIONS = "https://www.korswim.co.kr/15"
_PROGRAMS = "https://www.korswim.co.kr/11"
_JEJU = "https://www.kjaq.kr/41"
_SWIM = re.compile(r"수영|경영|오픈워터|스위밍|원영|openwater|swim", re.I)
_EXCLUDE = re.compile(
    r"선발|국가대표|강습|심판|교육(?!감|청)|수구|다이빙|아티스틱|번외경기|테스트|등급제|인증대회|"
    r"세미나|연수회|워크숍|훈련|채용|구인|대회결과|경기결과|결과발표|결과공지|기록공개|사진첩|임원모집|자원봉사|"
    r"(?:전문|학생|등록|실업|프로|엘리트)(?:등록)?(?:선수부?|부)?(?:전용|만참가|만출전|한정)"
)
_ELITE = re.compile(r"전문선수|엘리트|프로선수|실업선수")
_PUBLIC_DIVISION = re.compile(r"마스터[즈스]|일반부|동호인|생활체육|아마추어")
_DIVISION = re.compile(r"\(\s*(?:경영|원영|오리발)[^()]*\)\s*$")
_DATE = re.compile(r"(\d{4})[년./-]\s*(\d{1,2})[월./-]\s*(\d{1,2})(?!\d)")
_EVENT = re.compile(r"(?:대회|행사|경기)\s*(?:기간|일시|일정|일자|일)|개최일(?:시)?")
_STATUS = {
    "신청마감": "closed", "접수마감": "closed", "모집마감": "closed",
    "접수중": "open", "신청중": "open", "모집중": "open",
    "접수예정": "upcoming", "신청예정": "upcoming", "모집예정": "upcoming",
}


_BOARDS = {"www.korswim.co.kr": {"11", "15"}, "www.kjaq.kr": {"41"}, "www.gwswim.or.kr": {"501"}}
_EXT = r"(?:pdf|hwpx?|png|jpe?g|webp)"
_FILENAME = re.compile(rf"^(.{{1,200}}?\.({_EXT}))(?=$|\s|\(|\[)", re.I)
_OMIT = re.compile(r"서약서|신청서|동의서|확인서|개인정보|학교폭력|선수명단|개인명단|결과표|자료제출|로고|배너|"
                   r"logo|pixel|icon|transparent|spacer|blank\.|banner|button|emoji|sprite|footer|sponsor", re.I)


def attachment_url(raw: str) -> str | None:
    """Validate both the initial URL and redirects. Permit only the boards' public read routes."""
    if not raw or len(raw) > 2048 or re.search(r"[\s\\#\x00-\x1f\x7f]|%2f|%5c", raw, re.I):
        return None
    try:
        parts = urlsplit(raw)
        path = unquote(parts.path, errors="strict")
        pairs = parse_qsl(parts.query, strict_parsing=True, keep_blank_values=True, max_num_fields=4)
    except ValueError:
        return None
    host = parts.netloc
    if parts.scheme != "https" or host not in {*_BOARDS, "akows.com"} or len(dict(pairs)) != len(pairs):
        return None
    args = dict(pairs)
    if host in _BOARDS and path == "/bbs/download.php":
        if (args.keys() != {"bo_table", "wr_id", "no"} or args["bo_table"] not in _BOARDS[host]
                or not re.fullmatch(r"[1-9][0-9]{0,14}", args["wr_id"]) or not re.fullmatch(r"[0-9]{1,3}", args["no"])):
            return None
        return f"https://{host}{path}?" + urlencode([(k, args[k]) for k in ("bo_table", "wr_id", "no")])
    if host == "akows.com" and path == "/index.php":
        if (args.keys() != {"module", "act", "file_srl", "sid"} or args["module"] != "file"
                or args["act"] != "procFileDownload" or not re.fullmatch(r"[1-9][0-9]{0,14}", args["file_srl"])
                or not re.fullmatch(r"[0-9a-fA-F]{32}", args["sid"])):
            return None
        return f"https://{host}{path}?" + urlencode([(k, args[k]) for k in ("module", "act", "file_srl", "sid")])
    if args or ".." in path:
        return None
    directory, _, name = path.rpartition("/")
    if not re.fullmatch(rf"[\w가-힣][\w가-힣 .()\[\]-]{{0,199}}\.{_EXT}", name, re.I):
        return None
    if host in _BOARDS:
        if directory not in {"/data/file/" + board for board in _BOARDS[host]} and not re.fullmatch(
                r"/data/editor(?:/[0-9]{1,8}){0,3}", directory):
            return None
    elif not re.fullmatch(r"/files/attach/(?:images|binaries)(?:/[0-9]{1,15}){0,6}", directory):
        return None
    return f"https://{host}" + quote(path)


def _text(tag) -> str:
    return " ".join(tag.get_text(" ", strip=True).split()) if tag else ""


def _attachments(soup, page_url: str) -> tuple[OfficialAttachment, ...]:
    page = urlsplit(page_url)
    board, post = page.path.strip("/").split("/")
    if page.netloc == "www.gwswim.or.kr":
        params = dict(parse_qsl(page.query))
        board, post = params["bo_table"], params["wr_id"]
    # Some boards render downloads outside the article. Never scan page-wide banners and menus.
    selector = ("#bo_v_con, #bo_v_img, .info_file, .view-attach, #bo_v_file, "
                "a.view_file_download[href], a.view-attach__btn--file[href]"
                if page.netloc in _BOARDS else f"article .xe_content, .rd_file#files_{post}, .rd_file:not([id])")
    files: dict[str, OfficialAttachment] = {}
    inline_names = set()
    for section in soup.select(selector):
        for tag in [section] if section.name == "a" else section.select("a[href], img[src], img[data-src]"):
            image = tag.name == "img"
            source = (tag.get("data-src") or tag.get("src")) if image else tag["href"]
            if not source or re.search(r"[\x00-\x1f\\]", source):
                continue
            try:
                url = attachment_url(urljoin(page_url, source.replace(" ", "%20")))
            except ValueError:
                continue
            if not url or url in files:
                continue
            target = urlsplit(url)
            if target.netloc != page.netloc:
                continue
            if target.path == "/bbs/download.php":
                params = dict(parse_qsl(target.query))
                if params["bo_table"] != board or params["wr_id"] != post:
                    continue
            if target.path.startswith("/data/file/") and not target.path.startswith(f"/data/file/{board}/"):
                continue
            match = _FILENAME.match(unquote(target.path.split("/")[-1]))
            if target.query:
                match = (_FILENAME.match(tag.get("download", ""))
                         or _FILENAME.match(_text(tag.select_one(".view-int__detail") or tag))
                         or _FILENAME.match(tag.get("title", "")))
            if not match or _OMIT.search(match[1] + " " + str(tag.get("alt", ""))):
                continue
            ext = match[2].lower()
            kind = ext if ext in {"pdf", "hwp", "hwpx"} else "image"
            if image:
                if kind != "image" or tag.has_attr("hidden") or re.search(
                        r"display\s*:\s*none|(?:width|height)\s*:\s*[0-9]px", tag.get("style", ""), re.I):
                    continue
                if any(re.fullmatch(r"(?:[0-9]|[1-5][0-9]|6[0-4])(?:px)?", str(tag.get(attr, "")))
                       for attr in ("width", "height")):
                    continue
                # AKOWS renders images twice, once under the original filename and once as a signed download.
                if page.netloc == "akows.com" and not target.query:
                    inline_names.add(tag.get("alt", "").strip().casefold())
            files[url] = OfficialAttachment(url=url, kind=kind, name=match[1], page_url=page_url)
    return tuple(item for item in files.values() if not (
        item.kind == "image" and urlsplit(item.url).query and item.name.casefold() in inline_names))


def _period(raw: str) -> tuple[str | None, str | None]:
    try:
        days = [date(int(y), int(m), int(d)) for y, m, d in _DATE.findall(raw)]
    except ValueError:
        return None, None
    if not days or days[-1] < days[0]:
        return None, None
    return days[0].isoformat(), days[-1].isoformat() if len(days) > 1 else None


def _event_period(text: str) -> tuple[str | None, str | None]:
    # Keep application, fee and refund deadlines out of the competition period.
    label = _EVENT.search(text)
    if not label:
        return None, None
    tail = text[label.end():].lstrip(" :：")
    first = _DATE.match(tail)
    if not first:
        return None, None
    divider = re.match(r"[일.]?\s*(?:\([월화수목금토일]\))?\s*[~–-]\s*", tail[first.end():])
    if not divider:
        return _period(first[0])
    following = tail[first.end() + divider.end():]
    if not _DATE.match(following):
        following = first[1] + "-" + following
    second = _DATE.match(following)
    return _period(first[0] + " ~ " + second[0]) if second else (None, None)


def _in_scope(title: str, start: str | None, years: set[int], listing: str) -> bool:
    compact = title.replace(" ", "")
    if not _SWIM.search(compact) or _EXCLUDE.search(compact):
        return False
    if _ELITE.search(compact) and not _PUBLIC_DIVISION.search(compact):
        return False
    if start:
        return int(start[:4]) in years
    # An explicitly named race can keep its only dates inside a guide. Never infer one from registration.
    named_years = {int(y) for y in re.findall(r"(?<!\d)20\d\d(?!\d)", title)}
    if named_years:
        return bool(named_years & years)
    return bool(_EVENT.search(listing) or not _DATE.search(listing) or re.search(r"첨부|요강", listing))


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
            start, end = _event_period(raw)
            if start:
                page_years.add(int(start[:4]))
            title = _text(link if regional else link.select_one("h2"))
            if not _in_scope(title, start, years, raw):
                continue
            document = fetch(detail)
            body = document.select_one("#bo_v_con")
            text = _text(body)
            attachments = _attachments(document, detail)
            if not start:
                start, end = _event_period(text)
                if (start and int(start[:4]) not in years) or not (text or attachments):
                    continue
            programs = ()
            if board == _APPLICATIONS and body:
                programs = tuple(ref for a in body.select("a[href]") if (ref := _detail_url(_PROGRAMS, a["href"])))
            period = re.search(r"(?:접수|신청)\s*기간(.*?)(?=대회\s*(?:기간|일)|$)", raw)
            opens, closes = _period(period[1]) if period else (None, None)
            status = _text(row.select_one(".jeju-list__sort" if regional else ".s15-txt3"))
            location = _text(row.select_one(".jeju-list__cate--loca" if regional else ".s11-txt2 a span"))
            yield OfficialPage(
                discipline="swimming", organizer="제주특별자치도수영연맹" if regional else "대한수영연맹",
                url=detail, title=title, text=f"{raw}\n{text}", event_date=start, event_end_date=end if end != start else None,
                registration_start=opens, registration_end=closes, location=location.lstrip("- ") or None,
                status=_STATUS.get(status.replace(" ", ""), "unknown"), attachments=attachments, evidence_urls=programs,
            )
        if not page_years or max(page_years) < min(years):
            break
        url = f"{board}?page={page + 1}"
        if not soup.select_one(f'a[href="{url}"], a[href="{urlsplit(url).path}?page={page + 1}"], a[href="?page={page + 1}"]'):
            break


def _key(page: OfficialPage) -> tuple[str | None, str]:
    if not page.event_date:
        return None, page.url  # Do not collapse different undated editions by title.
    return page.event_date, _DIVISION.sub("", page.title).replace(" ", "")


def _sea_schedule(page: OfficialPage, notices, fetch) -> OfficialPage | None:
    # Newest notice first. A postponement may supersede an earlier cancellation.
    original = date.fromisoformat(page.event_date) if page.event_date else None
    name = re.sub(r"^(?:20\d\d년?)?(?:제\d+회)?", "", page.title.replace(" ", ""))
    for row in notices:
        link = row.select_one("td.title a.hx[href]")
        headline = _text(link)
        compact = headline.replace(" ", "")
        if not re.search(r"연기|일정변경|개최불가|대회취소", compact):
            continue
        if original and not _text(row.select_one("td.time")).startswith(str(original.year)):
            continue
        # The announcements may omit the edition or the end of the place name.
        place = re.sub(r"^제\d+회", "", compact.split("바다수영")[0])
        if not place or not name.startswith(place):
            continue
        notice = _detail_url(_NOTICES, link["href"])
        dates = re.findall(r"(?:(\d{1,2})월)?(\d{1,2})일", compact)
        if (original and notice and len(dates) == 2 and not page.event_end_date
                and not re.search(r"취소|불가|검토|예정|미정", compact)):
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
        if not url or not title:
            continue
        fields = {str(item.find(string=True)).strip(): _text(item.b) for item in row.select(".info span.itm")}
        period = fields.get("일자", "")
        # The second date is often abbreviated as MM-DD.
        period = re.sub(r"~\s*(?=\d{1,2}-)", f"~ {period[:4]}-", period)
        start, end = _period(period)
        if not _in_scope(title, start, years, period):
            continue
        if start and not end and "~" in period:
            fetch.issues.append({"source_url": url, "message": "바다수영 대회 종료일 확인 필요"})
            continue
        opens, closes = _period(fields.get("접수", ""))
        document = fetch(url)
        body = _text(document.select_one("article .xe_content"))
        attachments = _attachments(document, url)
        if not body and not attachments:
            fetch.issues.append({"source_url": url, "message": "바다수영 대회 참가 요강 확인 실패"})
            continue
        if not start:
            start, end = _event_period(body)
            if start and int(start[:4]) not in years:
                continue
        page = OfficialPage(
            discipline="swimming", organizer="한국바다수영협회", url=url, title=title,
            text=f"{title}\n{_text(row.select_one('.info'))}\n{body}",
            event_date=start, event_end_date=end if end != start else None,
            registration_start=opens, registration_end=closes, location=fields.get("장소"),
            attachments=attachments,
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
        key = _key(application)
        for program_url in application.evidence_urls:
            if program_url in by_url and by_url[program_url][0] == application.event_date:
                key = by_url[program_url]
                break
        entries[key].append(application)

    for key in dict.fromkeys([*programs, *entries]):
        program = programs.get(key)
        divisions = entries[key]
        main = program or divisions[0]
        parts = [program, *divisions] if program else divisions
        attachments = {item.url: item for part in parts for item in part.attachments}
        # Different application periods or closure states are not an event-wide fact.
        periods = {(row.registration_start, row.registration_end) for row in divisions}
        opens, closes = next(iter(periods)) if len(periods) == 1 else (None, None)
        statuses = {row.status for row in divisions}
        yield replace(
            main, title=_DIVISION.sub("", main.title).strip(), text="\n".join(part.text for part in parts),
            attachments=tuple(attachments.values()),
            evidence_urls=tuple(row.url for row in divisions if row.url != main.url),
            registration_start=opens, registration_end=closes,
            status=next(iter(statuses)) if len(statuses) == 1 else "unknown",
            registration_url=divisions[0].url if len(divisions) == 1 else None,
            registration_conflict=len(periods) > 1 or len(statuses) > 1,
        )

    yield from _listings(fetch, _JEJU, years)
    yield from _sea_races(fetch, years)
    yield from swimming(fetch, years, _attachments)
