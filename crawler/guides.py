"""Read a whole organizer table, retaining option and distance associations."""
import hashlib
import re
from io import BytesIO

from PIL import Image
from pydantic import BaseModel

from . import extraction_api, config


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


def read(image, cache):
    key = ("guide-v1", config.EXTRACTION_MODEL, hashlib.sha256(image).digest())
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
            "general은 일반인이 별도 자격 없이 선택 가능할 때만 true. 주민·마니아·특별할인·단체는 false. "
            "티셔츠와 마라톤화 선택 가능하면 별도 행으로. 참가자·완주자 지급품만, 추첨과 시상은 제외. "
            "개최일은 YYYY-MM-DD, 출발과 집결은 각각 HH:MM. 집결 장소와 대회명을 그대로 읽는다. "
            "경품·반복 구간·접수 날짜·배송·환불비·추가금 제외. 미상은 null 또는 빈 배열.",
            Guide, tuple(panels))
    return cache[key]


def distance(name):
    key = re.sub(r"\s", "", name.lower())
    if key in {"half", "하프", "하프코스", "하프마라톤"}:
        return "21.0975km"
    if key in {"풀", "풀코스", "full", "풀마라톤"}:
        return "42.195km"
    return re.sub(r"^(\d+(?:\.\d+)?)km?$", r"\1km", key)


_RESTRICTED = re.compile(r"군민|시민|주민|거주|마니아|매니아|할인|단체|초청|학생|회원|청소년|장애|유공자|소속")


def prices(guide, categories=None):
    grouped = {}
    for e in guide.entries:
        name = distance(e.distance)
        if not e.price or not 1000 <= e.price <= 2000000 or not re.fullmatch(r"\d+(?:\.\d+)?km", name):
            continue
        if categories is not None and not any(
            distance(item["distance"]) == name and item["amount"] == e.price
            and not re.search("단체|개인신청불가", item["name"]) for item in categories
        ):
            continue
        row = grouped.setdefault(name, {"name": name, "feeOptions": []})
        opt = {"name": e.option or "일반", "price": e.price, "general": e.general and not _RESTRICTED.search(e.option)}
        gifts = [g.strip() for g in e.gifts if g.strip() and not re.search("추첨|경품|시상|순위|상금", g)]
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
    if "distances" in missing and rows:
        payload["distances"] = rows
    if "giveaways" in missing:
        sets = [option.get("giveaways", []) for r in rows for option in r.get("feeOptions", [])]
        common = [item for item in sets[0] if all(item in s for s in sets) and len(item) <= 30] if sets else []
        if common:
            payload["giveaways"] = common[:10]



def read_text(text, cache):
    key = ("text-guide-v1", config.EXTRACTION_MODEL, hashlib.sha256(text.encode()).digest())
    if key not in cache:
        cache[key] = extraction_api._extract(
            "공식 대회 안내에서 대회명, 개최일 YYYY-MM-DD, 개최 장소, 집결 및 출발 HH:MM, "
            "각 종목별 참가비와 선택 조건, 제한시간, 지급품을 추출한다. "
            "general은 일반 참가자가 별도 자격 없이 신청할 수 있는 경우만 true. "
            "주민 할인, 특별 참가비, 단체는 false. 추첨과 순위 시상 제외. 없는 정보는 null 또는 빈 목록.\n"
            + text[:18000], Guide)
    return cache[key]
