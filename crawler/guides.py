"""Read a whole organizer table, retaining option and distance associations."""
import hashlib
from datetime import date
import re
from io import BytesIO

from PIL import Image
from pydantic import BaseModel

from . import extraction_api, config


_ENTRY_RULES = (
    'option은 원문에 있는 선택 상품명이나 참가 조건을 그대로 적는다. '
    '옵션명이 없는 단일 일반 요금은 option에 빈 문자열("")을 쓰고 일반·기본 등의 이름을 만들지 않는다. '
    'gifts에는 지급품명과 함께 표기된 브랜드(로고 포함)와 모델명을 빠뜨리지 않는다. '
    '후원사 목록만 보고 브랜드를 추정하지 않는다. '
)


class Entry(BaseModel):
    distance: str
    option: str
    price: int | None
    general: bool
    gifts: list[str]
    cutoff: str | None


class Guide(BaseModel):
    title: str | None
    date: str | None
    venue: str | None
    start: str | None
    gathering: str | None
    entries: list[Entry]
    deadline: str | None = None
    deadline_time: str | None = None


class RaceStart(BaseModel):
    distance: str
    date: str
    time: str


class PosterSet(BaseModel):
    title: str | None
    first_day: str | None
    last_day: str | None
    venue: str | None
    starts: list[RaceStart]


def timetable(images, cache):
    """Read the cover and timetable together, without suggesting an expected date."""
    key = ("poster-set", config.EXTRACTION_MODEL, tuple(hashlib.sha256(b).digest() for b in images))
    if key not in cache:
        cache[key] = extraction_api._extract(
            "같은 페이지의 연속된 대회 포스터다. 동일한 대회의 표지와 일정표인 경우만 결합한다. "
            "title은 본문에 적힌 한글 대회명(지역명 포함), first_day와 last_day는 표지에 명시된 "
            "행사 기간 양끝 날짜 YYYY-MM-DD, venue는 행사장. starts에는 일정표에서 실제 경기 "
            "출발이라고 적힌 각 종목(예: 10km)의 출발일 YYYY-MM-DD, 출발 시각 HH:MM만 담는다. "
            "기간 안에서 일자가 유일하게 확인될 때만 표지의 연월을 적용한다. 이동, 셔틀, 등록, "
            "브리핑, 집결, 시상은 출발이 아니다. 근거가 부족하거나 서로 다른 대회는 null 또는 빈 배열.",
            PosterSet, tuple(extraction_api._review_preview(b) for b in images))
    return cache[key]


def read(image, cache):
    key = ("guide-v3", config.EXTRACTION_MODEL, hashlib.sha256(image).digest())
    if key not in cache:
        panels = []
        with Image.open(BytesIO(image), formats=("PNG", "JPEG", "WEBP", "GIF")) as im:
            if im.width * im.height > 64_000_000:
                raise ValueError("guide size")
            height = max(1600, int(im.width * 1.5), im.height // 5)
            for y in range(0, im.height, height):
                part = im.crop((0, max(0, y - 135), im.width, min(im.height, y + height + 135)))
                part.thumbnail((1800, 2000))
                buf = BytesIO()
                part.convert("RGB").save(buf, format="JPEG", quality=94)
                panels.append(buf.getvalue())
        cache[key] = extraction_api._extract(
            "같은 대회 요강 이미지의 연속 구간이다. 표에서 병합된 셀을 각 행에 적용해 종목별·옵션별로 "
            "참가비(원), 지급품, 제한시간을 추출한다. distance는 5km, 10km, Half, Full 형식. "
            f"{_ENTRY_RULES}general은 일반인이 별도 자격 없이 선택 가능할 때만 true. 주민·마니아·특별할인·단체는 false. "
            "티셔츠와 마라톤화 선택 가능하면 별도 행으로. 참가자·완주자 기념품만, 배번호·기록칩·보급품·추첨·시상은 제외. "
            "개최일은 YYYY-MM-DD, 출발과 집결은 각각 HH:MM. 집결 장소와 대회명을 그대로 읽는다. "
            "deadline은 명시된 전체 참가 접수 마감일 YYYY-MM-DD, deadline_time은 해당 시각 HH:MM. "
            "환불·입금·명단 마감은 제외. 경품·반복 구간·배송·환불비·추가금 제외. 미상은 null 또는 빈 배열.",
            Guide, tuple(panels))
    return cache[key]


def distance(name):
    key = re.sub(r"\s", "", name.lower())
    key = re.sub(r"(?<=km)(?:코스|개인)$", "", key)
    if re.fullmatch(r"(?:하프|half)(?:코스)?(?:\(21\.0975km\)|21\.0975km)", key):
        return "21.0975km"
    if re.fullmatch(r"(?:풀|full)(?:코스)?(?:\(42\.195km\)|42\.195km)", key):
        return "42.195km"
    if key in {"half", "하프", "하프코스", "하프마라톤"}:
        return "21.0975km"
    if key in {"풀", "풀코스", "full", "풀마라톤"}:
        return "42.195km"
    return re.sub(r"^(\d+(?:\.\d+)?)km?$", r"\1km", key)


_RESTRICTED = re.compile(r"관내|도민|군민|시민|주민|거주|마니아|매니아|할인|단체|초청|학생|회원|청소년|장애|유공자|소속")


def participant_gift(value: str) -> bool:
    """Filter generic labels, operational supplies and prizes across OCR and HTML."""
    key = re.sub(r"\s+", "", value)
    return (2 <= len(value.strip()) <= 30
            and key not in {"기념품", "완주기념품", "사은품", "참가기념품", "완주품", "참가품", "대회기념품", "미정", "준비중", "없음"}
            and not re.search(r"추첨|경품|시상|순위|상금|입상자|배번호?|(?:참가)?번호표|기록(?:측정)?칩|"
                              r"타이밍칩|기록증|안내(?:책자|서|문)|생수|간식|보급품|셔틀", key))


def team_prices(text):
    """Keep per-person fees separate from a price for the whole team."""
    team = r"단체전\s*\(\s*1팀\s*[-:]\s*\d{1,3}\s*[인명]\s*\)"
    heading = re.search(rf"종목\s*[:：]?\s*(?:({team})\s*[,·/]\s*개인전|개인전\s*[,·/]\s*({team}))", text)
    if not heading:
        return []
    section = text[heading.end():heading.end()+500]
    fees = re.findall(r"참\s*가\s*비\s*[:：]?\s*1인(?:당)?\s*(\d{1,3}(?:,?\d{3})+)\s*원", section)
    if len(set(fees)) != 1 or re.search(r"팀당|할인|별도\s*(?:비용|금액)|단체\s*(?:금액|참가비)", section):
        return []
    price = int(fees[0].replace(",", ""))
    if not 1000 <= price <= 2_000_000:
        return []
    return [
        {"name": heading[1] or heading[2],
         "feeOptions": [{"name": "단체전 1인당", "price": price, "general": False}]},
        {"name": "개인전", "fee": price},
    ]


def participant_prices(text):
    """Group explicit participant categories without using a student discount as a public fee."""
    if not (label := re.search(r"참\s*가\s*비", text)):
        return []
    section = re.split(r"환불|시상|추첨|입금\s*계좌|유의사항", text[label.end():][:600])[0]
    entries = [
        Entry(distance=course, option=option, price=int(amount.replace(",", "")),
              general=option in ("일반", "일반인"), gifts=[], cutoff=None)
        for course, option, amount in re.findall(
            r"(?<![\d.])(\d+(?:\.\d+)?\s*km?)\s*\(\s*(학생부?|일반인?|청소년)\s*\)"
            r"\s*[:：]?\s*(\d{1,3}(?:,?\d{3})+)\s*원", section, re.I,
        )
    ]
    if not any(not item.general for item in entries):
        return []
    return prices(Guide(title=None, venue=None, date=None, start=None, gathering=None, entries=entries))


def regional_prices(text):
    """Read a labelled price list, never infer columns from flattened table order."""
    if not re.search(r"관내|군민|지역주민|시민할인", text):
        return []
    entry = re.compile(
        r"\s*[,/·|]?\s*(\d+(?:\.\d+)?\s*km?|하프(?:코스)?|풀(?:코스)?)"
        r"\s*(?:\(([^()]{1,28})\))?\s*[:：]\s*(\d{1,3}(?:,?\d{3})+)\s*원", re.I,
    )
    for label in re.finditer(r"참\s*가\s*비\s*[:：]?", text):
        rows, prices_seen, start = [], {}, label.end()
        while (item := entry.match(text, start)) and len(rows) < 40:
            course, option, amount = item.groups()
            name = (option or "일반").strip()
            general = name in {"관외", "일반", "일반인"}
            if not general and not re.search(r"관내|군민|거주|주민|시민|도민", name):
                break
            price = int(amount.replace(",", ""))
            key = (distance(course), general)
            if not 1000 <= price <= 2_000_000 or prices_seen.setdefault(key, price) != price:
                return []
            rows.append(Entry(distance=course, option=name, price=price, general=general, gifts=[], cutoff=None))
            start = item.end()
        if (any(not r.general for r in rows)
                and all((distance(r.distance), True) in prices_seen for r in rows)):
            return prices(Guide(title=None, venue=None, date=None, start=None, gathering=None, entries=rows))
    return []


def prices(guide, categories=None):
    grouped = {}
    for e in guide.entries:
        label = e.distance.strip()
        couple = label.endswith("커플")
        name = distance(label.removesuffix("커플"))
        if not e.price or not 1000 <= e.price <= 2000000 or not re.fullmatch(r"\d+(?:\.\d+)?km", name):
            continue
        if categories is not None and not any(
            distance(item["distance"]) == name and item["amount"] == e.price
            and not re.search("단체|개인신청불가", item["name"]) for item in categories
        ):
            continue
        row = grouped.setdefault(name, {"name": name, "feeOptions": []})
        option = e.option.strip() or "일반"
        if couple and "커플" not in option:
            option = "커플 " + option
        opt = {"name": option, "price": e.price,
               "general": e.general and not couple and not _RESTRICTED.search(option)}
        gifts = [g.strip() for g in e.gifts if participant_gift(g)]
        if gifts:
            opt["giveaways"] = list(dict.fromkeys(gifts))
        if opt not in row["feeOptions"]:
            row["feeOptions"].append(opt)
        if e.cutoff:
            row["cutoff"] = e.cutoff
        if opt["general"]:
            row["fee"] = min(e.price, row.get("fee", e.price))
    # A second public item (e.g. selectable shoe package) can be missing
    # from a model reading of a merged cell. Keep its published price separate.
    for category in categories or ():
        name, label = distance(category["distance"]), category["name"]
        price = category.get("amount")
        if (name not in grouped or not isinstance(price, (int, float)) or not 1000 <= price <= 2000000
                or int(price) != price or re.search("단체|취소|마감|개인신청불가", label)):
            continue
        row = grouped[name]
        if any(o["price"] == price for o in row["feeOptions"]):
            continue
        gifts = [
            re.split(r"\s*-\s*품절\s*[:：]", s["name"], maxsplit=1)[0].strip()
            for s in category.get("souvenirs", []) if s.get("name")
        ]
        gifts = [g for g in gifts if participant_gift(g)]
        # Cross-check a selectable product against its published giveaway.
        # Unrecognized categories remain visible without setting the public price.
        general = (label == "일반" or label in gifts) and not _RESTRICTED.search(label)
        row["feeOptions"].append({
            "name": label, "price": int(price), "general": general, "giveaways": gifts,
        })
        if general:
            row["fee"] = min(int(price), row.get("fee", int(price)))
    return list(grouped.values())


def add_details(payload, guide, rows, missing):
    for field, t in [("gatheringTime", guide.gathering), ("startTime", guide.start)]:
        if t and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", t):
            payload[field] = t
    if (deadline := getattr(guide, "deadline", None)) and getattr(guide, "date", None):
        try:
            days = (date.fromisoformat(guide.date) - date.fromisoformat(deadline)).days
        except ValueError:
            days = -1
        if 0 <= days <= 365:
            payload["registrationEnd"] = deadline
            if (cutoff := getattr(guide, "deadline_time", None)) and re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", cutoff):
                payload["registrationEndTime"] = cutoff
    if "distances" in missing and rows:
        payload["distances"] = rows
    if "giveaways" in missing:
        sets = [option.get("giveaways", []) for r in rows for option in r.get("feeOptions", [])]
        common = [item for item in sets[0] if all(item in s for s in sets) and len(item) <= 30] if sets else []
        if common:
            payload["giveaways"] = common[:10]



def read_text(text, cache):
    key = ("text-guide-v2", config.EXTRACTION_MODEL, hashlib.sha256(text.encode()).digest())
    if key not in cache:
        cache[key] = extraction_api._extract(
            "공식 대회 안내에서 대회명, 개최일 YYYY-MM-DD, 개최 장소, 집결 및 출발 HH:MM, "
            "각 종목별 참가비와 선택 조건, 제한시간, 지급품을 추출한다. "
            f"{_ENTRY_RULES}general은 일반 참가자가 별도 자격 없이 신청할 수 있는 경우만 true. "
            "주민 할인, 특별 참가비, 단체는 false. 추첨과 순위 시상 제외. 없는 정보는 null 또는 빈 목록.\n"
            + text[:18000], Guide)
    return cache[key]


class NoticeText(BaseModel):
    text: str | None


def notice_text(image, cache):
    key = ("notice-text-v1", config.EXTRACTION_MODEL, hashlib.sha256(image).digest())
    if key not in cache:
        cache[key] = extraction_api._extract(
            "이미지에 실제 인쇄된 제목과 본문 중 기념품 종류·지급 대상·접수 마감·환불 기한을 "
            "날짜와 함께 원문 순서대로 옮긴다. 표의 치수, 연락처, 계좌, 배송일은 제외한다. "
            "보이지 않는 연도나 문구를 보충하지 않는다. 읽을 수 없으면 null.",
            NoticeText, extraction_api._review_preview(image),
        ).text or ""
    return cache[key][:700]
