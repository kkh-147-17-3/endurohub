"""KMA event pages share a UUID. Only follow links under that specific event."""
from urllib.parse import urlsplit
import json
import re

from . import guides, notices
from playwright.sync_api import Error

from .navigation import expanded_links, event_id


def venue(value):
    compact = re.sub(r"[\W_]", "", value)
    return {"금산인삼엑스포광장주차장": "금산인삼엑스포주차장"}.get(compact, compact)


def matches(race, info):
    def title(value):
        value = re.sub(r"3\s*[·.]\s*1절", "삼일절", value)
        value = re.sub(r"(?i)(\d+)k(?!m)", r"\1km", value)
        return re.sub(r"마라톤대회(?=[토일]?$)", "마라톤", re.sub(r"[\W_]", "", value.lower()))
    name = title(info["nameKr"])
    expected = title(race["title"])
    place = (info.get("region") or "").strip()
    return (name in {expected, expected + "토", expected + "일"}
            and info["startDate"][:10] == race["raceDate"]
            and 2 <= len(place) <= 100 and place not in {"미정", "추후 공지", "준비 중"}
            and ("location" in race.get("missing", ()) or venue(place) == venue(race.get("location") or "")))


def collect(page, race, visit, read_public, download, state, cache, classify):
    key = event_id(race["officialUrl"])
    if event_id(page.url) != key:
        return {}
    try:
        page.locator("h1").filter(has_text="마라톤").first.wait_for(state="attached", timeout=3500)
    except Error:
        if not page.get_by_role("button", name="대회안내", exact=True).count():
            return {}
    links = {urlsplit(item["href"]).path.split(key + "/")[-1]: item["href"]
             for item in expanded_links(page) if event_id(item["href"]) == key}
    endpoint = "https://user-api.mara1080.com/api/v1/public/event/" + key
    event = json.loads(read_public(endpoint, headers={}, limit=262144).content)
    info = event["eventInfo"]
    if (info["id"] != key or event_id(info["eventsPageUrl"]) != key or info["eventType"] != "KMA"
            or info["visibleStatus"] != "OPEN" or not matches(race, info)):
        state["report"].update(dict.fromkeys(race["missing"], "IDENTITY_MISMATCH"))
        return {}
    if "guide/overview" not in links:
        state["report"].update(dict.fromkeys(race["missing"], "MENU_DISCOVERY_FAILED"))
        return {}
    pages = {}
    for route in ("guide/overview", "guide/course", "merchandise"):
        if url := links.get(route):
            visit(page, url, race["slug"])
            if event_id(page.url) == key:
                pages[route] = page.url
                if route == "guide/overview":
                    poster = page.locator('img[alt*="대회 개요"]').first
                    src = poster.evaluate("img=>img.currentSrc||img.src", timeout=3500)
                    asset = download(src, page.url)
                    if asset:
                        size = poster.evaluate("img=>img.naturalWidth*img.naturalHeight")
                        if not size:
                            poster.evaluate("img=>img.decode()", timeout=5000)
                            size = poster.evaluate("img=>img.naturalWidth*img.naturalHeight")
                        preview = poster.screenshot(timeout=7000, animations="disabled") if size > 64000000 else asset[1]
                        guide = guides.read(preview, cache)
                        if ((guide.date and guide.date != race["raceDate"])
                                or (guide.venue and venue(guide.venue) != venue(info["region"]))):
                            state["report"].update(dict.fromkeys(race["missing"], "IDENTITY_MISMATCH"))
                            return {}
                        if ("location" in race["missing"] and info["region"] != race.get("location")
                                and guide.venue and guide.date == race["raceDate"]):
                            state["payload"]["location"] = info["region"]
                        courses = guides.prices(guide, event["eventCategories"])
                        guides.add_details(state["payload"], guide, courses, race["missing"])
                else:
                    field, alt = (("course_images", "대회 코스") if route == "guide/course"
                                  else ("giveaway_images", "대회 기념품"))
                    if field in race["missing"]:
                        try:
                            target = page.locator(f'img[alt*="{alt}"]').first
                            target.evaluate("i=>i.decode()", timeout=5000)
                        except Error:
                            continue
                        classify(page, race, {field}, state, cache)
    if "guide/overview" in pages:
        payload = state["payload"]
        if (venue(info["region"]) != venue(race.get("location") or "") and not payload.get("location")):
            state["report"].update(dict.fromkeys(race["missing"], "VENUE_MISMATCH"))
            return {}
        payload.update(identity=race["identity"], detailUrl=pages["guide/overview"])
        data = json.loads(read_public(endpoint + "/must-read-notice-list?size=20", headers={}, limit=262144).content)
        headers = sorted(data["eventNoticeHeaderList"], key=lambda h: h["createdAt"], reverse=True)
        checked = 0
        for header in headers:
            title = header["noticeTitle"]
            if (not notices.CHANGE.search(title) or re.search("임박|배송|발송|마감\\s*예정", title)
                    or not re.fullmatch(r"[a-f0-9-]{36}", header["noticeId"])):
                continue
            url = info["eventsPageUrl"].rstrip("/") + "/notices/notice/" + header["noticeId"]
            visit(page, url, race["slug"])
            checked += 1
            if event_id(page.url) == key:
                try:
                    page.get_by_text(title, exact=True).first.wait_for(state="attached", timeout=2300)
                    notices.observe(payload, title, page.inner_text("body"), page.url, header["createdAt"])
                    pages[header["noticeId"]] = page.url
                except Error:
                    pass
            if checked >= 5:
                break
        if info["eventStatus"] == "OPEN" and "noticeUrl" not in payload:
            payload.update(registrationState="open", notice="전마협 공식 접수 상태 OPEN")
        payload["sources"] = [endpoint, *pages.values()]
    return pages
