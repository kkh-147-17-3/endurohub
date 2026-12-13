"""Resolve Instagram leads to a small set of public, event-specific organizer pages."""

from dataclasses import dataclass
from datetime import date
import re
from unicodedata import normalize
from urllib.parse import urlsplit

from .instagram_preview import Candidate
from .official_source import OfficialFetcher, OfficialPage


@dataclass(frozen=True)
class _Event:
    title: str
    organizer: str
    url: str
    aliases: tuple[str, ...]
    discipline: str = "marathon"


# A title match can only trigger these exact, read-only routes. Links in a post
# have a separate fetch policy and must also identify the right campaign.
_KAKAO = _Event(
    "카카오페이 롱런", "카카오페이", "https://fest.kakaopay.com/esg/longrun/offline",
    ("카카오페이롱런", "카카오페이longrun", "카카오페이x션과함께롱런", "카카오페이x션과함께longrun"),
)
_EVENTS = (
    _KAKAO,
    _Event("허그런", "동방사회복지회", "https://www.hugrun.kr/", ("허그런", "hugrun", "허그런hugrun")),
    _Event("하트런", "하트-하트재단", "https://heartrun.co.kr/", ("하트런", "heartrun", "하트런heartrun")),
    _Event("돌아와요 부산항에", "러너스후드", "https://runnershood.com/24", ("돌아와요부산항에",)),
    _Event("창녕부곡온천마라톤대회", "창녕군체육회", "https://cngmarathon.co.kr/ko/sub1_2.html",
           ("창녕부곡온천마라톤",)),
    _Event("제주오름트레일런", "제주오름트레일런", "https://www.jejuoreumtrailrunning.com/",
           ("제주오름트레일런", "제주오름트레일러닝", "제주오름트레일", "jejuoreumtrailrun"), "trail_running"),
)
URLS = {event.url for event in _EVENTS}
MARATHON_HOSTS = {urlsplit(e.url).netloc for e in _EVENTS if e.discipline == "marathon"}
TRAIL_HOSTS = {urlsplit(e.url).netloc for e in _EVENTS if e.discipline == "trail_running"}
HOSTS = MARATHON_HOSTS | TRAIL_HOSTS

# A year in the heading combined with an unrelated deadline is not a race date.
_START = re.compile(
    r"(?:대회(?:일시|일정|기간|일자|일)|행사(?:일시|일정|일자|일)|개최일(?:시)?|"
    r"(?<!접수)(?<!신청)(?<!등록)(?<!모집)(?<!취소)(?<!판매)(?:일시|일정)|집결시간)"
    r"[:|]?(20\d{2})[년./-](\d{1,2})[월./-](\d{1,2})(?!\d)"
)
_END = re.compile(r"일?\.?(?:\([월화수목금토일]\))?[~–-](?:(20\d{2})[년./-])?(?:(\d{1,2})[월./-])?(\d{1,2})(?![\d:])")


def _period(text: str) -> tuple[str, str | None] | None:
    periods = set()
    compact = re.sub(r"\s+(?=\d{1,2}:\d{2})", "T", text)
    compact = "".join(compact.split())
    for match in _START.finditer(compact):
        try:
            start = date(*map(int, match.groups()))
            end = start
            if last := _END.match(compact, match.end()):
                end = date(int(last[1] or start.year), int(last[2] or start.month), int(last[3]))
        except ValueError:
            return None
        if end < start:
            return None
        periods.add((start.isoformat(), end.isoformat() if end != start else None))
    return periods.pop() if len(periods) == 1 else None


def _title_key(title: str, year: str) -> str:
    key = re.sub(r"[^a-z0-9가-힣]", "", normalize("NFKC", title).casefold())
    key = re.sub(rf"{year}년?|제\d+회", "", key)
    key = re.sub(r"(?:취소분)?(?:추가접수|추가모집|재접수|취소분접수)(?:안내|공지)?$", "", key)
    return re.sub(r"(?:오프라인|대회|\d+km?)+$", "", key)


def campaign_matches(url: str, title: str, year: str) -> bool:
    """A fixed campaign page may be reused or redirected to a different event."""
    event = next((item for item in _EVENTS if item.url == url), None)
    return not event or _title_key(title, year) in event.aliases


def campaign_for(lead: Candidate, rows: list[dict]) -> _Event | None:
    race = lead.event
    year = race.event_date[:4]
    key = _title_key(race.title, year)
    event = next((e for e in _EVENTS if e.discipline == race.discipline and key in e.aliases), None)
    if not event and race.discipline == "marathon" and key in {"롱런", "longrun"}:
        # Generic wording needs an independent link to the specific campaign.
        hints = {race.registration_url, lead.verification_url}
        hints.update(row.get("officialUrl") for row in rows
                     if row.get("sport") == "running" and row.get("raceDate") == race.event_date
                     and _title_key(row.get("title", ""), year) in _KAKAO.aliases)
        if _KAKAO.url in hints:
            event = _KAKAO
    return event


def verify_lead(lead: Candidate, rows: list[dict], fetch: OfficialFetcher) -> OfficialPage | None:
    """Return dated organizer evidence for further amateur assessment, never social content."""
    event = campaign_for(lead, rows)
    if event is None:
        return None
    race = lead.event
    year = race.event_date[:4]
    soup = fetch(event.url)
    for tag in soup.select("script, style, footer, nav, form, noscript"):
        tag.decompose()
    text = " ".join(soup.stripped_strings)
    compact = re.sub(r"[^a-z0-9가-힣]", "", normalize("NFKC", text).casefold())
    if not any(alias in compact.replace(year, "") for alias in event.aliases):
        return None
    years = {y for alias in event.aliases for y in re.findall(rf"(?<!\d)(20\d{{2}})년?{alias}", compact)}
    if years and years != {year}:
        return None
    dates = _period(text)
    if not dates:
        return None
    start, end = dates
    if not (start <= race.event_date <= (end or start)):
        return None
    if race.event_end_date and race.event_end_date != (end or start):
        return None
    edition = re.search(r"제\s*(\d+)\s*회", race.title)
    editions = {number for alias in event.aliases for number in re.findall(rf"제(\d+)회{alias}", compact)}
    if len(editions) > 1 or (edition and edition[1] not in editions):
        return None
    title = f"제{editions.pop()}회 {event.title}" if editions else event.title
    return OfficialPage(discipline=event.discipline, organizer=event.organizer, url=event.url,
                        title=title, text=text, event_date=start, event_end_date=end)
