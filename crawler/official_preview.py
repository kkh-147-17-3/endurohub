"""Read-only discovery of amateur races from Korean organizers and entry operators."""

import argparse
from collections import Counter
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import date, datetime, timedelta
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit
from typing import TypeVar

import requests
from pydantic import BaseModel

from . import config, instagram_official, official_cycling, official_swimming, official_swimming_notices, official_trail
from .instagram_client import InstagramClient
from .instagram_extract import InstagramExtraction, extract_leads
from .instagram_preview import Candidate, DISCIPLINES, PostLink, _SEOUL, _load_accounts, build_report, collect_posts, read_race_rows
from .official_comparison import attach_leads, compare, group_leads, same_event, unverified_entry
from .official_documents import read_document
from .official_extract import Assessment, OfficialRace, VerifiedRegistrationDeadline, assess
from .official_source import OfficialAttachment, OfficialFetcher, OfficialPage, allowed_url
from .official_calendars import JEJU, JEJU_SCHEDULE, JEJU_SCHEDULE_SHA256
from .official_link_discovery import Verified, resolve_post_links
from .official_swimming_notice_match import select_notice, superseded_ends


logger = logging.getLogger("marathon_crawler")
SOURCES = {"trail_running": official_trail, "swimming": official_swimming, "cycling": official_cycling}
_WATCHLIST = Path(__file__).with_name("instagram_accounts.json")
_Result = TypeVar("_Result", bound=BaseModel)


def write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    file = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    temporary = Path(file.name)
    try:
        with file:
            json.dump(report, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        # Windows requires a closed handle for both replace and cleanup.
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _cached(cache: Path | None, inputs: list, schema: type[_Result], extract: Callable[[], _Result]) -> _Result:
    if not cache:
        return extract()
    # Hash content, never temporary Instagram CDN URLs. Always refresh the DB comparison.
    key = [config.EXTRACTION_MODEL, config.EXTRACTION_EFFORT, *inputs]
    digest = hashlib.sha256(json.dumps(key, sort_keys=True).encode()).hexdigest()
    path = cache / f"{digest}.json"
    if path.is_file():
        try:
            return schema.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    result = extract()
    write_report(path, result.model_dump(mode="json"))
    return result


def _instagram_leads(sports: set[str], now: datetime, lower: date, posts: int,
                     report: dict, cache: Path | None, post_links: list[PostLink]) -> list[Candidate]:
    accounts = [a for a in _load_accounts(_WATCHLIST) if sports.intersection(a.disciplines)]
    token = os.getenv("INSTAGRAM_ACCESS_TOKEN", "")
    user_id = os.getenv("INSTAGRAM_IG_USER_ID", "")
    if not token or not user_id:
        report["issues"].append({"message": "인스타그램 조회 설정이 없습니다"})
        return []
    client = InstagramClient(token, user_id)

    def extract(caption: str, image: bytes | None) -> InstagramExtraction:
        inputs = ["instagram-v3", caption, hashlib.sha256(image).hexdigest() if image else None]
        return _cached(cache, inputs, InstagramExtraction, lambda: extract_leads(caption, image))

    candidates, accounts_checked, issues = collect_posts(
        client, accounts, now - timedelta(days=120), lower, posts, 1, extractor=extract, post_links=post_links,
    )
    report["instagram_accounts"] = accounts_checked
    report["issues"].extend(issues)
    return [candidate for candidate in candidates if candidate.event.discipline in sports]


def _current_status(race: OfficialRace, today: date) -> OfficialRace:
    # A static countdown may still be in the HTML after entries have opened.
    start, end = race.registration_start, race.registration_end
    day = today.isoformat()
    if ((race.registration_status == "upcoming" and start and day > start)
            or (race.registration_status == "open" and (start and day < start or end and day > end))):
        return race.model_copy(update={"registration_status": "unknown", "registration_status_evidence": None})
    return race


def _collect(sport: str, years: set[int], lower: date, limit: int | None,
             cache: Path | None, report: dict, now: datetime) -> list[tuple[Candidate, tuple[str, ...]]]:
    adapter = SOURCES[sport]
    issues = report["issues"]
    candidates = []
    with requests.Session() as session:
        session.trust_env = False
        session.headers["User-Agent"] = "EnduroHubPreview/1.0"
        fetch = OfficialFetcher(session, adapter.HOSTS, issues)
        pages = {page.url: page for page in adapter.discover(fetch, years)}
        for page in pages.values():
            if not page.event_date and sport != "swimming":
                report["review"].append({"title": page.title, "source_url": page.url, "discipline": sport,
                                         "reason": "공식 페이지에서 개최 날짜를 확인할 수 없음"})
        active = sorted(
            (page for page in pages.values()
             if ((page.event_date and (page.event_end_date or page.event_date) >= lower.isoformat())
                 or (sport == "swimming" and not page.event_date))),
            key=lambda page: (page.event_date or "9999", page.url),
        )
        selected = active[:limit]
        report["discovery"][sport] = {
            "found": len(pages), "in_period": len(active), "selected": len(selected),
            "organizers": dict(Counter(page.organizer for page in pages.values())),
        }
        notices = ()
        incomplete_notice_hosts = set()
        if sport == "swimming" and selected:
            hosts = {host for page in selected if (host := urlsplit(page.url).hostname)}
            issue_start = len(issues)
            notices = tuple(official_swimming_notices.discover_notices(fetch, years, hosts=hosts))
            incomplete_notice_hosts = {
                urlsplit(issue["source_url"]).hostname for issue in issues[issue_start:]
            }
        for page in selected:
            if urlsplit(page.url).hostname in incomplete_notice_hosts:
                notice, deadline_issue = None, "공식 접수 변경 공지를 완전히 확인하지 못했습니다."
            else:
                notice, deadline_issue = select_notice(page, notices) if notices else (None, "")
            deadline_update = None
            if notice and notice.registration_end:
                deadline_update = VerifiedRegistrationDeadline(
                    notice.url, notice.registration_end, notice.deadline or notice.registration_end,
                    superseded_ends(page, notices, notice),
                )
                report.setdefault("registration_deadline_notices", []).append({
                    "source_url": page.url,
                    "title": page.title,
                    "notice_url": notice.url,
                    "published_at": notice.posted_at,
                    "previous_deadline": notice.previous_deadline or notice.previous_end,
                    "deadline": deadline_update.deadline,
                })
            if result := _assess_page(
                page, sport, fetch, years, lower, cache, report, now.date(),
                deadline_update=deadline_update, deadline_issue=deadline_issue, checked_at=now,
            ):
                candidates.append(result)
    return candidates


_SWIM_DOCUMENT_LIMIT = 6
_SWIM_IMAGE_LIMIT = 4
_DOCUMENT_TEXT_LIMIT = 28000


_REVISED_GUIDE = re.compile(r"[_\s(]*(?:재공지|수정본?|변경본?)\s*([0-9]+차)?\)?$")
_DOCUMENT_FORMAT = {"pdf": 0, "hwpx": 1, "hwp": 2, "image": 3}


def _swim_document_groups(items: tuple[OfficialAttachment, ...]) -> list[list[OfficialAttachment]]:
    # The same organizer often embeds identical PDF and Hancom versions of a guide.
    # A marked revision supersedes only the original with the same name in the same notice.
    groups: dict[tuple[str, str], list[tuple[int, OfficialAttachment]]] = {}
    for item in dict.fromkeys(items):
        stem = Path(item.name).stem
        key = item.url
        revision = 0
        if stem and item.kind in {"pdf", "hwp", "hwpx"}:
            if match := _REVISED_GUIDE.search(stem):
                stem = stem[:match.start()]
                revision = int((match[1] or "1차")[:-1])
            key = "".join(stem.split())
        groups.setdefault((item.page_url, key), []).append((revision, item))
    result = []
    for members in groups.values():
        latest = max(version for version, _ in members)
        result.append(sorted((item for version, item in members if version == latest),
                             key=lambda item: _DOCUMENT_FORMAT.get(item.kind, 4)))
    return result


def _swim_attachments(page: OfficialPage, fetch: OfficialFetcher, report: dict
                      ) -> tuple[OfficialPage, tuple[bytes, ...], str]:
    if not page.attachments:
        return page, (), ""
    texts = [page.text]
    evidence = list(page.evidence_urls)
    images: list[bytes] = []
    problems = []
    reads = report.setdefault("attachment_reads", [])
    documents = _swim_document_groups(page.attachments)
    if len(documents) > _SWIM_DOCUMENT_LIMIT:
        problems.append("일부 첨부 요강이 판독 한도를 초과했습니다.")
    for alternatives in documents[:_SWIM_DOCUMENT_LIMIT]:
        for item in alternatives:
            recorded = {"source_url": item.page_url or page.url, "kind": item.kind, "status": "read"}
            safe_link = official_swimming.attachment_url(item.url)
            if safe_link and not urlsplit(safe_link).query:
                recorded["url"] = safe_link
            reads.append(recorded)
            try:
                body = fetch.attachment(item, official_swimming.attachment_url)
                text, visuals = read_document(item.kind, body)
            except (OSError, ValueError, requests.RequestException):
                recorded["status"] = "unread"
                continue
            if text:
                texts.append(text)
            if len(visuals) + len(images) > _SWIM_IMAGE_LIMIT:
                recorded["status"] = "partial"
                problems.append("일부 첨부 이미지가 판독 한도를 초과했습니다.")
            images.extend(visuals[:max(0, _SWIM_IMAGE_LIMIT - len(images))])
            if link := recorded.get("url"):
                evidence.append(link)
            elif item.page_url and allowed_url(item.page_url, fetch.hosts):
                evidence.append(item.page_url)
            break
        else:
            problems.append("읽지 못한 첨부 요강이 있습니다.")
    text = "\n\n".join(texts)
    if len(text) > _DOCUMENT_TEXT_LIMIT:
        problems.append("공식 본문과 첨부 요강이 함께 판독할 수 있는 길이를 초과했습니다.")
        per_source = max(1, (_DOCUMENT_TEXT_LIMIT - len(texts) * 2) // len(texts))
        text = "\n\n".join(part[:per_source] for part in texts)
    enriched = replace(page, text=text, evidence_urls=tuple(dict.fromkeys(evidence)))
    return enriched, tuple(images), " ".join(dict.fromkeys(problems))


def _assess_page(
    page: OfficialPage, sport: str, fetch: OfficialFetcher, years: set[int], lower: date,
    cache: Path | None, report: dict, today: date, *,
    deadline_update: VerifiedRegistrationDeadline | None = None,
    deadline_issue: str = "", checked_at: datetime | None = None,
) -> tuple[Candidate, tuple[str, ...]] | None:
    issues = report["issues"]
    if not allowed_url(page.url, fetch.hosts) or page.discipline != sport:
        issues.append({"source_url": page.url, "title": page.title, "discipline": sport or "unknown",
                       "message": "공식 출처 또는 종목 불일치"})
        return None
    document_images = ()
    incomplete = ""
    if sport == "swimming":
        page, document_images, incomplete = _swim_attachments(page, fetch, report)
    links = (*page.evidence_urls, *page.image_urls[:2])
    if deadline_update:
        links = tuple(dict.fromkeys((*links, deadline_update.url)))
    source = {"source_url": page.url, "title": page.title or "공식 링크 대회명 확인", "discipline": sport or "unknown",
              "event_date": page.event_date, "event_end_date": page.event_end_date,
              "organizer": page.organizer, "sources": [page.url, *links],
              "location": page.location, "registration_start": page.registration_start,
              "registration_end": deadline_update.end_date if deadline_update else page.registration_end,
              "registration_status": page.status,
              "registration_url": page.registration_url}
    if deadline_issue:
        report["review"].append({**source, "reason": " ".join(filter(None, [deadline_issue, incomplete]))})
        return None
    if page.url == JEJU and page.image_urls == (JEJU_SCHEDULE,):
        # Pin the exact organizer slide, without extending the allowlist to a shared CDN.
        poster = OfficialFetcher(fetch.session, {"cdn.imweb.me"}, issues, allowed_urls={JEJU_SCHEDULE})
        schedule = poster.poster(JEJU_SCHEDULE)
        if hashlib.sha256(schedule).hexdigest() != JEJU_SCHEDULE_SHA256:
            report["review"].append({**source, "reason": "제주 공식 일정표 변경 또는 조회 실패"})
            return None
        # Slide 11 separates April 8 check-in from all three stage starts.
        page = replace(page, location="제주 성읍민속마을·하도해수욕장·조랑말체험공원",
                       text=page.text + "\n제주 100K 공식 일정표 기준 4월 8일 체크인, 4월 9~11일 스테이지 경기.")
        images = (schedule,)
    else:
        images = (*tuple(fetch.poster(url) for url in page.image_urls[:2]), *document_images)
    if not all(images):
        report["review"].append({**source, "reason": "공식 요강 이미지 조회 실패"})
        return None
    try:
        materials = asdict(page)
        del materials["attachments"]
        version = "official-swimming-documents-v2" if sport == "swimming" else "official-v5"
        if urlsplit(page.url).hostname == "korea50k.com":
            version = "official-korea50k-age-v1"
        if page.url == "https://www.osk.run/46":
            version = "official-osk-regulations-v1"
        inputs = [version, materials, [hashlib.sha256(image).hexdigest() for image in images]]
        if deadline_update:
            inputs += ["registration-deadline-notice-v1", asdict(deadline_update)]
        result = _cached(cache, inputs, Assessment, lambda: assess(page, images, deadline_update=deadline_update))
    except (RuntimeError, ValueError) as exc:
        issues.append({**source, "message": f"공식 요강 판독 실패 ({type(exc).__name__})"})
        return None
    race = result.event
    if result.decision != "amateur" or not race:
        bucket = "excluded" if result.decision == "excluded" and not incomplete else "review"
        report[bucket].append({**source, "reason": " ".join(filter(None, [result.reason, incomplete]))})
        return None
    if int(race.event_date[:4]) not in years or (race.event_end_date or race.event_date) < lower.isoformat():
        return None
    organizer = race.host_organizer or page.organizer
    if sport == "swimming" and not page.event_date:
        incomplete = " ".join(filter(None, [incomplete, "요강에서 읽은 개최일을 확인해 주세요."]))
    if deadline_update and race.registration_status in {"closed", "sold_out"}:
        deadline = datetime.fromisoformat(deadline_update.deadline)
        pending = (checked_at < deadline if checked_at and deadline.tzinfo
                   else deadline_update.end_date >= today.isoformat())
        if pending:
            incomplete = " ".join(filter(None, [incomplete, "연장 마감 전 접수 마감 표시를 확인해 주세요."]))
            race = race.model_copy(update={"registration_status": "unknown", "registration_status_evidence": None})
    return Candidate(_current_status(race, today), page.url, organizer, review_reason=incomplete), links


def _discover_links(links: list[PostLink], verified: list[Verified], sports: set[str], years: set[int],
                    lower: date, report: dict, today: date, cache: Path | None, limit: int | None = None) -> None:
    def inspect(page: OfficialPage, fetch: OfficialFetcher) -> Verified | None:
        return _assess_page(page, page.discipline, fetch, years, lower, cache, report, today)

    resolve_post_links(links, verified, sports, years, lower, report, inspect, limit)


def instagram_link_report(candidates: list[Candidate], links: list[PostLink], issues: list[dict],
                          lower: date, today: date) -> dict:
    """Also resolve link-only posts in the standalone preview, without exposing approval IDs."""
    report = {"review": [], "excluded": [], "issues": issues, "db_write": False}
    verified: list[Verified] = []
    years = set(range(lower.year, max(today.year, lower.year) + 2))
    _discover_links(links, verified, set(DISCIPLINES), years, lower, report, today, None)
    rows = read_race_rows([c for c, _ in verified] + candidates, full_years=True)
    posts = {link.permalink for link in links}
    linked, other = [], []
    for c in candidates:
        if c.source_url in posts or any(same_event(c.event, official.event) for official, _ in verified):
            linked.append(c)
        else:
            other.append(c)
    compared = compare(verified, linked, rows, today, report["review"])
    remaining = build_report(other, rows, today)
    for bucket in (*compared["counts"], "review"):
        entries = report["review"] if bucket == "review" else compared[bucket]
        for entry in entries:
            entry.pop("approval_id", None)
        report[bucket] = entries + remaining.get(bucket, [])
    report["db_rows_compared"] = len(rows)
    report["counts"] = {key: len(report[key]) for key in (*compared["counts"], "review")}
    report["discipline_counts"] = _discipline_counts(report, set(DISCIPLINES))
    return report


def _discipline_counts(report: dict, sports: set[str]) -> dict:
    return {
        sport: {key: sum((item.get("event") or item)["discipline"] == sport for item in report[key])
                for key in dict.fromkeys((*report["counts"], "review", "excluded"))}
        for sport in sorted(sports)
    }


def _verify_posts(leads: list[Candidate], verified: list[tuple[Candidate, tuple[str, ...]]], rows: list[dict],
                  years: set[int], lower: date, cache: Path | None, report: dict, today: date) -> list[Candidate]:
    """Keep social claims separate from the organizer evidence used to build each proposal."""
    remaining = []
    with requests.Session() as session:
        session.trust_env = False
        session.headers["User-Agent"] = "EnduroHubPreview/1.0"
        fetch = OfficialFetcher(session, instagram_official.HOSTS, report["issues"],
                                allowed_urls=instagram_official.URLS)
        for group in group_leads(leads):
            if any(same_event(group[0].event, item.event) for item, _ in verified):
                remaining.extend(group)
                continue
            # Prefer an explicit link for generic titles such as '롱런'.
            lead = max(group, key=lambda c: (c.event.registration_url in instagram_official.URLS,
                                             c.verification_url in instagram_official.URLS, bool(c.organizer)))
            campaign = instagram_official.campaign_for(lead, rows)
            if campaign:
                # Never re-read a previously resolved link through a less restrictive parser.
                if any(e["source_url"] == campaign.url for e in report["excluded"]):
                    continue
                held = next((e for e in report["review"] if e.get("source_url") == campaign.url), None)
                if held:
                    held["matches"] = unverified_entry(group, rows)["matches"]
                    attach_leads(held, group)
                    continue
                index = next((i for i, (c, _) in enumerate(verified) if c.source_url == campaign.url), None)
                if index is not None:
                    known, evidence = verified[index]
                    verified[index] = (replace(known, review_reason="게시물과 공식 안내의 대회명 또는 개최일 불일치"),
                                       evidence)
                    remaining.extend(group)
                    continue
            page = instagram_official.verify_lead(lead, rows, fetch)
            if not page:
                remaining.extend(group)
                continue
            before = len(report["review"])
            result = _assess_page(page, page.discipline, fetch, years, lower, cache, report, today)
            if result:
                verified.append(result)
                # An independently matched alias can now use the canonical organizer title.
                remaining.extend(replace(item, event=item.event.model_copy(update={"title": page.title}))
                                 for item in group)
            elif len(report["review"]) > before:
                entry = report["review"][-1]
                entry["matches"] = unverified_entry(group, rows)["matches"]
                attach_leads(entry, group)
            elif not any(item["source_url"] == page.url for item in report["excluded"]):
                remaining.extend(group)
    return remaining


def run(*, sports: set[str] | None = None, years: set[int] | None = None, event_from: date | None = None,
        limit: int | None = None, instagram_posts: int = 0, cache: Path | None = None) -> dict:
    now = datetime.now(_SEOUL)
    sports = sports or set(DISCIPLINES if instagram_posts else SOURCES)
    years = years or {now.year, now.year + 1}
    lower = event_from or now.date()
    if not sports <= DISCIPLINES.keys() or len(years) > 3 or not 2000 <= min(years) <= max(years) <= 2099:
        raise ValueError("종목 또는 조회 연도 오류 (2000~2099년 중 최대 3개)")
    if (limit is not None and limit < 1) or not 0 <= instagram_posts <= 50:
        raise ValueError("종목별 판독 한도는 1 이상, 인스타그램 게시물은 0~50개로 지정하세요")
    if not instagram_posts and sports.difference(SOURCES):
        raise ValueError("인스타그램 전용 종목에는 --instagram-posts 1 이상이 필요합니다")
    config.require_llm_key()

    report = {
        "source": "official_organizers", "checked_at": now.isoformat(), "db_write": False,
        "years": sorted(years), "event_from": lower.isoformat(), "discovery": {},
        "model": config.EXTRACTION_MODEL, "reasoning_effort": config.EXTRACTION_EFFORT,
        "issues": [], "excluded": [], "review": [],
    }
    verified = []
    for sport in sorted(sports.intersection(SOURCES)):
        start = len(report["issues"])
        try:
            verified.extend(_collect(sport, years, lower, limit, cache, report, now))
        except Exception as exc:
            config.log_failure(logger, f"{sport} 공식 대회 수집 실패", exc)
            report["issues"].append({"message": f"공식 대회 수집 실패 ({type(exc).__name__})"})
        for issue in report["issues"][start:]:
            issue.setdefault("discipline", sport)
    # Capture the calendar before any link or post can affect a proposal.
    calendar = list(verified)
    leads = []
    post_links: list[PostLink] = []
    if instagram_posts:
        try:
            leads = _instagram_leads(sports, now, lower, instagram_posts, report, cache, post_links)
        except ValueError:
            report["issues"].append({"message": "인스타그램 설정을 확인하세요"})
    leads = [lead for lead in leads if int(lead.event.event_date[:4]) in years]
    if post_links:
        _discover_links(post_links, verified, sports, years, lower, report, now.date(), cache, limit)
    # An incomplete baseline must stop the comparison instead of reporting every race as new.
    rows = read_race_rows([item for item, _ in verified] + leads, full_years=True)
    if leads:
        leads = _verify_posts(leads, verified, rows, years, lower, cache, report, now.date())
    report.update(compare(verified, leads, rows, now.date(), report["review"]))
    if instagram_posts:
        independent = compare(calendar, [], rows, now.date(), [])["new"]
        report["calendar_new"] = independent
    report["discipline_counts"] = _discipline_counts(report, sports)
    report["status"] = "partial" if report["issues"] else "ok"
    if report["issues"] and not verified and not report["review"] and not report["excluded"]:
        report["status"] = "failed"
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="주최사 공식 아마추어 대회 수집 및 DB 대조 (읽기 전용)")
    parser.add_argument("--sport", action="append", choices=sorted(DISCIPLINES), help="여러 번 지정 가능, 기본값 전체")
    parser.add_argument("--year", action="append", type=int, help="개최연도 (기본 올해와 내년)")
    parser.add_argument("--event-from", type=date.fromisoformat, help="종료일 하한 (기본 한국 시간 오늘)")
    parser.add_argument("--limit", type=int, help="종목별 공식 대회 판독 수 제한")
    parser.add_argument("--instagram-posts", type=int, default=0, help="추적 계정별 보조 확인 게시물 수 (0~50)")
    parser.add_argument("--output", type=Path, help="검토용 JSON 파일 경로 (기본 표준 출력)")
    parser.add_argument("--cache-dir", type=Path, help="동일 공지의 판독 결과 재사용 경로")
    parser.add_argument("--notify-admin", action="store_true", help="관리자 검토 메일을 발송 대기열에 등록")
    options = parser.parse_args()
    try:
        report = run(sports=set(options.sport or []), years=set(options.year or []),
                     event_from=options.event_from, limit=options.limit, instagram_posts=options.instagram_posts,
                     cache=options.cache_dir)
        if options.output:
            write_report(options.output, report)
            print(json.dumps({"output": str(options.output), "status": report["status"], "counts": report["counts"],
                              "review": len(report["review"]), "issues": len(report["issues"])}, ensure_ascii=False))
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        if options.notify_admin:
            from .celery_app import queue_review_report

            queue_review_report(report)
        return 2 if report["status"] == "failed" else 0
    except (OSError, RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
