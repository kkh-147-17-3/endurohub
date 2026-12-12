"""Read public Korea Triathlon Federation calendars and competition overviews."""

from dataclasses import dataclass, field
from datetime import date
import re
from typing import Literal
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup, Tag
import httpx


BASE_URL = 'https://triathlon.or.kr'
LIST_PATH = '/events/tour/'
OVERVIEW_PATH = '/events/tour/overview/'
PUBLIC_FIELDS = ('tour_item', 'tour_participation_requirement', 'tour_participation_type')
Discipline = Literal['triathlon', 'duathlon', 'aquathlon']
_DisciplineMarker = Literal['triathlon', 'duathlon', 'aquathlon', 'biathlon']

_DATE = r'(\d{4})[-.](\d{1,2})[-.](\d{1,2})'
_DATE_SPAN = re.compile(rf'{_DATE}(?:\s*[~∼〜–]\s*(?:(\d{{4}})[-.])?(?:(\d{{1,2}})[-.])?(\d{{1,2}}))?')
_REGISTRATION = re.compile(rf'{_DATE}(?:\s+\d{{1,2}}:\d{{2}})?\s*[~∼〜–]\s*{_DATE}(?:\s+\d{{1,2}}:\d{{2}})?')
_EMPTY_LIST = re.compile(r'(?:검색|등록)된\s*(?:대회|데이터)(?:가|이)?\s*없습니다')
_UNCONFIRMED_LOCATION = re.compile(r'^[-–—]+$|미정|추후\s*(?:공지|안내)|미확정|\btbd\b', re.I)
_TRAINING = re.compile(r'교육|워크\s*숍|세미나|강습회|수영\s*테스트\s*프로그램')
_SELECTION = re.compile(r'국가\s*대표\s*선발전|전국\s*(?:소년\s*)?체육대회')
_DISCIPLINE_NAMES: dict[_DisciplineMarker, re.Pattern[str]] = {
    'triathlon': re.compile(
        r'(?:트라이[애아]슬론|트라이애쓰론|철인\s*[3삼]\s*종)(?!\s*(?:협회|연맹))|아이언맨|'
        r'(?<![a-z])(?:triathlon(?!\s*(?:federation|association))|ironman)(?![a-z])', re.I,
    ),
    'duathlon': re.compile(r'듀[애아어]슬론|듀애쓰론|(?<![a-z])duathlon(?![a-z])', re.I),
    'aquathlon': re.compile(r'(?:아|어)쿠아[슬쓰]론|아쿠애슬론|(?<![a-z])aquathlon(?![a-z])', re.I),
    'biathlon': re.compile(r'바이[애아]슬론|(?<![a-z])biathlon(?![a-z])', re.I),
}
_LEG = re.compile(
    r'(?:(?P<swim>수영|(?<![a-z])swim(?:ming)?)|(?P<bike>사이클|자전거|(?<![a-z])(?:bike|cycling))|'
    r'(?P<run>달리기|러닝|(?<![a-z])run(?:ning)?))\s*(?:\([a-z]+\)\s*)?[:：]?\s*\d[\d.,]*\s*(?:km|m)\b', re.I,
)
_LEG_DISCIPLINES: dict[tuple[str, ...], _DisciplineMarker] = {
    ('swim', 'bike', 'run'): 'triathlon',
    ('run', 'bike', 'run'): 'duathlon',
    ('swim', 'run'): 'aquathlon',
    ('run', 'swim'): 'aquathlon',
    ('run', 'swim', 'run'): 'aquathlon',
}
_AGE_BAND = re.compile(r'\b(\d{2})\s*[-–—~∼]\s*(\d{2})\s*세')
_AMATEUR = re.compile(r'동호인|생활\s*체육|아마추어|\bage[-\s]+groups?\b|\(\s*age\s*\)|\bamateurs?\b', re.I)
_SPECTATOR_OR_EXCLUSION = re.compile(r'관람|응원|스태프|자원\s*봉사|불가|불허|제외|대상(?:이)?\s*아님|참가\s*할\s*수\s*없')
_AMATEUR_PROSE = re.compile(
    r'(?:동호인|생활\s*체육|아마추어)(?:부|\s*선수)?\s*'
    r'(?:및\s*일반인|(?:만\s*)?참가\s*(?:가능|대상)|(?:에|인\s*자에)\s*한함)',
)
_COMPETITIVE = re.compile(
    r'전문\s*체육|엘리트|학생부|고등부|중등부|초등부|주니어|\bu\s*[-‐–]?\s*23\b|'
    r'\b(?:elite|pro|professional)s?\b', re.I,
)
_CLOSED_TO_INDIVIDUALS = re.compile(
    r'(?:개인\s*(?:\([^)]*\))?|생활\s*체육|동호인(?:부)?|아마추어)\s*(?:이|은|의)?\s*'
    r'(?:대회\s*)?(?:참가\s*(?:신청\s*)?|신청\s*|출전\s*)(?:이\s*)?'
    r'(?:불가|불허|할\s*수\s*없|대상(?:이)?\s*아님)',
)
_REPRESENTATIVE_ONLY = re.compile(
    r'(?:시[·ㆍ・․\s]?도|지역)\s*(?:협회|체육회)[^.!?]{0,70}'
    r'(?:선발된|추천한)\s*(?:선수|팀|참가자|자)\s*만',
)
_CANCELLED = re.compile(r'개최\s*취소|(?:대회|경기)\s*취소')
_POSTPONED = re.compile(r'개최\s*연기|대회\s*연기')
_REINSTATED = re.compile(r'정상\s*개최|취소\s*철회|재개최')


@dataclass(frozen=True)
class TriathlonEvent:
    external_id: str
    title: str
    race_date: date
    race_end_date: date | None
    location: str
    source_url: str
    evidence_url: str
    evidence: str
    registration_start: date | None = None
    registration_end: date | None = None
    discipline: Discipline = 'triathlon'


@dataclass(frozen=True)
class CollectionIssue:
    kind: Literal['filtered', 'uncertain', 'error']
    message: str
    source_url: str
    external_id: str | None = None
    race_date: date | None = None
    race_end_date: date | None = None


@dataclass
class CollectionResult:
    events: list[TriathlonEvent] = field(default_factory=list)
    issues: list[CollectionIssue] = field(default_factory=list)


@dataclass(frozen=True)
class _Listing:
    external_id: str
    title: str
    course: str
    source_url: str
    list_url: str


def _text(node: Tag) -> str:
    return ' '.join(node.get_text(' ', strip=True).split())


def _fetch(client: httpx.Client, url: str) -> BeautifulSoup:
    response = client.get(url)
    response.raise_for_status()
    return BeautifulSoup(response.text, 'html.parser')


def _list_url(year: int, page: int) -> str:
    return BASE_URL + LIST_PATH + '?' + urlencode({'sYear': year, 'vType': 'list', 'page': page})


def _overview_url(external_id: str, **params: str) -> str:
    return BASE_URL + OVERVIEW_PATH + '?' + urlencode({'mode': 'overview', 'tourcd': external_id, **params})


def _dates(value: str) -> tuple[date, date | None]:
    match = _DATE_SPAN.fullmatch(value)
    if not match:
        raise ValueError(f'개최일 형식 확인 필요 ({value or "비어 있음"})')
    year, month, day = (int(part) for part in match.groups()[:3])
    start = date(year, month, day)
    if not match[6]:
        return start, None
    end_month = int(match[5] or month)
    # The calendar can omit the end year in a compact December–January range.
    end_year = int(match[4]) if match[4] else year + (month == 12 and end_month == 1)
    end = date(end_year, end_month, int(match[6]))
    if end < start:
        raise ValueError('종료일이 시작일보다 앞섭니다')
    return start, end if end != start else None


def _registration_dates(value: str) -> tuple[date | None, date | None]:
    match = _REGISTRATION.fullmatch(value)
    if match:
        try:
            start, end = date(*(int(v) for v in match.groups()[:3])), date(*(int(v) for v in match.groups()[3:]))
        except ValueError as exc:
            raise ValueError(f'접수 기간의 날짜 확인 필요 ({value})') from exc
        if end < start:
            raise ValueError(f'접수 마감일({end})이 시작일({start})보다 빠릅니다')
        return start, end
    return None, None


def _public_url_parts(href: str, base_url: str) -> tuple[str, dict[str, list[str]]]:
    try:
        url = urlsplit(urljoin(base_url, href))
    except ValueError:
        return '', {}
    if (url.scheme, url.netloc) != ('https', 'triathlon.or.kr'):
        return '', {}
    return url.path, parse_qs(url.query)


def _read_listing(
    client: httpx.Client, year: int, years: set[int], max_pages: int,
    candidates: dict[str, _Listing], issues: list[CollectionIssue],
) -> None:
    last_page = 1
    for page in range(1, max_pages + 1):
        url = _list_url(year, page)
        try:
            soup = _fetch(client, url)
        except httpx.HTTPError as exc:
            issues.append(CollectionIssue('error', f'일정 요청 실패 ({exc})', url))
            break
        rows = soup.select('table.tbl_list tbody > tr')
        if not rows:
            issues.append(CollectionIssue('error', '일정 표를 찾을 수 없습니다', url))
            break
        for row in rows:
            empty = row.find('td', attrs={'colspan': True}, recursive=False)
            if isinstance(empty, Tag) and _EMPTY_LIST.search(_text(empty)):
                continue
            cells = row.find_all('td', recursive=False)
            link = cells[0].select_one('a[href*="mode=overview"][href*="tourcd="]') if cells else None
            title = link.select_one('strong') if link else None
            if len(cells) < 2 or link is None or title is None:
                issues.append(CollectionIssue('error', '일정 행에서 대회명·일자·상세 링크를 찾을 수 없습니다', url))
                continue
            path, query = _public_url_parts(str(link.get('href', '')), url)
            external_id = query.get('tourcd', [''])[0]
            if path != OVERVIEW_PATH or not re.fullmatch(r'[0-9]{1,20}', external_id):
                issues.append(CollectionIssue('error', '일정 행의 대회 ID를 확인할 수 없습니다', url))
                continue
            if external_id in candidates:
                continue
            detail_url = _overview_url(external_id)
            try:
                starts, _ = _dates(_text(cells[1]))
            except ValueError as exc:
                issues.append(CollectionIssue('uncertain', str(exc), detail_url, external_id))
                continue
            if starts.year not in years:
                continue
            course = next((_text(span) for span in link.select('.subcomment') if _text(span).startswith('코스:')), '')
            candidates[external_id] = _Listing(external_id, _text(title), course, detail_url, url)

        for link in soup.select('.pagination a[href]'):
            path, query = _public_url_parts(str(link.get('href', '')), url)
            target_page = query.get('page', [''])[0]
            if path == LIST_PATH and query.get('sYear') == [str(year)] and target_page.isascii() and target_page.isdigit():
                last_page = max(last_page, int(target_page))
        if page >= last_page:
            break
    else:
        if last_page > max_pages:
            issues.append(CollectionIssue('uncertain', f'{year}년 일정은 {max_pages}페이지까지만 확인했습니다', _list_url(year, max_pages)))


def _overview_values(soup: BeautifulSoup) -> dict[str, str]:
    values = {}
    for label in soup.select('table.tbl_view th'):
        cell = label.find_next_sibling('td')
        if isinstance(cell, Tag):
            values[_text(label)] = _text(cell)
    return values


def _evidence_sections(
    client: httpx.Client, listing: _Listing, soup: BeautifulSoup,
) -> list[tuple[str, str, BeautifulSoup]]:
    sections = []
    for name in PUBLIC_FIELDS:
        iframe = soup.select_one(f'iframe#{name}')
        if iframe is None:
            continue
        path, query = _public_url_parts(str(iframe.get('src', '')), listing.source_url)
        expected = {'mode': ['overview'], 'submode': ['contents'], 'tourcd': [listing.external_id], 'field': [name]}
        if path != OVERVIEW_PATH or query != expected:
            raise ValueError(f'공개 대회 안내의 {name} iframe 주소 확인 필요')
        url = _overview_url(listing.external_id, submode='contents', field=name)
        sections.append((name, url, _fetch(client, url)))
    return sections


def _category_texts(soup: BeautifulSoup) -> list[str]:
    categories = []
    for row in soup.select('table tr'):
        cells = row.find_all(['td', 'th'], recursive=False)
        for cell in cells[:2]:
            value = _text(cell)
            if value and len(value) <= 70:
                categories.append(value)
    if not soup.select_one('table'):
        categories.extend(part for part in soup.stripped_strings if len(part) <= 120)
    return categories


def _named_disciplines(text: str) -> set[_DisciplineMarker]:
    return {discipline for discipline, pattern in _DISCIPLINE_NAMES.items() if pattern.search(text)}


def _course_disciplines(course: str, sections: list[tuple[str, str, BeautifulSoup]]) -> set[_DisciplineMarker]:
    disciplines = _named_disciplines(course)
    course_texts = [course]
    for name, _, section in sections:
        if name == 'tour_item':
            for label in _category_texts(section):
                disciplines.update(_named_disciplines(label))
            course_texts.extend(_text(row) for row in section.select('table tr'))
    for text in course_texts:
        sequence = tuple(match.lastgroup or '' for match in _LEG.finditer(text))
        discipline = _LEG_DISCIPLINES.get(sequence)
        if discipline:
            disciplines.add(discipline)
    return disciplines


def _amateur_evidence(soup: BeautifulSoup, field_name: str) -> str:
    if field_name != 'tour_participation_requirement':
        for row in soup.select('table tr'):
            passage = _text(row)
            if _SPECTATOR_OR_EXCLUSION.search(passage):
                continue
            labels = [_text(cell) for cell in row.find_all(['td', 'th'], recursive=False)[:2]]
            for label in labels:
                if len(label) <= 70 and _AMATEUR.search(label):
                    return passage if len(passage) <= 200 else label
            if (field_name == 'tour_participation_type' and len(labels) == 2
                    and _named_disciplines(labels[0]) and labels[1] in {'일반', '일반부'}
                    and len(set(_AGE_BAND.findall(passage))) >= 2):
                # General alone can be an elite division. Require explicit sport and age classes in the same row.
                return passage[:200]
    for paragraph in soup.select('p, li, td'):
        text = _text(paragraph)
        if len(text) <= 200 and _AMATEUR_PROSE.search(text) and not _SPECTATOR_OR_EXCLUSION.search(text):
            return text
    return ''


def _inspect(client: httpx.Client, listing: _Listing, years: set[int]) -> TriathlonEvent | CollectionIssue | None:
    starts: date | None = None
    ends: date | None = None

    def issue(kind: Literal['filtered', 'uncertain', 'error'], reason: str) -> CollectionIssue:
        return CollectionIssue(kind, f'{listing.title} · {reason}', listing.source_url, listing.external_id,
                               starts, ends)

    if _TRAINING.search(listing.title):
        return issue('filtered', '교육·세미나 등 대회 외 행사')
    if _SELECTION.search(listing.title):
        return issue('filtered', '전문선수·대표 선발 대회')
    if _named_disciplines(listing.title) == {'biathlon'}:
        return issue('filtered', '바이애슬론은 현재 수집 대상 종목에 포함되지 않음')

    try:
        overview = _fetch(client, listing.source_url)
        values = _overview_values(overview)
        title, location = values.get('대회명', ''), values.get('대회장소', '')
        if not title or not location or _UNCONFIRMED_LOCATION.search(location):
            return issue('uncertain', '공식 상세의 대회명 또는 장소 확인 필요')
        starts, ends = _dates(values.get('대회기간', ''))
        if starts.year not in years:
            return None
        notices = [_text(notice) for notice in overview.select('.tour_h4.noti a')]
        if any(_CANCELLED.search(notice) for notice in notices):
            if any(_REINSTATED.search(notice) for notice in notices):
                return issue('uncertain', '취소 및 재개 공지가 함께 있어 최신 개최 여부 확인 필요')
            return issue('filtered', '공식 대회 공지에서 개최 취소 확인')
        if any(_POSTPONED.search(notice) for notice in notices):
            return issue('uncertain', '공식 대회 공지에 연기 안내가 있어 확정 일정 확인 필요')
        sections = _evidence_sections(client, listing, overview)
    except httpx.HTTPError as exc:
        return issue('error', f'공개 대회 상세 요청 실패 ({exc})')
    except ValueError as exc:
        return issue('uncertain', str(exc))

    public_texts = [_text(section) for _, _, section in sections]
    if any(_CLOSED_TO_INDIVIDUALS.search(text) or _REPRESENTATIVE_ONLY.search(text) for text in public_texts):
        return issue('filtered', '공식 참가 안내에서 개인 또는 동호인의 참가 신청 불가 확인')

    evidence_url, evidence = '', ''
    for name, url, section in sections:
        evidence = _amateur_evidence(section, name)
        if evidence:
            evidence_url = url
            break
    if not evidence and _AMATEUR.search(listing.course) and not _SPECTATOR_OR_EXCLUSION.search(listing.course):
        evidence_url, evidence = listing.list_url, listing.course

    if _COMPETITIVE.search(f'{title} {listing.course}') or any(
        _COMPETITIVE.search(label) for name, _, section in sections
        if name != 'tour_participation_requirement'
        for label in _category_texts(section)
    ):
        if evidence:
            return issue('uncertain', '전문·학생부와 동호인부가 함께 있어 동호인 일정·접수를 별도로 확인해야 함')
        return issue('filtered', '공식 참가 구분에서 전문·학생부만 확인')
    disciplines = _named_disciplines(title) | _course_disciplines(listing.course, sections)
    if 'biathlon' in disciplines:
        return issue('filtered', '바이애슬론은 현재 수집 대상 종목에 포함되지 않음')
    if len(disciplines) > 1:
        return issue('uncertain', '종목이 섞여 있거나 출처마다 달라 단일 대회 종목을 확인해야 함')
    if not evidence:
        return issue('uncertain', '공개 대회 안내에서 동호인 참가 근거를 확인할 수 없음')
    if not disciplines:
        return issue('uncertain', '공개 대회 안내에서 철인3종·듀애슬론·아쿠아슬론 여부를 확인할 수 없음')
    discipline = next(iter(disciplines))
    assert discipline != 'biathlon'

    try:
        registration_start, registration_end = _registration_dates(values.get('접수기간', ''))
    except ValueError as exc:
        return issue('uncertain', str(exc))
    return TriathlonEvent(
        external_id=listing.external_id, title=title, race_date=starts, race_end_date=ends,
        location=location, source_url=listing.source_url, evidence_url=evidence_url, evidence=evidence,
        registration_start=registration_start, registration_end=registration_end, discipline=discipline,
    )


def collect_events(years: set[int], *, max_pages: int = 5) -> CollectionResult:
    """Collect confirmed amateur multisport races from public competition pages."""
    if not years or len(years) > 3 or any(not 1901 <= year <= 9999 for year in years):
        raise ValueError('조회 연도는 1901~9999년 중 최대 3개를 지정해야 합니다')
    if not 1 <= max_pages <= 10:
        raise ValueError('연도별 페이지 한도는 1~10이어야 합니다')

    result = CollectionResult()
    candidates: dict[str, _Listing] = {}
    # Some next-year races appear in the preceding year's tab before their own tab is populated.
    tabs = years | {year - 1 for year in years}
    with httpx.Client(timeout=10, follow_redirects=False, headers={'User-Agent': 'EnduroHubBot/1.0'}) as client:
        for year in sorted(tabs, reverse=True):
            _read_listing(client, year, years, max_pages, candidates, result.issues)
        for listing in candidates.values():
            item = _inspect(client, listing, years)
            if isinstance(item, TriathlonEvent):
                result.events.append(item)
            elif isinstance(item, CollectionIssue):
                result.issues.append(item)
    result.events.sort(key=lambda row: (row.race_date, row.title, row.external_id))
    return result
