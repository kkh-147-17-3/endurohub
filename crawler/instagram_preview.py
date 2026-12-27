"""Read-only preview of Instagram announcements and unconfirmed event leads."""

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from pathlib import Path
from unicodedata import normalize
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import requests

from . import config
from .extraction_api import InvalidExtraction
from .instagram_client import InstagramAuthError, InstagramClient, InstagramError, InstagramPost
from .instagram_extract import (
    UNKNOWN_ELIGIBILITY, InstagramExtraction, RaceAnnouncement, _ADDITIONAL, _EXCLUDED, _NOT_RACE,
    _PRO_ONLY, extract_announcement, extract_leads,
)
from .instagram_match import review_unmatched
from .instagram_links import extract_urls, normalize_link, review_host

PostExtractor = Callable[[str, bytes | None], InstagramExtraction]

DISCIPLINES = {
    "marathon": "마라톤",
    "trail_running": "트레일러닝",
    "swimming": "수영",
    "cycling": "사이클",
    "triathlon": "철인3종",
    "duathlon": "듀애슬론",
    "aquathlon": "아쿠아슬론",
}
_DB_SPORT = {"marathon": "running", "trail_running": "trail_running",
             "swimming": "swimming", "cycling": "cycling",
             "triathlon": "triathlon", "duathlon": "triathlon", "aquathlon": "triathlon"}
_SEOUL = ZoneInfo("Asia/Seoul")
_POST_PATH = re.compile(r"/(?:p|reel|tv)/([A-Za-z0-9_-]+)/?$")
_TITLE_STATUS = re.compile(r"\s*\(\s*(?:접수\s*)?마감\s*\)$")
_TITLE_NUMBERS = re.compile(r"\d+(?:[.,]\d+)?")
_PUBLIC_DB_PAGE_SIZE = 100


@dataclass(frozen=True)
class Account:
    username: str
    organizer: str
    disciplines: tuple[str, ...]
    verification_url: str | None
    account_type: str = "organizer"
    display_name: str = ""


@dataclass(frozen=True)
class Candidate:
    event: RaceAnnouncement
    source_url: str
    organizer: str
    published_at: datetime | None = None
    verification_url: str | None = None
    username: str = ""
    account_type: str = "organizer"
    reporters: tuple[str, ...] = ()
    review_reason: str = ""


@dataclass(frozen=True)
class PostLink:
    """An official URL or a bare host for review. No event date is required."""
    url: str
    permalink: str
    username: str
    disciplines: tuple[str, ...]
    additional: bool = False
    profile: bool = False
    caption: str = field(default='', repr=False)


_PROFILE = re.compile(r"프로필.{0,16}(?:링크|홈페이지|사이트|URL|접수|신청)|(?:링크|신청).{0,10}프로필|link\s+in\s+bio", re.I)
_RACE_HINT = re.compile(r"공식|홈페이지|접수|신청|마라톤|대회|트레일|레이스|철인|애슬론|아쿠아슬론|그란폰도|race|sign\s*up", re.I)


def _post_links(post: InstagramPost, account: Account) -> list[PostLink]:
    caption = post.caption
    if any(pattern.search(caption) for pattern in (_EXCLUDED, _PRO_ONLY, _NOT_RACE)):
        return []
    urls = extract_urls(caption)
    profile = False
    if not any(normalize_link(link) for link in urls) and _PROFILE.search(caption):
        website = getattr(post, "website", None)
        if website:
            target = website if "://" in website else "https://" + website
            url = normalize_link(target) or review_host(target)
            if url:
                urls, profile = [url], True
        if not urls and _RACE_HINT.search(caption):
            urls, profile = [""], True
    # Only report untrusted links if the post could be an announcement, or contains just a URL.
    links = [url for url in urls if normalize_link(url)]
    if not links and (profile or _RACE_HINT.search(caption) or len(caption.split()) <= 2):
        links = urls[:1]
    return [PostLink(url, post.permalink, account.username, account.disciplines,
                     bool(_ADDITIONAL.search(caption)), profile, caption) for url in links[:3]]


def _load_accounts(path: Path) -> list[Account]:
    accounts = [Account(
        username=row["username"], organizer=row.get("organizer", ""),
        disciplines=tuple(row["disciplines"]), verification_url=row.get("verification_url"),
        account_type=row.get("account_type", "organizer"), display_name=row.get("display_name", ""),
    ) for row in json.loads(path.read_text(encoding="utf-8"))]
    if (
        not accounts
        or any(not isinstance(a.username, str) or not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.]{0,29}", a.username)
               or a.account_type not in {"organizer", "creator", "platform", "community"}
               or (a.account_type == "organizer" and not a.organizer)
               for a in accounts)
        or len({account.username.lower() for account in accounts}) != len(accounts)
        or any(not account.disciplines or set(account.disciplines) - DISCIPLINES.keys() for account in accounts)
    ):
        raise ValueError("추적 계정 목록의 계정명과 종목을 확인하세요")
    return accounts


def _extract_from_post(
    client: InstagramClient, post: InstagramPost, image_limit: int, extractor: PostExtractor,
) -> tuple[list[RaceAnnouncement], list[str], bool]:
    events: list[RaceAnnouncement] = []
    errors: list[str] = []
    categories = []

    retried = False

    def read(image: bytes | None) -> None:
        nonlocal retried
        try:
            result = extractor(post.caption, image)
        except InvalidExtraction:
            if retried:
                raise
            retried = True
            result = extractor(post.caption, image)
        categories.append(result.category)
        events.extend(result.events)

    images_read = 0
    for url in post.image_urls[:image_limit]:
        try:
            image = client.fetch_image(url)
            images_read += 1
            read(image)
        except (InstagramError, ValueError) as exc:
            errors.append(str(exc))
        except RuntimeError as exc:
            errors.append(str(exc))
            break
    if not images_read and post.caption.strip():
        try:
            read(None)
        except (RuntimeError, ValueError) as exc:
            errors.append(str(exc))
    rejected = any(c in {"unrelated", "overseas"} for c in categories)
    return events, errors, bool(events) or "domestic" in categories or not rejected


def collect_posts(
    client: InstagramClient, accounts: list[Account], since: datetime, event_from: date,
    post_limit: int, image_limit: int, *, extractor: PostExtractor | None = None,
    post_links: list[PostLink] | None = None,
) -> tuple[list[Candidate], list[dict], list[dict]]:
    candidates: list[Candidate] = []
    checks: list[dict] = []
    issues: list[dict] = []
    seen_posts: set[tuple[str, str]] = set()
    for i, account in enumerate(accounts):
        check = {"username": account.username, "account_type": account.account_type, "posts": 0, "eligible": 0}
        checks.append(check)
        try:
            posts = client.fetch_posts(account.username, since, post_limit)
        except InstagramAuthError as exc:
            check["error"] = True
            rest = accounts[i + 1:]
            issues.append({"message": f"인스타그램 공통 인증 오류. {exc}. 후속 계정 {len(rest)}개 조회 생략"})
            checks.extend({"username": a.username, "account_type": a.account_type, "posts": 0,
                           "eligible": 0, "error": True, "skipped": True} for a in rest)
            break
        except InstagramError as exc:
            issues.append({"username": account.username, "message": str(exc)})
            check["error"] = True
            continue
        trusted = account.account_type == "organizer"
        extract = extractor or (extract_announcement if trusted else extract_leads)
        check["posts"] = len(posts)
        if posts:
            check["oldest"] = min(post.timestamp for post in posts).isoformat()
        for post in posts:
            check_key = (post.id, account.username)
            if check_key in seen_posts:
                continue
            seen_posts.add(check_key)
            references = _post_links(post, account) if post_links is not None else []
            if post_links is not None and references and not post.image_urls[:image_limit]:
                # A bare URL or a short signup pointer has no substantive text to classify.
                body = re.sub(r"(?:https?://|www\.)\S+", "", post.caption, flags=re.I)
                if not re.sub(r"공식|홈페이지|프로필|링크|대회|신청|추가|접수|취소분|에서|또는|은|는|[\s:·]", "", body):
                    post_links.extend(references)
                    continue
            events, errors, allow_links = _extract_from_post(client, post, image_limit, extract)
            if post_links is not None and allow_links:
                post_links.extend(references)
            issues.extend({"username": account.username, "source_url": post.permalink, "message": error}
                          for error in errors)
            for event in events:
                end_date = date.fromisoformat(event.event_end_date or event.event_date)
                if end_date >= event_from and event.discipline in account.disciplines:
                    candidates.append(Candidate(
                        event, post.permalink, account.organizer if trusted else "", post.timestamp,
                        verification_url=account.verification_url if trusted else None,
                        username=account.username, account_type=account.account_type,
                    ))
                    check["eligible"] += 1
    return candidates, checks, issues


def _iso_month(month: date) -> str:
    return month.strftime("%Y-%m")


def read_race_rows(candidates: list[Candidate], api_base: str = config.API_BASE,
                   *, full_years: bool = False) -> list[dict]:
    """Only date-bounded public list GETs. Other filters create search analytics."""
    if not candidates:
        return []
    first_day = min(date.fromisoformat(item.event.event_date) for item in candidates)
    last_day = max(date.fromisoformat(item.event.event_end_date or item.event.event_date) for item in candidates)
    # A previously posted schedule may differ from a dated correction.
    first_month = _iso_month(first_day - timedelta(days=45))
    last_month = _iso_month(last_day + timedelta(days=45))
    if full_years:
        # Organizer URLs can stay the same after a postponement of several months.
        first_month = min(first_month, f"{first_day.year}-01")
        last_month = max(last_month, f"{last_day.year}-12")
    params = {"month_from": first_month, "month_to": last_month, "per_page": _PUBLIC_DB_PAGE_SIZE}
    rows: list[dict] = []
    total = None
    with requests.Session() as session:
        session.headers["User-Agent"] = "EnduroHubPreview/1.0"
        page = 1
        while total is None or len(rows) < total:
            try:
                response = session.get(f"{api_base.rstrip('/')}/api/v1/races/",
                                       params={**params, "page": page}, timeout=20, allow_redirects=False)
                if response.status_code != 200:
                    raise ValueError
                result = response.json()
                applied = result["applied"]
                matches_period = (applied["monthFrom"], applied["monthTo"]) == (first_month, last_month)
                items, count = result["results"], result["count"]
                if (not matches_period or type(count) is not int or count < 0 or not isinstance(items, list)
                        or not items and len(rows) < count or total is not None and count != total):
                    raise ValueError
                total = count
                rows.extend(items)
                page += 1
            except (KeyError, TypeError, ValueError, requests.RequestException):
                raise RuntimeError("엔듀로허브 대회 목록을 완전히 읽을 수 없습니다") from None
    if len(rows) != total or len({row["id"] for row in rows}) != total:
        raise RuntimeError("엔듀로허브 대회 목록에 중복 또는 누락이 있습니다")
    return rows


def _title_key(title: str, year: str) -> tuple[str, tuple[str, ...]]:
    title = normalize("NFKC", title).casefold().strip()
    title = _TITLE_STATUS.sub("", title).strip().removesuffix("대회").rstrip()
    title = re.sub(rf"^(?:{year}\s*년?\s+)|(?:\s+{year}\s*년?)$", "", title)
    return "".join(char for char in title if char.isalnum()), tuple(_TITLE_NUMBERS.findall(title))


def _title_matches(title: str, other: str, year: str) -> bool:
    first, numbers = _title_key(title, year)
    second, other_numbers = _title_key(other, year)
    if not first or not second or numbers != other_numbers:
        return False
    return first == second or (
        min(len(first), len(second)) >= 12
        and SequenceMatcher(None, first, second, autojunk=False).ratio() >= 0.93
    )


def _shortcode(url: str | None) -> str | None:
    try:
        parts = urlsplit(url or "")
        if parts.scheme != "https" or parts.hostname not in {"instagram.com", "www.instagram.com"}:
            return None
    except ValueError:
        return None
    match = _POST_PATH.fullmatch(parts.path)
    return match[1] if match else None


def _compatible_sport(discipline: str, row: dict, year: str) -> bool:
    if row["sport"] not in {_DB_SPORT[discipline], discipline}:
        return False
    normalized = _title_key(row["title"], year)[0]
    if discipline == "triathlon":
        return not any(word in normalized for word in ("듀애슬론", "듀에슬론", "duathlon", "아쿠아슬론", "aquathlon"))
    if discipline == "duathlon":
        return "아쿠아슬론" not in normalized and "aquathlon" not in normalized
    if discipline == "aquathlon":
        return "듀애슬론" not in normalized and "duathlon" not in normalized
    return True


def _date_overlap(event: RaceAnnouncement, row: dict) -> bool:
    date_in_db = row["raceDate"]
    return event.event_date <= date_in_db <= (event.event_end_date or event.event_date)


def _proposed_changes(candidate: Candidate, row: dict, direct_source: bool, today: date) -> dict:
    event = candidate.event
    values = {"registrationStart": event.registration_start, "registrationEnd": event.registration_end}
    if direct_source:
        values.update({"raceDate": event.event_date, "raceEndDate": event.event_end_date,
                       "location": event.location})
    current_status = {"upcoming": "upcoming", "registration_open": "open", "registration_closed": "closed"}
    # A dated announcement is not proof that entries are still open today.
    if (candidate.published_at and candidate.published_at.astimezone(_SEOUL).date() >= today - timedelta(days=7)
            and event.registration_status in {"sold_out", "closed"} and event.registration_status_evidence
            and current_status.get(row.get("status")) in {"upcoming", "open"}):
        values["registrationStatus"] = event.registration_status
    changes = {}
    for field, value in values.items():
        old = current_status.get(row.get("status")) if field == "registrationStatus" else row.get(field)
        if value is not None and " ".join(str(value).split()) != " ".join(str(old).split()):
            changes[field] = {"old": old, "new": value}
    return changes


def compare_candidates(candidates: list[Candidate], rows: list[dict], today: date) -> dict[str, list[dict]]:
    buckets: dict[str, list[dict]] = {"new": [], "changes": [], "duplicates": [], "unchanged": []}
    leads: list[Candidate] = []
    by_event: dict[tuple[str, str, str], list[Candidate]] = {}
    for candidate in candidates:
        event = candidate.event
        if (candidate.account_type != "organizer" or event.amateur_evidence == UNKNOWN_ELIGIBILITY
                or event.registration_phase == "additional"):
            leads.append(candidate)
            continue
        key = (event.event_date, event.discipline, _title_key(event.title, event.event_date[:4])[0])
        by_event.setdefault(key, []).append(candidate)
    for _, same_event in sorted(by_event.items()):
        candidate = max(same_event, key=lambda item: item.published_at or datetime.min.replace(tzinfo=_SEOUL))
        event = candidate.event
        year = event.event_date[:4]
        sources = list(dict.fromkeys(item.source_url for item in same_event))
        codes = {code for url in sources if (code := _shortcode(url))}
        exact: set[int] = set()
        matches: list[dict] = []
        for row in rows:
            if not _compatible_sport(event.discipline, row, year):
                continue
            if not _title_matches(event.title, row["title"], year):
                continue
            same_post = any(_shortcode(row.get(field)) in codes for field in ("sourceUrl", "officialUrl"))
            if same_post:
                exact.add(row["id"])
            if same_post or _date_overlap(event, row):
                matches.append(row)
        changes: dict = {}
        if not matches:
            bucket = "new"
        elif len(matches) > 1:
            bucket = "duplicates"
        else:
            row = matches[0]
            direct = row["id"] in exact
            same_name_and_day = (_title_key(event.title, year) == _title_key(row["title"], year)
                                 and event.event_date == row["raceDate"])
            if direct or same_name_and_day:
                changes = _proposed_changes(candidate, row, direct, today)
            bucket = "changes" if changes else "unchanged" if direct else "duplicates"
        buckets[bucket].append({
            "event": event.model_dump(mode="json"), "organizer": candidate.organizer,
            "source_url": candidate.source_url, "sources": sources,
            "published_at": candidate.published_at.isoformat() if candidate.published_at else None,
            "matches": [{key: row[key] for key in ("id", "slug", "title", "sport", "raceDate")} for row in matches],
            "changes": changes,
        })
    review = []
    if leads:
        # Only confirmed organizer notices can suggest new rows or changes. Reposts
        # can add context but must never supply registration dates or closure status.
        from .official_comparison import compare

        confirmed = {(item["event"]["event_date"], item["event"]["discipline"],
                      _title_key(item["event"]["title"], item["event"]["event_date"][:4])[0]): item
                     for entries in buckets.values() for item in entries}
        remaining = []
        for lead in leads:
            event = lead.event
            key = (event.event_date, event.discipline, _title_key(event.title, event.event_date[:4])[0])
            if key in confirmed and event.registration_phase != "additional":
                sources = confirmed[key]["sources"]
                if lead.source_url not in sources:
                    sources.append(lead.source_url)
            else:
                remaining.append(lead)
        compare([], remaining, rows, today, review)
    # The lead comparison above already checked its own review entries.
    held = []
    review_unmatched(buckets["new"], held, rows)
    if review or held:
        buckets["review"] = review + held
    return buckets


def build_report(candidates: list[Candidate], rows: list[dict], today: date) -> dict:
    buckets = compare_candidates(candidates, rows, today)
    return {
        "db_write": False,
        "db_rows_compared": len(rows),
        "counts": {name: len(items) for name, items in buckets.items()},
        "discipline_counts": {discipline: {name: sum((item.get("event") or item)["discipline"] == discipline for item in items)
                                            for name, items in buckets.items()}
                              for discipline in DISCIPLINES},
        **buckets,
    }


def _publish(report: dict, notify_admin: bool) -> int:
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if notify_admin:
        from .celery_app import queue_review_report

        queue_review_report(report)
    return 2 if report["status"] in {"blocked", "failed"} else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="인스타그램 아마추어 대회 후보 미리보기 (DB 읽기 전용)")
    parser.add_argument("--notify-admin", action="store_true", help="관리자 검토 메일을 발송 대기열에 등록")
    parser.add_argument("--accounts", type=Path, default=Path(__file__).with_name("instagram_accounts.json"))
    parser.add_argument("--list-accounts", action="store_true", help="추적 계정과 검증 출처를 JSON으로 표시")
    parser.add_argument("--since-days", type=int, choices=range(1, 366), metavar="1..365", default=120)
    parser.add_argument("--posts-per-account", type=int, choices=range(1, 51), metavar="1..50", default=8)
    parser.add_argument("--images-per-post", type=int, choices=range(4), metavar="0..3", default=1)
    parser.add_argument("--event-from", type=date.fromisoformat, help="개최일 하한 (YYYY-MM-DD, 기본값 오늘)")
    options = parser.parse_args()
    try:
        accounts = _load_accounts(options.accounts)
    except (KeyError, TypeError, ValueError, OSError) as exc:
        parser.error(f"추적 계정 목록을 읽을 수 없습니다 ({type(exc).__name__})")
    if options.list_accounts:
        print(json.dumps([asdict(account) for account in accounts], ensure_ascii=False, indent=2))
        return 0

    now = datetime.now(_SEOUL)
    credentials = {name: os.environ.get(name, "").strip()
                   for name in ("INSTAGRAM_ACCESS_TOKEN", "INSTAGRAM_IG_USER_ID")}
    missing = [name for name, value in credentials.items() if not value]
    if not os.environ.get("LLM_API_KEY", "").strip():
        missing.append("LLM_API_KEY")
    if missing:
        return _publish({"source": "instagram_business_discovery", "status": "blocked",
                         "checked_at": now.isoformat(), "missing_config": missing, "db_write": False,
                         "issues": [{"message": "인스타그램 조회 설정 누락 " + ", ".join(missing)}]},
                        options.notify_admin)
    try:
        config.require_llm_key()
        client = InstagramClient(credentials["INSTAGRAM_ACCESS_TOKEN"], credentials["INSTAGRAM_IG_USER_ID"])
        links: list[PostLink] = []
        candidates, checks, issues = collect_posts(client, accounts, now - timedelta(days=options.since_days),
                                                   options.event_from or now.date(), options.posts_per_account,
                                                   options.images_per_post, extractor=extract_leads, post_links=links)
        if links:
            from .official_preview import instagram_link_report

            preview = instagram_link_report(candidates, links, issues, options.event_from or now.date(), now.date())
        else:
            preview = build_report(candidates, read_race_rows(candidates), now.date())
    except (InstagramError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    status = "failed" if all(check.get("error") for check in checks) else "partial" if issues else "ok"
    report = {"source": "instagram_business_discovery", "status": status, "checked_at": now.isoformat(),
              "accounts": checks, "issues": issues, **preview}
    return _publish(report, options.notify_admin)


if __name__ == "__main__":
    raise SystemExit(main())
