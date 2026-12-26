"""Registration detail and dated rulebook on shared race calendars."""
import re
from collections import defaultdict
from urllib.parse import parse_qs, urlsplit

from . import identity, organizer_checks

DATE = identity.DATE.pattern
TIME = r"(?:[01]\d|2[0-3]):[0-5]\d"
LOCATION = re.compile(rf"([가-힣A-Za-z ]{{2,30}}?)\s*\(?({TIME})\)?")
COURSE = re.compile(r"([가-힣]{0,10})\s*(\d{1,3}(?:\.\d+)?km)", re.I)
PRICE = re.compile(rf"{COURSE.pattern}\s*[-=]>\s*(\d{{1,3}}(?:,?\d{{3}})+)\s*원", re.I)


def _points(text):
    stops = []
    for key, time in LOCATION.findall(text):
        name = re.sub(r"\s*주차장$", " 주차장", key.strip()).strip()
        stops.append((name, time))
    return stops


def _display(points):
    return " / ".join(f"{name} {time}" for name, time in points)


def _date(m):
    return "-".join(x.zfill(2) for x in m.groups()[:3])


def _same_series(title, race):
    """Keep route and edition exact. Ignore qualification suffixes only on paired registration records."""
    def key(value):
        return re.sub(r"(utmbinde[ax]itra)(?:인증|국제)?", "utmbindexitra", identity.compact(value))

    editions = identity.EDITION.findall(race["title"])
    return (len(editions) == 1 and identity.EDITION.findall(title) == editions
            and key(race["title"]) == key(title))


def rulebook(text, race):
    # Read the labelled article, never an old edition number in the navigation header.
    for article in re.split(r"대\s*회\s*명\s*[:：]", text)[1:]:
        day = re.search(rf"일\s*시\s*[:：]\s*{DATE}일?\s*(?:\([가-힣]+\))?\s*{TIME}\s*출발\s*장\s*소\s*[:：]", article)
        if not day or _date(day) != race["raceDate"]:
            continue
        title = article[:day.start()]
        if identity.EDITION.search(title) and identity.EDITION.findall(title) != identity.EDITION.findall(race["title"]):
            continue
        routes = re.findall(r"[가-힣]{3,}", identity.EDITION.sub("", race["title"]))
        if not any(word in identity.compact(title) for word in routes):
            continue
        points = re.match(rf"(?:\s*[,·]?\s*[가-힣A-Za-z ]{{2,30}}\s*\({TIME}\)){{2,8}}", article[day.end():])
        if points:
            return _points(points[0])
    return None


def _parse_fees(classes, fees):
    """Require every course/condition pair verbatim, including repeated unlabelled rows."""
    names = [COURSE.fullmatch(piece.strip()) for piece in classes.split("/")]
    rows = [PRICE.fullmatch(piece.strip()) for piece in fees.split("/")]
    if not 2 <= len(names) == len(rows) <= 40 or not all(names) or not all(rows):
        return [], ""
    groups = defaultdict(dict)
    unlabelled = defaultdict(set)
    for name, row in zip(names, rows):
        if name.groups() != row.groups()[:2]:
            return [], ""
        group, distance, raw = row.groups()
        fee = int(raw.replace(",", ""))
        if not 1000 <= fee <= 2_000_000:
            return [], ""
        if not group:
            unlabelled[distance].add(fee)
        elif group in groups[distance]:
            return [], ""
        else:
            groups[distance][group] = fee
    if unlabelled:
        summary = ", ".join(f"{k} " + " / ".join(f"{fee:,}원" for fee in sorted(v, reverse=True))
                            for k, v in unlabelled.items() if len(v) > 1)
        return [], summary
    if not groups or not all(len(row) > 1 and row.keys() == next(iter(groups.values())).keys() for row in groups.values()):
        return [], ""
    return [{"name": distance, "feeOptions": [
        {"name": label, "price": amount, "general": False} for label, amount in options.items()
    ]} for distance, options in groups.items()], ""


def observe(race, url, text, card, documents, remaining, payload):
    params = parse_qs(urlsplit(url).query)
    if (not card.startswith("[" + race["raceDate"] + "]") or params.get("link") != ["event"]
            or params.get("einc") != ["eindex"] or len(params.get("opp", [])) != 1
            or len(params.get("csno", [])) != 1 or not documents):
        return None
    title = card.partition("]")[2].strip()
    if not _same_series(title, race):
        return None
    # Bind the dated link to its own registration body. Ignore stale mastheads and other sidebar entries.
    body = text.rpartition(title)[2].lstrip()
    day = re.match(rf"접수(?:중|마감)\s*\(\d{{8}}~\d{{8}}\).{{0,40}}?참가신청\s*일\s*시\s*{DATE}", body)
    if not day or _date(day) != race["raceDate"]:
        return None
    fields = re.search(r"장\s*소\s+(.{2,145}?)\s+종\s*목\s+(.{2,480}?)\s+참가비\s+(.{2,1250}?)\s+주관", body)
    if not fields:
        return None
    stops = _points(fields[1])
    if len(stops) < 2:
        return None
    sources = [url, *documents]
    rows, disputed = _parse_fees(fields[2], fields[3])
    if disputed and "distances" in remaining:
        organizer_checks.add(race, "OPTION_CONFLICT", f"참가비 조건 미표기 · {disputed}", *sources)
    def signature(points):
        return [(identity.compact(k).removesuffix("주차장"), t) for k, t in points]

    for published in documents.values():
        if signature(published) != signature(stops):
            organizer_checks.add(race, "VENUE_CONFLICT",
                                 f"접수 안내 {_display(stops)} · 대회 요강 {_display(published)}", *sources)
            return "VENUE_CONFLICT"
    location = _display(next(iter(documents.values())))
    if len(location) > 100:
        return None
    payload.update(identity=race["identity"], detailUrl=url, sources=sources[:4], location=location)
    if "distances" in remaining and rows:
        payload["distances"] = rows
        payload["conditionalFees"] = True
    return "MATCHED"
