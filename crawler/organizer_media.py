"""Evidence local to a linked organizer section, never a menu elsewhere on the site."""
import hashlib
import re
from urllib.parse import urlsplit

from . import config

VERSION = f"organizer-media-3:{config.EXTRACTION_MODEL}"


KIT = re.compile(
    r"기념품|기념티|사은품|완주품|완주메달|참가자?지급품|참가자?패키지|레이스팩|티셔츠|"
    r"souvenir|giveaway|merchandise|racepack|finisher(?:kit|medal)|t-shirt", re.I,
)


def kit_page(label):
    key = re.sub(r"\s", "", label)
    return bool(KIT.search(key) and not re.search(r"추첨|경품|시상|순위|수상|구매|판매|경쟁", key))


def waiting_for_kit(label, text):
    if not kit_page(label):
        return False
    compact = re.sub(r"\s+", "", text)
    for match in re.finditer(r"준비중|추후(?:공개|발표|공지)|미정입니다", compact):
        prefix = compact[max(0, match.start()-33):match.start()]
        if re.search(r"(?:지도|코스|접수|주차|교통|행사장|운영|발송|배송)(?:안내|일정)?(?:는|가|은|이)?$", prefix):
            continue
        if re.search(r"시상|추첨|부상|상장|상금|[0-9]위|기록증|배송|이벤트|완주기록|접수기간", prefix):
            continue
        if (re.search(r"기념품|디자인|시안|티셔츠|사진|현재페이지|콘텐츠", prefix)
                or len(compact) < 500):
            return True
    return False


def not_announced(race, state, field, url, text):
    # Re-read the section on every crawl. Once the notice disappears, inspect the actual image bytes.
    compact = re.sub(r"\s+", "", text)
    digest = hashlib.sha256(compact.encode()).hexdigest()
    stage = "cache" if cached(race, field, digest) else "text"
    observe(race, state, field, url, stage, "NOT_ANNOUNCED", digest=digest)


def image_field(label, section=None):
    """Infer failure scope from the asset's own label or its dedicated section."""
    name = re.sub(r"\s+", "", label)
    if re.search("추첨|시상|주차장|오시는길|장식|배경|sponsor|background|logo", name, re.I):
        return None
    course = bool(re.search(r"코스|경로도|course|route|(?:^|[/_. -])map\b", name, re.I))
    gift = bool(KIT.search(name) or re.search(r"메달|재킷|자켓|\b(?:shirt|jacket|medal|gift)\b", name, re.I))
    if course != gift:
        return "course_images" if course else "giveaway_images"
    return section if not course else None


def observe(race, state, field, url, stage, result, *, digest=None):
    if not field:
        return
    if result != "COLLECTED" and field != "artwork":
        report = state.setdefault("report", {})
        if report.get(field) != "NOT_ANNOUNCED":
            report[field] = result
    history = race.setdefault("_media", [])
    if len(history) < 24:
        path = urlsplit(url)
        asset = path._replace(query="", fragment="").geturl() if not path.username else ""
        item = dict(field=field, url=asset[:900], stage=stage, result=result, version=VERSION)
        if digest:
            item["digest"] = digest
        history.append(item)


def cached(race, field, digest):
    """The caller still downloads the bytes. A changed URL or filename is not evidence of change."""
    reusable = {"IMAGE_REJECTED", "NOT_ANNOUNCED"}
    if field == "course_images" and race.get("courseRefresh"):
        reusable.add("COLLECTED")
    for item in race.get("previousMedia", []):
        if (item.get("field") == field and item.get("digest") == digest
                and item.get("version") == VERSION and item.get("result") in reusable):
            return item["result"]
    return None
