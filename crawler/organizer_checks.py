"""Collect corroboration for the reviewer without turning a disputed value into a write."""
from datetime import date
import re

from . import identity


def add(race, code, summary, *urls):
    checks = race.setdefault("_checks", [])
    check = {"code": code, "summary": summary[:500], "sources": list(dict.fromkeys(urls))[:4]}
    if code in ("STALE_REGISTRATION", "REFUND_DEADLINE"):
        check.update(start=race.get("registrationStart"), end=race.get("registrationEnd"))
    if check not in checks and len(checks) < 12:
        checks.append(check)


def size_chart(race, text, url):
    if not re.search(r"기념품|지급품|참가자", text) or re.search(r"시상품|별도 구매|경품", text):
        return
    if match := re.search(r"(?:기능성\s*(?:소재\s*)?)?(?:반팔\s*|긴팔\s*)?티\s*셔츠", text):
        add(race, "KIT_SCOPE", f"사이즈표에 {match[0]} 표기. 지급 대상 부문 확인 필요", url)


def refund_deadline(race, text):
    """A refund date, remittance or roster deadline alone cannot establish registration close."""
    if not (end := race.get("registrationEnd")):
        return None
    for m in re.finditer(r"(환불|입금|명단)\s*(?:신청\s*)?(?:마감일?|기한|종료일?)\s*[:：]?\s*", text):
        candidate = identity.DATE.match(text, m.end())
        if candidate and _iso(candidate) == end:
            before = text[max(0, m.start()-16):m.start()]
            if not re.search(r"(?:참가|신청|접수)\s*(?:및|·|/|과|와)\s*$", before):
                return m[1]
    return None


def _iso(match):
    try:
        return date(*map(int, match.groups())).isoformat()
    except ValueError:
        return None


def deadline_evidence(race, payload, text, note, kind, url):
    """A month/day without year needs a dated occurrence in this same verified guide."""
    end = date.fromisoformat(race["registrationEnd"])
    year = rf"(?:(?:{end.year})[./년-]\s*)?"
    day = rf"{year}0?{end.month}[월./-]\s*0?{end.day}(?!\d)일?"
    # Reject notices from another edition, a limited class or a future plan.
    current = (not set(identity.YEAR.findall(note)) - {str(end.year), race["raceDate"][:4]}
               and not re.search(r"예정|임박|부문|추가|연장|잔여|미마감|일부|선착순|변경\s*예정", note))
    closed = re.search(
        rf"(?<![\d/.-]){day}\s*(?:\([월화수목금토일]\))?\s*(?:참가\s*)?(?:접수|신청)"
        r"(?:\s*(?:및|·|/|과|와)\s*환불\s*(?:접수|신청)?)?\s*(?:가|이|는)?\s*마감"
        r"(?:되었|됐|완료|확정|입니다|했습니다|[.!]|$)", note,
    )
    if current and closed:
        payload.update(registrationEnd=end.isoformat(), registrationState="closed",
                       notice=note[:460], noticeUrl=url)
        return
    if re.search(rf"(?:참가\s*)?(?:접수|신청)\s*(?:마감일?|기한)\s*[:：]?\s*{day}", text):
        return
    add(race, "REFUND_DEADLINE", f"저장된 접수 마감일 {end}이 {kind} 기한과 같습니다. 접수 종료 근거 확인 필요", url)


def stale_registration(race, text, url):
    """Check both endpoints against a dated older guide. Never infer staleness by year alone."""
    begin, end = race.get("registrationStart"), race.get("registrationEnd")
    if not begin or not end or not identity.title_matches(text, race):
        return
    label = identity.DATE_LABEL.search(text)
    day = identity.DATE.match(text, label.end()) if label else None
    old = _iso(day) if day else None
    if not old or not (begin <= end <= old < race["raceDate"]):
        return
    section = re.search(r"(?:접수|신청|모집)\s*기간\s*[:：]?\s*", text)
    start = identity.DATE.match(text, section.end()) if section else None
    if not start or _iso(start) != begin:
        return
    span = text[start.end():start.end()+60]
    deadline = re.match(
        r"\s*일?(?:까지)?\s*(?:~|∼|～|-|부터)\s*(?:(20\d\d)\s*[년./-]\s*)?"
        r"(\d{1,2})\s*[월./-]\s*(\d{1,2})(?!\d)", span)
    if not deadline:
        return
    try:
        last = date(int(deadline[1] or start[1]), int(deadline[2]), int(deadline[3]))
    except ValueError:
        return
    if last.isoformat() != end:
        return
    extra = []
    time = (race.get("startTime") or "")[:5]
    if time and time in text[day.end():day.end()+30]:
        extra.append(f"출발 {time}")
    for row in race.get("distances") or []:
        if not isinstance(row, dict) or not isinstance(row.get("fee"), int):
            continue
        price = f"{row['fee']:,}"
        if row.get("name") and re.search(re.escape(row["name"]) + r"\s*" + price + r"\s*원", text, re.I):
            extra.append(f"{row['name']} {price}원")
    summary = f"이전 대회({old}) 요강의 접수 기간 {begin} ~ {end}이 저장된 일정과 동일합니다."
    if extra:
        summary += " 추가 일치 항목 " + ", ".join(extra)
    add(race, "STALE_REGISTRATION", summary, url)


def _simple_prices(text):
    prices = {}
    pairs = re.findall(r"(?<!\w)(하프|Half|Full|풀코스|\d+(?:\.\d+)?km)\s*(?:\(Full\))?\s*"
                       r"(?:[:：]|일반)?\s*([0-9,]{4,})\s*원", text, re.I)
    for label, fee in pairs:
        if fee.replace(",", "").isdigit():
            name = {"half": "하프", "full": "풀코스", "42.195km": "풀코스"}.get(label.lower(), label)
            prices.setdefault(name, set()).add(int(fee.replace(",", "")))
    return {(name, next(iter(values))) for name, values in prices.items() if len(values) == 1}


def date_conflict(race, before, after, summary_url, detail_url, observed):
    summary = f"개최일 {race['raceDate']} / {', '.join(sorted(observed))}"
    registration = re.search(r"접수\s*기간\s*[:：]?\s*", after)
    if registration:
        opening = identity.DATE.match(after, registration.end())
        if opening and (value := _iso(opening)) and value != race.get("registrationStart"):
            summary += f" · 접수 시작 {race.get('registrationStart') or '미상'} / {value}"
    common = _simple_prices(before).intersection(_simple_prices(after))
    if common:
        summary += " · 일치한 금액 후보 " + ", ".join(f"{k} {v:,}원" for k, v in sorted(common))
    add(race, "DATE_CONFLICT", summary, summary_url, detail_url)


def compare_starts(race, landing, guide, root, url, payload):
    # A home page's clock or another race on a shared calendar isn't a starting time.
    if not root or root == url or not re.search("개회식|출발식", guide):
        return
    starts = re.findall(r"(?:출발(?:시각|시간)?)\s*[-:：]\s*((?:[01]\d|2[0-3]):[0-5]\d)", guide)
    if not starts or len(set(starts)) != 1:
        return
    day = next((d for d in identity.DATE.finditer(landing) if _iso(d) == race["raceDate"]), None)
    if not day:
        return
    clock = re.match(r"일?\s*(?:\([월화수목금토일]\)\s*)?(?:Start|출발)\s*[:：]?\s*([0-2]\d:[0-5]\d)",
                     landing[day.end():], re.I)
    if not clock or clock[1] == starts[0]:
        return
    payload.pop("startTime", None)
    add(race, "START_CONFLICT", f"메인 출발 {clock[1]} · 요강 출발 {starts[0]} · 개회식과 구별 필요", root, url)
    match = re.search(r"집(?:결|합)\s*시간\s*[:：]?\s*", guide)
    gathering = identity.DATE.match(guide, match.end()) if match else None
    if gathering and _iso(gathering) == race["raceDate"]:
        time = re.match(r"일?\s*(?:\([월화수목금토일]\)\s*)?(오전|오후)?\s*([0-2]?\d):([0-5]\d)",
                        guide[gathering.end():])
        if time:
            hour = int(time[2])
            if time[1] == "오후" and hour < 12:
                hour += 12
            if time[1] == "오전" and hour == 12:
                hour = 0
            if hour <= 23:
                payload["gatheringTime"] = f"{hour:02}:{time[3]}"
