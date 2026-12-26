"""Produce a single review of a multi-week event. Nothing here is an instruction to open registration."""
import re
from datetime import date

from . import identity


WINDOW = r"(\d{1,2})월\s*(\d{1,2})일\s*[~∼–-]\s*(?:(\d{1,2})월\s*)?(\d{1,2})일"
NAME = r"((?:슈퍼\s*)?얼리버드|본모집|일반모집|추가모집)"
FEE = r"1인\s*([\d,]+)(만?)원"
PHASE = re.compile(WINDOW + rf"\s*{NAME}\s*·\s*{FEE}")
FAQ_PHASE = re.compile(NAME + rf"\s*{WINDOW}\s*\(\s*{FEE}")


def _window(values, day):
    month, first, other, last = values
    start = date(day.year - int(int(month) > day.month), int(month), int(first))
    end_month = int(other or month)
    end = date(start.year + int(end_month < start.month), end_month, int(last))
    return start, end


def _phases(root, faq, day):
    rows = PHASE.findall(root)
    other = [(*p[1:5], p[0], *p[5:]) for p in FAQ_PHASE.findall(faq)]
    if not rows or rows != other:
        return []
    phases = []
    previous = None
    for *window, name, amount, unit in rows:
        start, end = _window(window, day)
        if (previous and start <= previous) or not start <= end <= day:
            return []
        price = int(amount.replace(",", "")) * (10_000 if unit == "만" else 1)
        if not 1000 <= price <= 2_000_000:
            return []
        phases.append({"name": name, "start": str(start), "end": str(end), "perPerson": price})
        previous = end
    return phases


def candidate(race, root, faq, sources):
    if not identity.linked_virtual_period(root, faq, race):
        return {}
    day = date.fromisoformat(race["raceDate"])
    period = re.search(r"(\d{4})년\s*(\d+)월\s*(\d+)일\s*(?:[월화수목금토일]요일)?부터\s*"
                       r"(\d+)월\s*(\d+)일\s*(?:[월화수목금토일]요일)?까지", faq)
    calendar = re.search(WINDOW + r"\s*대회\s*\d+주", root)
    finale = re.search(r"(\d+)월\s*(\d+)일\s*(\d{1,2})시(?:\s*(\d+)분)?\s*피날레", root)
    team = re.search(r"팀\s*인원은\s*(\d+)명으로\s*고정", faq)
    roster = re.search(r"(\d+)월\s*(\d+)일\s*명단\s*마감", root)
    if not (period and calendar and finale and team and roster):
        return {}
    try:
        start = date(*map(int, period.groups()[:3]))
        end = date(day.year + int(int(period[4]) < day.month), int(period[4]), int(period[5]))
        if start != day or _window(calendar.groups(), end) != (start, end) or start >= end:
            return {}
        phases = _phases(root, faq, day)
        roster_day = date(day.year - int(int(roster[1]) > day.month), int(roster[1]), int(roster[2]))
    except ValueError:
        return {}
    upload = re.search(r"자동 연동된 기록에 지도가 보이는 러닝 앱 캡처를 러닝일\s*\+(\d{1,2})일까지 첨부", faq)
    exception = re.search(
        rf"{end.month}월\s*{end.day}일\s*피날레 점수에서는 트레드밀을 제외합니다\.\s*"
        r"([가-힣]{2,8}(?:[·,]\s*[가-힣]{2,8})*)\s*특보 지역만 예외", faq)
    confirmed = re.search(
        rf"마지막 날\s*{end.month}월\s*{end.day}일\s*(\d{{1,2}})시(?:\s*(\d+)분)?.{{0,40}}피날레", faq)
    hour, minute = int(finale[3]), int(finale[4] or 0)
    if (not phases or (int(finale[1]), int(finale[2])) != (end.month, end.day)
            or not confirmed or (hour, minute) != (int(confirmed[1]), int(confirmed[2] or 0))
            or hour >= 24 or minute >= 60
            or not re.search(rf"{roster_day.month}월\s*{roster_day.day}일에\s*명단이\s*마감", faq)
            or not upload or not exception or "횟수 제한 없이 항상 인정됩니다" not in faq):
        return {}
    return {
        "startDate": str(day), "endDate": str(end), "teamSize": int(team[1]),
        "finale": {"day": str(end), "time": f"{hour:02}:{minute:02}"},
        "verification": f"자동 연동된 러닝 앱 기록에서 지도가 보이는 화면을 캡처해 러닝일로부터 {upload[1]}일 이내에 "
                        f"첨부합니다. 트레드밀 기록은 인정되지만 피날레 점수에는 {exception[1]} 특보 지역에서만 반영됩니다.",
        "rosterDeadline": str(roster_day), "phases": phases, "sources": sources,
    }
