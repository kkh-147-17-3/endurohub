"""Public race guides with explicit event labels, separate from application and posting dates."""
from datetime import date, timedelta
import re
from urllib.parse import urljoin

from .official_source import OfficialPage


def text(doc):
    return " ".join(doc.get_text(" ", strip=True).split())


def period(body, label, years):
    match = re.search(
        label + r"\s*[:：]?\s*(20\d\d)\s*[.년/-]\s*(\d{1,2})\s*[.월/-]\s*(\d{1,2})(?!\d)"
        r"(?:\s*[일.]?\s*(?:\([^)]{1,6}\))?\s*[~∼–-]\s*(?:(20\d\d)[.년/-]\s*)?"
        r"(?:(\d{1,2})[.월/-]\s*)?(\d{1,2})(?![\d:]))?", body, re.I,
    )
    if not match:
        return None
    y, m, d, y2, m2, d2 = match.groups()
    try:
        start = date(int(y), int(m), int(d))
        end = date(int(y2 or y), int(m2 or m), int(d2 or d))
    except ValueError:
        return None
    if start.year in years and start <= end:
        return start.isoformat(), end.isoformat() if end != start else None


ICHEON = "https://www.2000sf.or.kr/game/game.php"
CHUNCHEON = "https://ccswim.or.kr/_CONTENTS/index.php?Sm_uid=10"
DAEJEON = "https://www.djswimming.or.kr/default/mp2/mp2_sub3.php"
ULSAN = "https://ulsanswimming.com/board/notice"
GANGWON = "https://www.gwswim.or.kr/bbs/board.php?bo_table=501"
SWIM_LISTS = (ICHEON, CHUNCHEON, DAEJEON, ULSAN, GANGWON)


def _swim_links(fetch, board):
    links = {}
    for anchor in fetch(board).select("a[href]"):
        label = text(anchor)
        if not re.search(r"수영\s*대회", label) or re.search("선발|결과|기록|대진표|감독자|학생전용|취소", label):
            continue
        target = urljoin(board, anchor["href"])
        if board == DAEJEON and "개최요강" in label and "마스터" in label:
            match = re.match(re.escape(board) + r"\?com_board_basic=read_form&com_board_idx=(\d{1,9})&", target)
            if not match:
                continue
            target = f"{board}?com_board_basic=read_form&com_board_idx={match[1]}&com_board_id=17"
        elif board == ULSAN and "참가요강" in label and re.fullmatch(re.escape(board) + r"/\d{1,10}", target):
            pass
        elif board == GANGWON and re.search("마스터|생활체육", label) and re.fullmatch(
                re.escape(board) + r"&wr_id=\d{1,9}", target):
            pass
        else:
            continue
        links[target] = re.split(r"\s+(?:개최|참가)요강", label)[0]
        if len(links) >= 10:
            break
    return links


def swimming(fetch, years, attachments):
    label = r"(?:대\s*회\s*기\s*간|대회일자|(?<!접수)일\s*시)"
    body = text(fetch(ICHEON))
    name = re.search(r"대회요강\s*(제\s*\d+\s*회.{1,70}?마스터즈\s*수영대회)", body)
    dates = period(body, label, years)
    if name and dates:
        yield OfficialPage("swimming", "이천시수영연맹", ICHEON, name[1], body, event_date=dates[0], event_end_date=dates[1])
    for row in fetch(CHUNCHEON).select("tr"):
        link = row.select_one('a[href*="list_action_form.B_uid.value"]')
        if not link or not re.search("마스터즈|일반부|생활체육", text(link)) or "수영대회" not in text(link):
            continue
        number = re.search(r"B_uid.value='(\d{1,9})'", link["href"])
        dates = period(text(row), r"(?=\d{4}-\d\d-\d\d)", years)
        if number and dates:
            url = CHUNCHEON + "&BOARD_PAGE=view&B_uid=" + number[1]
            yield OfficialPage("swimming", "춘천시수영연맹", url, text(link), text(row), evidence_urls=(CHUNCHEON,),
                               event_date=dates[0], event_end_date=dates[1])
    for board, organizer in ((DAEJEON, "대전수영연맹"), (ULSAN, "울산광역시수영연맹"), (GANGWON, "강원특별자치도수영연맹")):
        for url, title in _swim_links(fetch, board).items():
            doc = fetch(url)
            body = text(doc.select_one("#bo_v_con") or doc)
            if title.replace(" ", "") not in text(doc).replace(" ", ""):
                continue
            dates = period(body, label, years)
            guides = attachments(doc, url) if board == GANGWON else ()
            if not dates and guides and title[:4].isdigit() and int(title[:4]) in years:
                yield OfficialPage("swimming", organizer, url, title, body, evidence_urls=(board,), attachments=guides)
            elif dates:
                yield OfficialPage("swimming", organizer, url, title, body, evidence_urls=(board,),
                                   event_date=dates[0], event_end_date=dates[1], attachments=guides)


JEJU = "https://www.jejutrail.com/"
JEJU_SCHEDULE = "https://cdn.imweb.me/thumbnail/20261210/0cbd51d073234.png"
JEJU_SCHEDULE_SHA256 = "0cc4594a940ee734adc7bf58d0228cd070d1bc717281d0b0b766c34cd5bb23f5"
OREUM = "https://www.jejuoreumtrailrunning.com/"


def _race_schedule(body, dates):
    """Keep the venue, but do not offer the expo-only check-in as a race date."""
    day = date.fromisoformat(dates[0])
    before = day - timedelta(days=1)
    if dates[1]:
        return body
    expo = re.compile(
        rf"DAY1 {before.month}\.{before.day}\([월화수목금토일]\) "
        r"\d\d?:\d\d - \d\d?:\d\d 전 종목 사전 장비 검사 및 선수 등록 "
        r"(?P<venue>[가-힣 ]{2,35}) EXPO(?: \([\d: ~-]+미정 / 브랜드별 상이\))? "
        rf"(?=DAY2 {day.month}\.{day.day}\([월화수목금토일]\))"
    )
    return expo.sub(r"사전 장비 검사 및 선수 등록 장소 \g<venue> ", body)


def trail(fetch, years):
    for slug, rules_slug, identity in (("46", "48", "울릉도"), ("158", "160", "정글")):
        url = "https://www.osk.run/" + slug
        doc = fetch(url)
        body = text(doc)
        title = re.search(r"대회명\s*:\s*([^▣]{1,80}트레일[^▣]{0,30})\s*▣", body)
        dates = period(body, r"▣\s*일\s*시", years)
        if title and dates:
            links = ()
            if identity in title[1] and any(
                text(a) == "대회규정" and a.get("href") == "/" + rules_slug
                for a in doc.select("a[href]")
            ):
                rules_url = urljoin(url, "/" + rules_slug)
                rules = text(fetch(rules_url))
                if "대회규정" in rules and re.search(r"참가\s*자격", rules):
                    body += "\n" + rules
                    links = (rules_url,)
            yield OfficialPage("trail_running", "아웃도어스포츠코리아", url, title[1].strip(), body,
                               event_date=dates[0], event_end_date=dates[1], evidence_urls=links)
    for slug, city, code in (("racescheduleinfo", "동두천", "DDC"), ("ccinfo", "춘천", "CC")):
        url = "https://korea50k.com/" + slug
        body = text(fetch(url))
        dates = period(body, r"대회\s*일정\s*RACE DATE", years)
        if dates and code in body and "KOREA 50K" in body:
            yield OfficialPage("trail_running", "KOREA 50K", url, f"{dates[0][:4]} KOREA 50K {code}({city})",
                               _race_schedule(body, dates), event_date=dates[0], event_end_date=dates[1])
    doc = fetch(JEJU)
    body = text(doc)
    dates = period(body, r"(?:함께 달려요|대회\s*일정)", years)
    if dates and doc.title and "제주국제트레일러닝" in text(doc.title) and dates[0][:4] in text(doc.title):
        body = body.split("상호명:")[0].split("사업장 주소")[0]
        status = "closed" if "접수 마감" in body else "unknown"
        rules = JEJU + "64"
        details = text(fetch(rules)).split("상호명:")[0]
        links = ()
        if dates[0][:4] + " 제주국제트레일러닝" in details:
            body += "\n" + details
            links = (rules,)
        images = ()
        if (dates == ("2027-04-08", "2027-04-11") and links
                and any(text(a) == "100K" for a in doc.select('a[href="/67"]'))):
            course = fetch(JEJU + "67")
            if (course.title and text(course.title) == text(doc.title)
                    and course.find(attrs={"data-bg": f"url({JEJU_SCHEDULE})"})):
                links += (JEJU + "67",)
                images = (JEJU_SCHEDULE,)
        yield OfficialPage("trail_running", "트레일월드", JEJU, text(doc.title), body, evidence_urls=links,
                           event_date=dates[0], event_end_date=dates[1], image_urls=images, status=status)
    body = text(fetch(OREUM))
    dates = period(body, r"제주\s*오름\s*트레일\s*일정", years)
    if dates:
        yield OfficialPage("trail_running", "제주오름트레일런", OREUM, dates[0][:4] + " 제주 오름 트레일",
                           body, event_date=dates[0], event_end_date=dates[1])


XC = "https://www.xcworks.com"
XC_LIST = XC + "/main/main.html"
BINGGRAE = "https://www.binggraegranfondo.com/sub/event.html"
JINAN = "https://jtvplus.com/page/01.php"


def _xc_first_round(doc, years):
    """Only split a single table whose second round explicitly sells cancellations."""
    rows = doc.select("tr")
    first = [r for r in rows if re.match(r"1차\s*접수", text(r))]
    second = [r for r in rows if re.match(r"2차\s*접수", text(r))]
    if len(first) != 1 or len(second) != 1 or not re.search(r"1차\s*취소분", text(second[0])):
        return None
    table = first[0].find_parent("table")
    if not table or second[0].find_parent("table") is not table:
        return None
    label = r"(?:접수|Registration)\s*"
    signup_years = years | {y - 1 for y in years}
    start = period(text(first[0]), label, signup_years)
    later = period(text(second[0]), label, signup_years)
    if not start or not later or start[0] >= later[0]:
        return None
    second[0].decompose()
    for row in table.select("tr"):
        if re.match(r"환불\s*안내", text(row)) and "2차" in text(row):
            row.decompose()
    return start[0]


def cycling(fetch, years):
    closed = set()
    guides = {BINGGRAE: "빙그레", JINAN: "투르 드 진안고원"}
    for link in fetch(XC_LIST).select("a[href]"):
        if re.fullmatch(r"/sub/race\.html\?type=view&wrNo=[1-9]\d{0,7}", link["href"]):
            guides[XC + link["href"]] = "XCWORKS"
            menu = link.find_parent("ul", class_="link")
            if (menu and len(menu.select('a[href*="wrNo="]')) == 1
                    and any(text(row).replace(" ", "") == "접수마감" for row in menu.select("li"))):
                closed.add(XC + link["href"])
    for url, organizer in list(guides.items())[:22]:
        doc = fetch(url)
        start = _xc_first_round(doc, years) if organizer == "XCWORKS" else None
        body = text(doc)
        heading = re.search(r"(?:행사명|대회명)\s*(?:TITLE|:)?\s*(.{3,100}?)\s+(?:일시\s*/\s*장소|대회기간)", body)
        dates = period(body, r"(?:일시\s*/\s*장소(?:\s*Date/\s*Venue)?|대회기간)", years)
        if not heading or not dates:
            continue
        title = re.split(r"\s+20\d\d\s+[A-Z]", heading[1])[0]
        if not re.search(r"그란폰도|메디오폰도|사이클|자전거|MTB|백두대간챌린지|투르 드 진안고원", title, re.I):
            continue
        yield OfficialPage("cycling", organizer, url, title, body, event_date=dates[0], event_end_date=dates[1],
                           registration_start=start, status="closed" if url in closed else "unknown",
                           evidence_urls=(XC_LIST,) if organizer == "XCWORKS" else ())
