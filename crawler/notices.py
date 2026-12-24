"""Interpret final notices independently from shipping, team and refund dates."""
from datetime import date
import re

DATE = re.compile(
    r"(?:(20\d\d)\s*[년./-]\s*)?(\d{1,2})\s*[월./-]\s*(\d{1,2})일?"
    r"(?:\s*\([월화수목금토일]\))?(?:\s*(오전|오후)?\s*(\d{1,2})(?::(\d\d)|시))?"
)
CHANGE = re.compile(
    r"마감|접수\s*(?:기간|연장|재개)|(?:추가|재)\s*접수|출발\s*시|(?:시행|부문|종목)\s*취소|대회\s*변경"
)


def observe(payload, title, text, url, published):
    if not CHANGE.search(title) or re.search(r"임박|배번호|배송|택배|발송", title):
        return
    if re.search(r"단체|부문|종목|시행\s*취소|추가\s*접수|출발\s*시|대회\s*변경", title):
        notices = payload.setdefault("reviewNotices", [])
        if len(notices) < 10 and title[:300] not in notices:
            notices.append(title[:300])
        return
    if "noticeUrl" in payload or not re.search("신청|접수|최종마감", title):
        return
    if (re.search(r"재\s*접수|접수\s*재개", title) and not re.search("마감|취소|종료|예정", title)):
        payload.update(registrationState="open", notice=title[:500], noticeUrl=url)
        return
    if (re.search(r"(?:신청|접수)\s*(?:조기\s*)?마감\s*(?:되었습니다|됐습니다|완료|확정)|조기\s*마감$", title)
            and not re.search("예정|임박|환불|일부|변경", title)):
        payload.update(registrationState="closed", notice=title[:500], noticeUrl=url)
    if not re.search(r"최종\s*마감|접수\s*(?:기간|연장|마감)", title):
        return
    for line in [title, *text.splitlines()]:
        if not re.search("최종\\s*마감|접수|신청", line) or re.search("배송|택배|발송|작성일", line):
            continue
        dates = list(DATE.finditer(line))
        if not dates:
            continue
        year, month, day, ampm, hour, minute = dates[-1].groups()
        if not year and not published:
            continue
        try:
            end = date(int(year or published[:4]), int(month), int(day))
        except ValueError:
            continue
        if not year and end.isoformat() < published[:10]:
            continue
        payload.update(registrationEnd=end.isoformat(), notice=title[:500], noticeUrl=url)
        if hour and int(hour) < 24 and int(minute or 0) < 60:
            h = int(hour)
            if ampm:
                h = h % 12 + (12 if ampm == "오후" else 0)
            payload["registrationEndTime"] = f"{h:02}:{minute or '00'}"
        return
