"""Evidence used to distinguish organizer editions. No network or model calls."""
import re
import unicodedata


def compact(value):
    return re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", value).casefold())


YEAR = re.compile(r"(?<!\d)(20\d\d)(?!\d)년?")
EDITION = re.compile(r"(?<!\d)(?:제\s*)?(\d{1,3})\s*회(?!원|기록|차)")
ORDINAL = re.compile(r"(?<!\w)(\d{1,3})(?:st|nd|rd|th)\b", re.I)
SEASON = re.compile(r"(?<![a-z])(spring|fall|autumn|winter|summer)(?![a-z])", re.I)
TITLE = re.compile(
    r"(?:대\s*회|행사)\s*명(?:칭)?\s*[:：]?\s*(.{1,140}?)"
    r"(?=\s*(?:대\s*회\s*일|행사일|일\s*[시정]|접수|장\s*소|주\s*최|참가|$))"
)


def title_parts(title):
    name = EDITION.sub(" ", YEAR.sub(" ", title.lower()))
    name = re.sub(r"(spring|fall|autumn|winter|summer)with\b", r"\1", name)
    name = re.sub(r"마라톤\s*대회", "마라톤", name)
    name = re.sub(r"\([一-龥]+\)|\(\s*예정\s*\)|이?\s*함께하는|전국(?=\s*마라톤)|\bwith\b", " ", name)
    return re.findall(r"[가-힣a-z0-9]+", name)


def title_matches(text, race):
    label = TITLE.search(text)
    value = label[1] if label else text
    expected = race["title"]
    edition = EDITION.search(expected)
    if label:
        years = set(YEAR.findall(value))
        if years and years != {race["raceDate"][:4]}:
            return False
    if edition and edition[1] not in EDITION.findall(value) + ORDINAL.findall(value):
        return False
    parts = title_parts(expected)
    name = "".join(title_parts(value))
    if not parts or not re.search(".{0,3}".join(parts), name):
        return False
    season = SEASON.search(expected)
    return not season or season[1].casefold() in name


# A field value can include "코스" and more than one start. Only another
# heading ends it. A nested meeting point takes priority over the route.
VENUE = re.compile(
    r"(?P<kind>집\s*결|출\s*발|개\s*최|대\s*회|행\s*사|(?<!\S))\s*장\s*소|"
    r"(?<!\S)(?:집결지|출발지|행사장)(?=[\s:：])|(?<!\S)대회장(?=\s*[:：])"
)
END_FIELD = re.compile(
    r"참\s*가|주\s*[최관]|후\s*원|협\s*찬|접\s*수|신\s*청|(?:대회\s*)?종\s*목|부\s*문|모\s*집|"
    r"일\s*[시정]|문\s*의|도착지|더보기|행사장 바로가기|유의사항|코스\s*(?:안내|지도|소개|\d)|"
    r"대회\s*(?:코스|일|명|요강|출발|개요)|교통|오시는|시상|등록|제한시간|집결시간|출발시간|"
    r"규모|집결과 출발|출발 및 도착|카카오톡|이용약관|\d+\s*[kK](?:[mM])?\s*·\s*\d+\s*[kK](?:[mM])?\s*공통"
)
COURSE = re.compile(r"(?<!\S)(풀|하프|full|half|\d+(?:\.\d+)?\s*k(?:m)?)\s*코스\s*[:：]\s*", re.I)


def _image_title(title):
    # Rock'n Run prints its English event name on the map. Keep any season and edition.
    return "".join(title_parts(title)).replace("jangsutrailrace", "장수트레일레이스")


def image_title_matches(title, race):
    """An explicitly named poster can use a shortened title, but not another edition."""
    years = set(YEAR.findall(title))
    if years and years != {race["raceDate"][:4]}:
        return False
    editions = set(EDITION.findall(title))
    if editions and EDITION.search(race["title"]) and editions != set(EDITION.findall(race["title"])):
        return False
    printed = _image_title(title)
    expected = _image_title(race["title"])
    return bool(printed and expected and (printed in expected or expected in printed))


def image_card_conflicts(image, race):
    if not race.get("raceDate") or not race.get("title"):
        return False
    # Ignore upload folders, global navigation and previous cards.
    for text in (image.get("label"), image.get("card")):
        if not text:
            continue
        day = DATE.search(text)
        if day and relevant_date(text, day):
            if iso_day(day) != race["raceDate"]:
                return True
            text = text[:day.start()] + " " + text[day.end():]
        # A relay name may omit "marathon". A generic relay category on its
        # own, without a year or edition, is not an event title.
        named_relay = re.search(r"릴레이|\brelay\b", text, re.I) and (EDITION.search(text) or YEAR.search(text))
        if named_relay or re.search(r"마라톤|트레일런|페스티벌|레이스|marathon|\brace\b|대회명", text, re.I):
            if not image_title_matches(text, race):
                return True
        elif re.match(r"^\s*20\d\d(?!\d)", text) and not text.strip().startswith(race["raceDate"][:4]):
            return True
    return False


def meeting_point(text):
    text = re.sub(r"집결지\s*[·/]\s*도착지\s*", "집결지 ", text)
    candidates = []
    labels = list(VENUE.finditer(text))
    for index, label in enumerate(labels):
        end = labels[index + 1].start() if index + 1 < len(labels) else len(text)
        value = END_FIELD.split(text[label.end():end], maxsplit=1)[0].strip(" 〉:：-○·•※")
        value = re.sub(r"[\U0001F300-\U0001FAFF\u200d\u2640\u2642\ufe0f]+$", "", value).strip()
        value = re.sub(r"\)(?=[가-힣])", ") ", value)
        if not value or len(value) > 150 or re.search(
            r"^안내|안내$|셔틀버스|준비\s*중|추후|미정|다시 확인|엘리트\s*마스터즈|^바로가기|^및 |^번호|"
            r"주변 혼잡|예상되|열릴 계획|하시기|합니다$|물품보관|^기념품|찾아가기", value
        ):
            continue
        # A sentence about the start or nearby landmarks isn't part of the address.
        value = re.sub(r"(\S{3,})\s*[^.]{1,25}\1에서\s*출발합니다.*$", r"\1", value)
        courses = list(COURSE.finditer(value))
        if courses:
            places = []
            for n, m in enumerate(courses):
                stop = courses[n + 1].start() if n + 1 < len(courses) else len(value)
                point = value[m.end():stop].strip(" /·,")
                if point:
                    places.append(f"{m[1]}코스: {point}")
            value = " / ".join(places)
        if value.count(")") > value.count("("):
            value = value.removesuffix(")")
        if not 2 <= len(value) <= 100 or not re.search("[가-힣a-zA-Z]", value):
            continue
        priority = 3 if label[0].startswith(("집", "출")) else 2 if label["kind"] else 1
        candidates.append((priority, value))
    if not candidates:
        return ""
    best = max(n for n, _ in candidates)
    choices = {value for n, value in candidates if n == best}
    def key(value):
        value = re.sub(r"(?<=\d)\s*\([가-힣]+[리동] [\d-]+\)$", "", value)
        return compact(re.sub(r"\s*일원\s*\(", "(", value))
    if len({key(v) for v in choices}) != 1:
        return ""
    return min(choices, key=lambda v: (len(v), v))


def dated_heading(text, race, page_title=""):
    """Only a named guide, or its heading next to a race date, can move a venue."""
    name = "".join(title_parts(race["title"]))
    if len(name) < 4 and not (len(name) >= 3 and name == compact(page_title)
                              and race["raceDate"][:4] in race["title"]):
        return False
    title = TITLE.search(text)
    if title:
        return bool(DATE_LABEL.search(text) or DATE.search(title[1]))
    for label in DATE_LABEL.finditer(text):
        heading = text[max(0, label.start() - 115):label.start()]
        if not set(YEAR.findall(heading)) <= {race["raceDate"][:4]}:
            continue
        if title_matches(heading, race) and not re.search(r"접수기간|신청기간|신청마감", heading):
            return True
    return False


PERIOD = re.compile(
    r"(?:대\s*회\s*(?:기\s*간|일\s*[시정])|행사기간|\bDATE)\s*[:：]?\s*"
    r"(20\d\d)\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})일?\s*(?:\([^)]+\))?\s*"
    r"[~–—-]\s*(?:(20\d\d)\s*[년./-]\s*)?(?:(\d{1,2})\s*[월./-]\s*)?(\d{1,2})(?!\d)", re.I
)
DAY = re.compile(r"(?<![\d.])(\d{1,2})\s*[월./]\s*(\d{1,2})(?:일|\s*\([월화수목금토일]\)|\s+(?:MON|TUE|WED|THU|FRI|SAT|SUN)\b)", re.I)


def start_in_period(text, race):
    """Return None for a single-day format. Registration and award days are not race days."""
    from datetime import date
    match = PERIOD.search(text)
    if not match:
        return None
    year, month, day, last_year, last_month, last_day = match.groups()
    try:
        target = date.fromisoformat(race["raceDate"])
        first = date(int(year), int(month), int(day))
        last = date(int(last_year or year), int(last_month or month), int(last_day))
    except ValueError:
        return False
    if not first <= target <= last:
        return False
    rows = list(DAY.finditer(text, match.end()))
    for n, row in enumerate(rows):
        if (int(row[1]), int(row[2])) != (target.month, target.day):
            continue
        end = rows[n + 1].start() if n + 1 < len(rows) else len(text)
        section = text[row.end():min(end, row.end() + 350)]
        if re.search(r"(?<!셔틀 )(?<!버스 )출발(?!지|까지)|\bRACE START\b", section, re.I):
            return True
    return False


DATE_LABEL = re.compile(
    r"(?:(?:대\s*회|행사|개최)\s*(?:일\s*[시자정]|일|날짜)|(?<!\S)일\s*[시정]|\b(?:RACE\s+)?DATE)\s*[:：]?\s*"
    r"(?:(?:\d+(?:\.\d+)?\s*km?)\s*[:：]\s*)?(?=\d{4})", re.I
)
DATE = re.compile(r"(?<!\d)(20\d\d)\s*[년./-]\s*(\d{1,2})\s*[월./-]\s*(\d{1,2})(?!\d)")
OTHER_DATE = re.compile(
    r"(?:접수|신청|등록|결제|모집|환불|발송|배송|참가연령|추첨|수령|발표|TICKET\s*OPEN|REGISTRATION)"
    r"(?:\s*(?:일시|일정|마감|기간|시작|오픈|종료|날짜|일|DATE))*\s*[:：]?\s*$", re.I
)


def provisional_date(text, race):
    expected = tuple(map(int, race["raceDate"].split("-")))
    for label in DATE_LABEL.finditer(text):
        day = DATE.match(text, label.end())
        if day and tuple(map(int, day.groups())) == expected and re.match(
            r"일?\.?\s*(?:\([월화수목금토일](?:요일)?\)\s*)?[\[(]?\s*(?:개최\s*)?예정",
            text[day.end():],
        ):
            return True
    return False


def relevant_date(text, match):
    if not match or OTHER_DATE.search(text[max(0, match.start()-28):match.start()]):
        return False
    return not re.match(r"일?\s*(?:이전|이후)?\s*출생", text[match.end():])


def iso_day(match):
    return "%04d-%02d-%02d" % tuple(map(int, match.groups()))


def course_section(race, body):
    """Restrict flattened calendar text to a unique date + title before reading fees."""
    current = re.split(r"(?<!\S)(?:지난|역대|이전)\s*대회(?=\s|$)", body, maxsplit=1)[0]
    if not race.get("raceDate") or not race.get("title"):
        return current
    days = [day for day in DATE.finditer(current) if relevant_date(current, day)
            and not re.search(r"(?:[~～–—-]|부터)\s*$", current[max(0, day.start()-8):day.start()])]
    if len(days) < 2:
        return current
    # Notices, qualification deadlines and repeated guide headings aren't fee cards.
    if not re.search(r"참가비|참가\s*종목|종목\s*[:：]", current[days[1].end():]):
        return current
    title = compact(race["title"])
    matches = []
    calendar = False
    for index, day in enumerate(days):
        stop = days[index + 1].start() if index + 1 < len(days) else len(current)
        heading = re.sub(r"^일?\.?\s*(?:\([월화수목금토일](?:요일)?\))?", "", current[day.end():stop])
        if compact(heading).startswith(title):
            calendar = True
            if iso_day(day) == race["raceDate"]:
                matches.append(current[day.start():stop].strip())
    if not calendar:
        return current
    return matches[0] if len(matches) == 1 else ""


DATE_AND_VENUE = re.compile(
    r"일\s*시\s*[/·]\s*장\s*소\s*[:：]?\s*"
    r"(20\d\d\s*[년./-]\s*\d{1,2}\s*[월./-]\s*\d{1,2}[일.]?\s*"
    r"(?:\([월화수목금토일](?:요일)?\)\s*)?(?:오[전후]\s*)?\d{1,2}:\d\d)\s+"
)


def series_title(summary, guide, race):
    """A trail series may use an English header and a different Korean subtitle.

    Only accept a dated, numbered header with both the series' distinctive
    identifiers and the same distance and edition in the linked guide.
    """
    edition = EDITION.search(race["title"])
    title = TITLE.search(guide)
    if not summary or not edition or not title:
        return False
    first = DATE.search(summary)
    if not first or tuple(map(int, first.groups())) != tuple(map(int, race["raceDate"].split("-"))):
        return False
    heading = summary[:first.start()].casefold()
    number = edition[1]
    if not re.search(rf"(?:제\s*{number}\s*회|\b{number}(?:st|nd|rd|th)\b)", heading):
        return False
    if not re.match(rf"제\s*{number}(?!\d)", title[1]):
        return False
    identifiers = set(re.findall(r"[a-z]{3,}", race["title"].casefold()))
    if len(identifiers) < 2 or not all(word in compact(heading) for word in identifiers):
        return False
    distances = re.findall(r"(?<!\d)(\d{1,3})\s*k(?:m)?\b", heading)
    return ("울트라" in race["title"] and "울트라" in title[1] and "ultra" in heading
            and any(re.search(rf"(?<!\d){n}\s*km?", title[1], re.I) for n in distances))


def competition_match(text, race):
    """Cross-check bilingual event names, the city and the advertised distance."""
    parts = re.fullmatch(r"(?:20\d\d\s*)?(런텐|run10)\s*([가-힣]{2,8})\s*(?:전국\s*)?(\d+)km?\s*대회", race["title"], re.I)
    if not parts:
        return False
    _, city, distance = parts.groups()
    day = tuple(map(int, race["raceDate"].split("-")))
    dates = {tuple(map(int, d.groups())) for d in DATE.finditer(text)}
    name = compact(text)
    return bool(dates == {day} and f"run10{city}" in name
                and re.search(rf"(?<![\d.]){distance}\s*km", text, re.I))


def dated_entry(summary, card, text, race):
    """Verify a dated link by its own series header even if the route is abbreviated."""
    if not summary or not card.startswith("[" + race["raceDate"] + "]"):
        return False
    first = DATE.search(summary)
    if not first or tuple(map(int, first.groups())) != tuple(map(int, race["raceDate"].split("-"))):
        return False
    name = compact(card.partition("]")[2])
    return (len(name) >= 5 and name in compact(text) and title_matches(summary[:first.start()], race)
            and not re.search(r"대\s*회\s*명", text))


def widget_venue(text):
    match = re.search(r"\bLOCATION\s+(.{2,100}?)\s+RACE\b", text)
    if match:
        # The same venue can be followed by a second, more specific landmark.
        return re.sub(r"^(\S+\s+\S+)(.+?)\s+\1\s+", r"\1\2 / \1 ", match[1])
    match = re.search(r"\bRACE VENUE\s+([가-힣\d() ·-]{2,90})", text)
    return match[1].strip() if match else ""


def regional_edition(heading, text, race):
    """The organizer may print 'city | CODE' while the DB uses 'CODE(city)'."""
    region = re.fullmatch(r"(?:20\d\d\s*)?(.+?)\s+([A-Z]{2,5})\s*\(([가-힣]+)\)", race["title"])
    return bool(region and re.search(rf"\b{region[2]}\b", heading)
                and compact(region[1]) in compact(text)
                and re.search(rf"{region[3]}\s*\|\s*{region[2]}(?:\b|(?=[가-힣]{{2,12}}\s*\|))", text))


def linked_virtual_period(root, faq, race):
    """Recognize a multiweek team challenge when only the sign-up dates include a year."""
    if compact(race.get("location") or "") != "전국" or not re.search(r"트레드밀\s*기록(?:도|을)?\s*인정", faq):
        return False
    team = re.search(r"(\d+\s*k\s*돌파\s*팀\s*마라톤)", race["title"], re.I)
    if not team or compact(team[1]) not in compact(faq):
        return False
    year, month, day = map(int, race["raceDate"].split("-"))
    months = "JANUARY FEBRUARY MARCH APRIL MAY JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER DECEMBER".split()
    return bool(re.search(rf"\b{months[month-1]}\s+{year}\s+\d+주.{{0,30}}?(?<!\d)0?{month}월\s*0?{day}일.{{0,16}}시작", root, re.I)
                and re.search(r"전국\s*동시\s*출발", root) and re.search(r"기록\s*인증", root))


def check(text, race, *, allow_update=False, summary="", card="", heading=""):
    """Return a rejection reason and an optional newly observed meeting point."""
    if not text:
        return "PAGE_EMPTY", ""
    text = DATE_AND_VENUE.sub(r"일시 \1 장소 ", " ".join(text.split()))
    day = tuple(map(int, race["raceDate"].split("-")))
    period = start_in_period(text, race)
    dates = [d for d in DATE.finditer(text) if relevant_date(text, d)]
    labelled = [d for m in DATE_LABEL.finditer(text) if relevant_date(text, d := DATE.match(text, m.end()))]
    evidence = {tuple(map(int, d.groups())) for d in (labelled or dates) if d}
    if not evidence:
        return ("DATE_MISSING" if TITLE.search(text) or VENUE.search(text) else "MENU_DISCOVERY_FAILED"), ""
    # A nationwide challenge may advertise a synchronized finale weeks later.
    # That is not a start time or a common meeting point for the first day.
    if (day in evidence and re.search(r"(?:비대면|버추얼|전국\s*동시|온라인\s*마라톤|트레드밀\s*기록(?:도|을)?\s*인정)", text)
            and re.search(r"(?:기록\s*인증|인증한\s*거리|누적\s*거리|하루\s*(?:한|1)\s*기록)", text)
            and re.search(r"\d+\s*주(?:차|간|입니다|[ ,])|며칠간|\d+\s*일간", text)):
        return "VIRTUAL_PERIOD", ""
    if period is False:
        if int(PERIOD.search(text)[1]) < day[0]:
            return "PREVIOUS_EDITION", ""
        return "RACE_DAY_UNCONFIRMED", ""
    if period is None and evidence != {day}:
        if all(d[0] < day[0] for d in evidence):
            return "PREVIOUS_EDITION", ""
        return ("DATE_AMBIGUOUS" if len(evidence) > 1 else "DATE_MISMATCH"), ""
    edition = EDITION.search(race["title"])
    label = TITLE.search(text)
    if not label and labelled:
        heading_text = text[max(0, labelled[0].start()-85):labelled[0].start()]
        header_year = re.search(r"(?:^|\s)(20\d\d)년?\s+([^0-9]{3,60})$", heading_text)
        if header_year and int(header_year[1]) != day[0] and title_matches(header_year[2], race):
            return "PREVIOUS_EDITION" if int(header_year[1]) < day[0] else "DATE_MISMATCH", ""
    edition_text = label[1] if label else text
    if edition and EDITION.search(edition_text) and edition[1] not in EDITION.findall(edition_text):
        return "EDITION_MISMATCH", ""
    widget = widget_venue(text)
    venue = compact(race.get("location") or "")
    place = widget or meeting_point(text)
    # After enrichment the stored venue can be the precise meeting point
    # on the guide rather than the short label still used on the calendar.
    linked = bool(labelled and (series_title(summary, text, race) or
                  dated_entry(summary, card, text, race) or
                  (widget and regional_edition(heading, text, race)) or
                  (card and venue and (venue in compact(card) or venue == compact(place or ""))
                   and competition_match(card, race) and competition_match(text, race))))
    if not linked and not title_matches(text, race):
        return "TITLE_MISMATCH", ""
    if period and (match := re.search(r"\bVENUE\s*(.{2,100}?)\s*REGISTRATION", text, re.I)):
        place = match[1].strip()
    if allow_update and place and compact(place) != venue and (linked or dated_heading(text, race, heading)):
        return "MATCHED", place
    if len(venue) < 2:
        return "VENUE_MISSING", ""
    if place:
        if venue in compact(place):
            return "MATCHED", ""
        campus = re.fullmatch(r"([가-힣]{2,}대학교)([가-힣]{2,10})캠퍼스", venue)
        if (not allow_update and campus and compact(place) == campus[1]
                and campus[2] in title_parts(race["title"]) and title_matches(text, race)
                and dated_heading(text, race, heading) and "캠퍼스" not in text):
            return "MATCHED", ""
        return "VENUE_MISMATCH", ""
    if not VENUE.search(text) and venue in compact(text):
        return "MATCHED", ""
    return "VENUE_MISSING", ""


def other_season(text, race):
    """Compare a year + event headline, excluding season names in mixed navigation."""
    season = SEASON.search(race["title"])
    if not season:
        return ""
    stem = compact("".join(title_parts(race["title"][:season.start()])))
    if len(stem) < 3:
        return ""
    pattern = re.compile(re.escape(race["raceDate"][:4] + stem) + r"(spring|fall|autumn|summer|winter)", re.I)
    found = {m[1].casefold() for m in pattern.finditer(compact(text))}
    aliases = {"autumn", "fall"} if season[1].lower() in {"fall", "autumn"} else {season[1].lower()}
    return sorted(found)[0].title() if found and not found.intersection(aliases) else ""


def corroborates_edition(guide, race):
    """Match a dated Korean title and full venue even when the numbered edition is absent."""
    expected = race["title"]
    if (not guide.title or not guide.venue or guide.date != race["raceDate"] or not EDITION.search(expected)
            or EDITION.search(guide.title) or ORDINAL.search(guide.title)
            or set(YEAR.findall(guide.title)) - {guide.date[:4]}):
        return False
    # Check explicit seasons before removing an optional translated subtitle.
    seasons = {"spring": "봄", "summer": "여름", "autumn": "가을", "fall": "가을", "winter": "겨울"}
    if any(seasons[s.casefold()] not in expected for s in SEASON.findall(guide.title)):
        return False
    title = compact(re.sub(r"[a-zA-Z\s()]+$", "", YEAR.sub("", guide.title)))
    if len(title) < 5 or title != compact(YEAR.sub("", EDITION.sub("", expected))):
        return False
    venue = compact(race.get("location") or "")
    actual = compact(guide.venue)
    return len(venue) >= 5 and (actual == venue or bool(re.fullmatch(
        r"(?:서울|부산|대구|인천|광주|대전|울산|세종)(?:특별시|광역시|시)?" + re.escape(venue), actual)))
