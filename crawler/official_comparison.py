"""Compare verified organizer events with one immutable snapshot of the public race list."""

from collections import Counter
from datetime import date
from hashlib import sha256
import json
import re
from unicodedata import normalize
from urllib.parse import parse_qsl, urlencode, urlsplit

from .instagram_extract import RaceAnnouncement
from .instagram_preview import Candidate, _compatible_sport, _DB_SPORT, _proposed_changes, _title_matches
from .official_extract import OfficialRace
from .instagram_match import review_unmatched


def _url_key(url: str | None) -> tuple | None:
    try:
        parts = urlsplit(url or "")
        if not parts.hostname or parts.scheme not in {"http", "https"}:
            return None
        query = sorted((k, v) for k, v in parse_qsl(parts.query) if not k.startswith("utm_"))
        return parts.hostname.removeprefix("www."), parts.path.rstrip("/"), urlencode(query)
    except ValueError:
        return None


def _overlaps(event: RaceAnnouncement, start: str, end: str | None) -> bool:
    return event.event_date <= (end or start) and start <= (event.event_end_date or event.event_date)


def _race_title(title: str, year: str) -> str:
    title = normalize("NFKC", title).casefold()
    title = re.sub(rf"(?<!\d){year}년?(?!\d)", "", title)
    title = re.sub(r"[\s()\[\]·_-]+", "", title)
    title = re.sub(r"(?:취소분)?(?:추가접수|추가모집|재접수|취소분접수)(?:안내|공지)?$", "", title)
    return title.replace("카카오페이longrun", "카카오페이롱런")


def _same_title(event: RaceAnnouncement, title: str) -> bool:
    year = event.event_date[:4]
    return _title_matches(_race_title(event.title, year), _race_title(title, year), year)


def same_event(event: RaceAnnouncement, other: RaceAnnouncement) -> bool:
    if event.discipline != other.discipline or not _overlaps(event, other.event_date, other.event_end_date):
        return False
    if _same_title(event, other.title):
        return True
    if event.discipline != "trail_running":
        return False
    a, b = (_race_title(e.title, e.event_date[:4]) for e in (event, other))
    if {a, b} == {"울릉도국제트레일러닝대회", "uiit울릉도국제트레일러닝대회"}:
        return event.event_date == other.event_date
    # The 100K starts the morning after check-in. Do not collapse separate course posts.
    base = "파타고니아제주국제트레일러닝"
    if {a, b} != {base, base + "100k"}:
        return False
    festival, course = (event, other) if a == base else (other, event)
    return (festival.event_date, festival.event_end_date, course.event_date) == (
        "2027-04-08", "2027-04-11", "2027-04-09") and course.event_end_date in (None, "2027-04-11")


def _same_place(first: str | None, second: str | None) -> bool:
    left, right = ("".join((value or "").split()) for value in (first, second))
    return left in right or right in left


def group_leads(leads: list[Candidate]) -> list[list[Candidate]]:
    groups: list[list[Candidate]] = []
    for lead in leads:
        # A third post with no venue should not join two unrelated local editions.
        matches = [group for group in groups if all(
            same_event(lead.event, other.event) and _same_place(lead.event.location, other.event.location)
            for other in group
        )]
        if len(matches) == 1:
            matches[0].append(lead)
        else:
            groups.append([lead])
    return groups


def attach_leads(entry: dict, group: list[Candidate]) -> None:
    links = entry.setdefault("sources", [entry["source_url"]])
    reporters = entry.setdefault("reporters", [])
    updates = entry.setdefault("registration_updates", [])
    for lead in group:
        if lead.source_url not in links:
            links.append(lead.source_url)
        if lead.username and lead.username not in reporters:
            reporters.append(lead.username)
        race = lead.event
        if (race.registration_phase == "additional" or race.registration_start or race.registration_end
                or race.registration_status != "unknown"):
            update = {"phase": race.registration_phase, "start": race.registration_start,
                      "end": race.registration_end, "status": race.registration_status}
            if not any(update.items() <= prior.items() for prior in updates):
                updates.append({**update, "source_url": lead.source_url})


def _match(row: dict) -> dict:
    return {key: row.get(key) for key in ("id", "title", "slug", "raceDate", "sport")}


def unverified_entry(group: list[Candidate], rows: list[dict]) -> dict:
    lead = next((item for item in group if item.organizer), group[0])
    race = lead.event
    # All social registration dates stay in registration_updates, even for an organizer.
    entry = {
        "source_url": lead.source_url, "title": race.title, "discipline": race.discipline,
        "event_date": race.event_date, "event_end_date": race.event_end_date,
        "location": race.location, "amateur_evidence": race.amateur_evidence,
        "event_evidence": race.event_evidence,
        "organizer": lead.organizer, "verification_url": lead.verification_url,
        "matches": [_match(row) for row in rows
                    if _compatible_sport(race.discipline, row, race.event_date[:4])
                    and _overlaps(race, row["raceDate"], row.get("raceEndDate"))
                    and _same_title(race, row["title"])],
        "reason": "인스타그램 공지와 일치하는 주최사 공식 대회 페이지 확인 필요",
    }
    attach_leads(entry, group)
    return entry


def _social_conflict(race: OfficialRace, entry: dict) -> str | None:
    for update in entry.get("registration_updates", []):
        if update["phase"] == "additional":
            return "추가 접수 공지 확인 필요. 기존 일반 접수 기간은 유지됩니다."
        if any(new and old and new != old for new, old in (
                (update["start"], race.registration_start), (update["end"], race.registration_end))):
            return "공식 안내와 게시물의 접수 기간이 달라 확인 필요"
        closed = {"closed", "sold_out"}
        if (race.registration_status != "unknown" and update["status"] != "unknown"
                and (race.registration_status in closed) != (update["status"] in closed)):
            return "공식 안내와 게시물의 접수 상태가 달라 확인 필요"
    return None


def _new_entry(candidate: Candidate, links: list[str]) -> dict:
    return {
        "event": candidate.event.model_dump(mode="json", exclude={"host_organizer"}),
        "organizer": candidate.organizer,
        "source_url": candidate.source_url,
        "sources": list(dict.fromkeys([candidate.source_url, *links])),
        **({"reporters": list(candidate.reporters)} if candidate.reporters else {}),
        **({"reason": candidate.review_reason} if candidate.review_reason else {}),
        "matches": [],
        "changes": {},
    }


def _unresolved_post(report: dict, event: OfficialRace) -> bool:
    for row in report.get("review", []):
        other = row.get("event") or row
        if (row.get("reporters") and other.get("discipline") == event.discipline
                and other.get("title") and _same_title(event, other["title"])):
            return True
    return False


def scheduled_proposals(report: dict) -> list[dict]:
    """Use a separate checksummed calendar proposal only after social comparison."""
    proposals = []
    for item in report["new"]:
        matches = [row for row in report["calendar_new"]
                   if all(row.get(k) == item.get(k) for k in ("event", "organizer", "source_url"))]
        if (len(matches) == 1 and item.get("reporters") and not item.get("matches")
                and not item.get("reason") and not item.get("changes")
                and not _unresolved_post(report, OfficialRace.model_validate(item["event"]))
                and not _social_conflict(OfficialRace.model_validate(item["event"]), item)):
            proposals.append(matches[0])
        else:
            proposals.append(item)
    return proposals


def _course_key(name: str) -> str:
    compact = "".join(normalize("NFKC", name).casefold().split())
    return re.sub(r"(?<=\d)km$", "k", compact)


def _status_and_fees(event: OfficialRace, row: dict, changes: dict, today: date) -> None:
    if event.distances and not row.get("distances"):
        changes["distances"] = {
            "old": row.get("distances"), "new": [course.model_dump() for course in event.distances],
        }
    elif event.distances:
        # Do not replace a full course list from a partial source. An explicit
        # fee mismatch on a known course needs review, including separate waves.
        old = [item for item in row["distances"] if isinstance(item, dict) and item.get("name")]
        new = [course.model_dump() for course in event.distances if course.fee is not None]
        changed = {
            _course_key(course["name"]) for course in new for prior in old
            if _course_key(course["name"]) == _course_key(prior["name"]) and course["fee"] != prior.get("fee")
        }
        if changed:
            changes["distances"] = {
                "old": [course for course in old if _course_key(course["name"]) in changed],
                "new": [course for course in new if _course_key(course["name"]) in changed],
            }
    # Opening a race is date-dependent. Only explicit closing notices can override an open window.
    if (event.registration_status in {"closed", "sold_out"} and event.registration_status_evidence
            and row.get("status") in {"registration_open", "upcoming"}
            and (event.event_end_date or event.event_date) >= today.isoformat()):
        changes["status"] = {"old": row["status"], "new": "registration_closed"}


def _review_reason(row: dict, changes: dict) -> str | None:
    if row.get("distances") and "distances" in changes:
        return "기존 코스의 참가비와 공식 안내가 다릅니다. 출발 조와 금액을 확인해 주세요."
    if row.get("source") == "manual" or row.get("isVerified") or row.get("status") == "cancelled":
        return "운영자가 관리하거나 취소된 대회"
    if row.get("registrationPhases") and {"registrationStart", "registrationEnd"}.intersection(changes):
        return "단계별 접수 기간 확인 필요"
    updated = {**row, **{field: diff["new"] for field, diff in changes.items()}}
    end = updated.get("raceEndDate") or updated["raceDate"]
    if (end < updated["raceDate"] or (updated.get("registrationEnd") or end) > end
            or (updated.get("registrationStart") or "") > (updated.get("registrationEnd") or end)):
        return "기존 날짜와 변경 후 일정이 충돌함"
    return None


def _classify(entry: dict, candidate: Candidate, rows: list[dict], today: date) -> str:
    event = candidate.event
    year = event.event_date[:4]
    canonical = _url_key(candidate.source_url)
    direct = []
    for row in rows:
        if not _compatible_sport(event.discipline, row, year) and not (row["sport"] == "running" and event.discipline == "trail_running"):
            continue
        same_url = canonical and canonical in (_url_key(row.get("sourceUrl")), _url_key(row.get("officialUrl")))
        same_year = row["raceDate"][:4] == year
        in_period = _overlaps(event, row["raceDate"], row.get("raceEndDate"))
        same_title = _same_title(event, row["title"])
        if not ((same_url and (same_year or in_period)) or (same_title and in_period)):
            continue
        entry["matches"].append(_match(row))
        if same_url and same_title and row["sport"] == _DB_SPORT[event.discipline]:
            direct.append(row)
    if not entry["matches"]:
        return "new"
    if len(entry["matches"]) != 1 or not direct:
        return "duplicates"
    row = direct[0]
    entry["changes"] = _proposed_changes(candidate, row, True, today)
    _status_and_fees(event, row, entry["changes"], today)
    if not entry["changes"]:
        return "unchanged"
    if reason := _review_reason(row, entry["changes"]):
        entry["reason"] = reason
        return "review"
    return "changes"


def compare(verified: list[tuple[Candidate, tuple[str, ...]]], leads: list[Candidate],
            rows: list[dict], today: date, review: list[dict]) -> dict:
    """An Instagram post may corroborate an official event, never create one by itself."""
    grouped: list[tuple[Candidate, dict, list[RaceAnnouncement]]] = []
    conflicts: set[int] = set()
    for candidate, links in verified:
        race = candidate.event
        existing = next((group for group in grouped if same_event(race, group[0].event)), None)
        if existing is None:
            grouped.append((candidate, _new_entry(candidate, list(links)), [race]))
            continue
        _, entry, observations = existing
        entry["sources"] = list(dict.fromkeys([*entry["sources"], candidate.source_url, *links]))
        if candidate.reporters:
            entry["reporters"] = sorted(set(entry.get("reporters", [])) | set(candidate.reporters))
        if candidate.review_reason:
            entry["reason"] = candidate.review_reason
        for previous in observations:
            statuses = {previous.registration_status, race.registration_status}
            if len(statuses) > 1 and "unknown" not in statuses and statuses != {"closed", "sold_out"}:
                conflicts.add(id(entry))
                break
            for field in ("registration_start", "registration_end", "event_date", "event_end_date", "location"):
                old, new = getattr(previous, field), getattr(race, field)
                if old and new and old != new:
                    conflicts.add(id(entry))
                    break
        observations.append(race)

    for group in group_leads(leads):
        linked = [entry for known, entry, _ in grouped if all(
            same_event(lead.event, known.event) and _same_place(lead.event.location, known.event.location)
            for lead in group
        )]
        if len(linked) == 1:
            attach_leads(linked[0], group)
        else:
            review.append(unverified_entry(group, rows))

    buckets = {name: [] for name in ("new", "changes", "duplicates", "unchanged")}
    for candidate, entry, _ in grouped:
        if id(entry) in conflicts:
            review.append({**entry, "reason": "공식 페이지 사이에 행사 일정·장소 또는 접수 정보 충돌"})
            continue
        reason_before = entry.get("reason")
        bucket = _classify(entry, candidate, rows, today)
        if reason_before:
            entry["reason"] = " · ".join(dict.fromkeys([reason_before, entry["reason"]]))
            bucket = "review"
        if reason := _social_conflict(candidate.event, entry):
            entry["reason"] = " · ".join(filter(None, [entry.get("reason"), reason]))
            bucket = "review"
        if bucket == "review":
            review.append(entry)
        else:
            buckets[bucket].append(entry)
    review_unmatched(buckets["new"], review, rows)
    matched_ids = Counter(match["id"] for group in buckets.values() for item in group for match in item["matches"])
    for bucket in ("changes", "unchanged"):
        for entry in list(buckets[bucket]):
            if matched_ids[entry["matches"][0]["id"]] > 1:
                entry["changes"] = {}
                buckets["duplicates"].append(entry)
                buckets[bucket].remove(entry)
    for bucket, entries in buckets.items():
        entries.sort(key=lambda item: (item["event"]["event_date"], item["event"]["title"]))
        if bucket in ("new", "changes"):
            for item in entries:
                # The review ID binds the decision to the exact proposal, including its old values.
                data = json.dumps([bucket, item], sort_keys=True, ensure_ascii=False).encode()
                item["approval_id"] = sha256(data).hexdigest()[:20]
    return {"db_rows_compared": len(rows), "counts": {key: len(items) for key, items in buckets.items()},
            **buckets}
