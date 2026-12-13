"""Resolve federation registration notices for one edition without guessing from deadline order."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta, timezone
from itertools import groupby
import re
from typing import TYPE_CHECKING
from unicodedata import normalize
from urllib.parse import urlsplit

from .instagram_extract import _ADDITIONAL
from .official_source import OfficialPage, allowed_url

if TYPE_CHECKING:
    from .official_swimming_notices import SwimmingNotice


_KST = timezone(timedelta(hours=9))
_YEAR = re.compile(r"(?<!\d)(20\d\d)년?(?!\d)")
_EDITION = re.compile(r"제?0*([1-9]\d{0,2})회(?!장)")
_PREFIX = re.compile(r"^(?:공지|긴급|안내|중요|정정|수정|재공지|변경|연장)+")
_SUFFIX = re.compile(r"(?:참가|요강|신청|접수|등록|모집|마감일?|기간[을이]?|기한|일자|일시|일정|연장|변경|단축|"
                     r"수정|정정|추가|재접수|재공지|공지|안내|알림)+$")
_DIVISION = re.compile(r"(?:유아|유치|초등|중등|고등|학생|대학|일반|성인|전문|동호인|선수|남자|여자|개인|단체)부|"
                       r"(?:개인|단체)(?:전|만)|(?:경영|원영|오리발)(?:수영)?(?:\d+(?:km|m))?")
_CORRECTION = r"(?:정정|단축|수정|앞당|조기마감|변경(?!전|후))"


def _identity(title: str) -> tuple[str, set[str], set[str]]:
    title = normalize("NFKC", title).casefold()
    years = set(_YEAR.findall(title))
    compact = re.sub(r"[^가-힣a-z0-9]", "", _YEAR.sub("", title))
    editions = set(_EDITION.findall(compact))
    name = _EDITION.sub("", compact)
    return _SUFFIX.sub("", _PREFIX.sub("", name)), years, editions


def _matches(page: OfficialPage, notice: SwimmingNotice) -> bool:
    host = urlsplit(page.url).hostname
    if not host or not allowed_url(notice.url, {host}):
        return False
    targets = set(notice.target_urls)
    if targets and not targets.intersection({page.url, page.registration_url, *page.evidence_urls}):
        return False
    race, years, editions = _identity(page.title)
    name, stated, numbered = _identity(notice.title)
    if page.event_date:
        years.add(page.event_date[:4])
        if notice.event_date and not page.event_date <= notice.event_date <= (page.event_end_date or page.event_date):
            return False
    if len(years) > 1 or (stated and stated != years) or (numbered and numbered != editions):
        return False
    if (notice.posted_at and notice.posted_at[:4] not in years and not stated and not notice.event_date
            and not (page.registration_start and page.registration_start[:4] == notice.posted_at[:4])):
        return False
    # A link may identify a notice titled simply "참가 신청 기간 연장". It never
    # overrides a named different event or a different edition.
    stem = _SUFFIX.sub("", _DIVISION.sub("", name))
    if name != race and not (targets and not name) and not (stem and stem == race):
        return False
    if targets or notice.event_date and page.event_date:
        return True
    # Without a direct link, require both a specific name and the same edition/year.
    if len(race) < 5 or editions != numbered:
        return False
    return bool(stated or numbered or notice.posted_at and notice.posted_at[:4] in years)


def _timestamp(value: str) -> str:
    if len(value) == 10:
        return date.fromisoformat(value).isoformat()
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=_KST)
    return moment.astimezone(_KST).isoformat()


def _batches(notices: list[SwimmingNotice]) -> Iterator[list[SwimmingNotice]]:
    # Missing times cannot break ties within a day. Neither board order nor the URL
    # is evidence that one posting superseded another.
    ordered = sorted(notices, key=lambda row: _timestamp(row.posted_at), reverse=True)
    for _, records in groupby(ordered, key=lambda row: _timestamp(row.posted_at)[:10]):
        same_day = list(records)
        if any(len(row.posted_at) == 10 for row in same_day):
            yield same_day
        else:
            for _, group in groupby(same_day, key=lambda row: _timestamp(row.posted_at)):
                yield list(group)


def _resolve(page: OfficialPage, batch: list[SwimmingNotice]) -> tuple[SwimmingNotice | None, str]:
    if len({(item.registration_end, item.deadline) for item in batch}) != 1 or len({
        (item.previous_end, item.previous_deadline) for item in batch if item.previous_end
    }) > 1:
        return None, "동일 시점의 접수 변경 공지에 서로 다른 마감이 있습니다."
    for item in batch:
        if item.reason:
            return None, item.reason
        if _ADDITIONAL.search(item.title):
            return None, "추가 접수 공지는 일반 접수 마감과 구분해야 합니다."
        if item.division or _DIVISION.findall(_identity(item.title)[0]) != _DIVISION.findall(_identity(page.title)[0]):
            return None, "참가 부문별 접수 공지를 대회 전체에 적용할 수 없습니다."
        targets = set(item.target_urls)
        if targets - {page.url, page.registration_url, *page.evidence_urls}:
            return None, "접수 공지가 여러 대회의 안내를 참조합니다."
        if targets and not targets.intersection({page.url, page.registration_url}) and not targets.issuperset(page.evidence_urls):
            return None, "접수 공지가 일부 신청 페이지만 참조합니다."
    chosen = max(batch, key=lambda item: (bool(item.previous_end), item.url))
    end = chosen.registration_end
    if not end or not page.event_date:
        return None, "접수 변경 공지의 마감일과 대회 일자를 확인해 주세요."
    opening = page.registration_start
    if (date.fromisoformat(end) > date.fromisoformat(page.event_date)
            or opening and end < opening
            or end < _timestamp(chosen.posted_at)[:10]
            or chosen.deadline and _timestamp(chosen.deadline)[:10] != end
            or chosen.previous_end and not (opening or "") <= _timestamp(chosen.previous_end) <= page.event_date
            or chosen.previous_deadline and _timestamp(chosen.previous_deadline)[:10] != chosen.previous_end):
        return None, "접수 변경 공지의 마감일이 공식 일정과 맞지 않습니다."
    return chosen, ""


def _history(page: OfficialPage, notices: Iterable[SwimmingNotice]) -> Iterator[tuple[SwimmingNotice | None, str]]:
    related = [item for item in notices if _matches(page, item)]
    if any(not item.posted_at for item in related):
        yield None, "접수 공지의 게시일을 확인할 수 없어 최신 순서를 정할 수 없습니다."
        return
    try:
        for batch in _batches(related):
            yield _resolve(page, batch)
    except ValueError:
        yield None, "접수 변경 공지의 날짜 형식을 확인해 주세요."


def _correction(item: SwimmingNotice) -> bool:
    return bool(re.search(_CORRECTION, re.sub(r"\s+", "", item.title))
                or re.search(r"(?:마감일?|접수기간|신청기간)을?" + _CORRECTION,
                             re.sub(r"\s+", "", item.text)))


def select_notice(page: OfficialPage, notices: Iterable[SwimmingNotice]) -> tuple[SwimmingNotice | None, str]:
    """Return the latest verified change, a review reason, or (None, '') for no applicable notice."""
    if page.discipline != "swimming":
        return None, ""
    history = _history(page, notices)
    latest, reason = next(history, (None, ""))
    if not latest:
        return None, reason
    if page.registration_conflict:
        return None, "참가 부문별 신청 일정이 달라 접수 공지를 일괄 적용할 수 없습니다."
    previous, _ = next(history, (None, ""))
    baseline = latest.previous_end or (previous.registration_end if previous else page.registration_end)
    if baseline and latest.registration_end < baseline and not _correction(latest):
        return None, "접수 연장 공지가 기존 마감보다 이르므로 명시적인 정정 여부를 확인해 주세요."
    return latest, ""


def superseded_ends(page: OfficialPage, notices: Iterable[SwimmingNotice], selected: SwimmingNotice) -> tuple[str, ...]:
    """Previous days explicitly linked by the selected notice, newest first. Stop at the first gap."""
    history = _history(page, notices)
    if next(history, (None, ""))[0] != selected:
        return ()
    replaced = []
    current = selected
    while True:
        prior, _ = next(history, (None, ""))
        previous_end = current.previous_end
        if not previous_end and prior and _correction(current):
            previous_end = prior.registration_end
        if not previous_end or previous_end in replaced:
            break
        if previous_end != selected.registration_end:
            replaced.append(previous_end)
        if not prior or prior.registration_end != previous_end:
            break
        if current.previous_deadline and prior.deadline and current.previous_deadline != prior.deadline:
            break
        current = prior
    return tuple(replaced)
