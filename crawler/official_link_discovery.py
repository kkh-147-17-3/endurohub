"""Follow public organizer links independently of dated Instagram announcements."""

from collections import defaultdict
from collections.abc import Callable
from dataclasses import replace
from datetime import date
from urllib.parse import urlsplit

import requests

from . import instagram_official, official_trail
from .instagram_link_page import read_link_page
from .instagram_links import normalize_link, review_host, source_info
from .instagram_preview import Candidate, PostLink
from .official_source import OfficialFetcher, OfficialPage

Verified = tuple[Candidate, tuple[str, ...]]
PageCheck = Callable[[OfficialPage, OfficialFetcher], Verified | None]

_MAX_PAGES = 20


def _metadata(items: list[PostLink]) -> tuple[list[str], list[str]]:
    posts = list(dict.fromkeys(i.permalink for i in items))
    return posts, sorted({i.username for i in items})


def _annotate(entry: dict, items: list[PostLink]) -> None:
    posts, names = _metadata(items)
    entry["reporters"] = sorted(set(entry.get("reporters", [])) | set(names))
    entry["sources"] = list(dict.fromkeys([entry["source_url"], *entry.get("sources", []), *posts]))


def _hold(report: dict, items: list[PostLink], sports: set[str], url: str | None, reason: str) -> None:
    host = review_host(items[0].url) if items[0].url else None
    entry = {
        "source_url": url or items[0].permalink,
        "title": "공식 대회 링크 확인" + (f" ({host})" if host else ""),
        "discipline": next(iter(sports)) if len(sports) == 1 else "unknown", "reason": reason,
    }
    _annotate(entry, items)
    report["review"].append(entry)


def _connect(result: Verified, items: list[PostLink]) -> Verified:
    candidate, links = result
    posts, names = _metadata(items)
    reason = candidate.review_reason
    if any(item.additional for item in items):
        reason = "추가 접수 공지 확인 필요. 일반 접수 기간은 유지됩니다."
    return (replace(candidate, reporters=tuple(sorted(set(candidate.reporters) | set(names))),
                    review_reason=reason), tuple(dict.fromkeys([*links, *posts])))


def resolve_post_links(hints: list[PostLink], verified: list[Verified], sports: set[str], years: set[int],
                       lower: date, report: dict, inspect: PageCheck, limit: int | None = None) -> None:
    """Resolve links before taking the DB snapshot, including when every caption lacks a date."""
    grouped: dict[str, list[PostLink]] = defaultdict(list)
    for hint in hints:
        if sports.intersection(hint.disciplines):
            grouped[normalize_link(hint.url) or hint.url or hint.permalink].append(hint)
    stats = {"posts": len({item.permalink for items in grouped.values() for item in items}),
             "visited": 0, "reused": 0, "verified": 0, "untrusted": 0}
    report["instagram_links"] = stats
    if not grouped:
        return

    checked = {normalize_link(c.source_url): i for i, (c, _) in enumerate(verified)}
    held = {normalize_link(e.get("source_url", "")): e for e in report["review"]}
    excluded = {normalize_link(e["source_url"]) for e in report["excluded"]}
    with requests.Session() as session:
        session.trust_env = False
        session.headers["User-Agent"] = "EnduroHubPreview/1.0"
        for items in grouped.values():
            choices = sports.intersection(d for item in items for d in item.disciplines)
            url = normalize_link(items[0].url)
            info = source_info(url) if url else None
            if not url or not info:
                stats["untrusted"] += 1
                reason = ("프로필의 공식 홈페이지 링크를 확인할 수 없습니다." if not items[0].url else
                          "허용된 공식 안내 주소가 아니어서 방문하지 않았습니다. 원 게시물에서 출처를 확인해 주세요.")
                _hold(report, items, choices, None, reason)
                continue
            organizer, supported = info
            choices.intersection_update(supported)
            if not choices or url in excluded:
                continue
            host = urlsplit(url).hostname
            if not host:
                continue
            issues: list[dict] = []
            fetch = OfficialFetcher(session, {host}, issues, link_policy=normalize_link)
            landing = url
            if url not in checked and url not in held:
                if stats["visited"] >= min(limit or _MAX_PAGES, _MAX_PAGES):
                    _hold(report, items, choices, url, "이번 실행의 공식 링크 판독 한도 초과")
                    continue
                stats["visited"] += 1
                if "trail_running" in choices:
                    target = official_trail.landing_target(url, fetch)
                    if not target:
                        _hold(report, items, choices, url, "여러 대회의 안내가 있어 하나의 공식 요강을 특정할 수 없습니다.")
                        continue
                    url = target
            if url in excluded:
                continue
            if url in checked:
                position = checked[url]
                if verified[position][0].event.discipline in choices:
                    known, evidence = verified[position]
                    if landing != url:
                        evidence = (*evidence, landing)
                    verified[position] = _connect((known, evidence), items)
                    stats["reused"] += 1
                continue
            if url in held:
                _annotate(held[url], items)
                stats["reused"] += 1
                continue
            try:
                page = official_trail.linked_race(url, fetch, years) if "trail_running" in choices else None
                adapter_verified = page is not None
                if not page:
                    page = read_link_page(url, organizer, choices, fetch)
                if page and landing != url:
                    page = replace(page, evidence_urls=(landing, *page.evidence_urls))
            except (ValueError, requests.RequestException):
                page = None
            if not page or page.url != url or (page.discipline and page.discipline not in choices):
                _hold(report, items, choices, url, "공식 페이지 조회 실패" if issues else "공식 페이지에서 대회 한 건을 특정할 수 없습니다.")
                continue
            if page.event_date and (int(page.event_date[:4]) not in years or
                                    (page.event_end_date or page.event_date) < lower.isoformat()):
                continue
            before = {key: len(report[key]) for key in ("issues", "review", "excluded")}
            result = inspect(page, fetch)
            for key, index in before.items():
                for entry in report[key][index:]:
                    _annotate(entry, items)
                    if key == "review":
                        held[url] = entry
                    elif key == "excluded":
                        excluded.add(url)
            if not result:
                continue
            candidate, evidence = result
            if candidate.event.discipline not in choices:
                _hold(report, items, choices, url, "공식 사이트의 종목과 추적 대상 종목이 일치하지 않습니다.")
                continue
            if issues:
                candidate = replace(candidate, review_reason="공식 안내 하위 페이지를 모두 읽지 못했습니다.")
            elif not page.event_date or not page.title or not page.discipline:
                candidate = replace(candidate, review_reason="공식 본문에서 대회명·개최일·종목을 모두 확인할 수 없습니다.")
            elif not instagram_official.campaign_matches(url, page.title, page.event_date[:4]):
                candidate = replace(candidate, review_reason="공식 페이지의 대회명이 등록된 행사와 다릅니다.")
            # The generic reader may see public boards on trusted hosts. Only a known
            # campaign or a dedicated adapter can establish an official event source.
            elif not adapter_verified and url not in instagram_official.URLS:
                candidate = replace(candidate, review_reason="공식 링크에서 읽은 후보입니다. 신규 출처의 대회 정보와 참가 자격을 확인해 주세요.")
            checked[url] = len(verified)
            verified.append(_connect((candidate, evidence), items))
            stats["verified"] += 1
