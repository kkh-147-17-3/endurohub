"""Read-only organizer navigation. Do not operate registration controls."""
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error, Page


def event_id(url):
    p = urlsplit(url)
    if p.hostname and p.hostname.removeprefix("www.") == "mara1080.com":
        match = re.match(r"^/event/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?:/|$)", p.path)
        return match[1] if match else None


def search_calendar(page: Page, race: dict) -> None:
    """The public calendar is an SPA. Never type into application or account forms."""
    parts = urlsplit(page.url)
    if parts.hostname not in ("runable.me", "www.runable.me") or parts.path.rstrip("/") != "/race":
        return
    query = re.sub(r"^(?:20\d\d년?\s*|제\s*\d+\s*회\s*)+|(?:마라톤|트레일런)(?:대회)?$", "", race["title"]).strip()
    if not 2 <= len(query) <= 50:
        return
    field = page.locator('form#search input[placeholder*="대회명"]')
    try:
        field.wait_for(state="visible", timeout=2500)
        if not field.evaluate("e=>e.form.method==='get' && new URL(e.form.action).origin===location.origin"):
            return
        field.fill(query, timeout=1800)
        field.press("Enter", timeout=1800)
        page.locator('a[href*="/comp/"]').filter(has_text=query).first.wait_for(state="attached", timeout=5000)
    except Error:
        return


def calendar_candidate(url: str, race: dict) -> str | None:
    """A prior link may be retried after the public search. It is never proof of identity."""
    if (not re.fullmatch(r"https?://(?:www\.)?runable\.me/?", race.get("officialUrl") or "")
            or not re.fullmatch(r"https://(?:www\.)?runable\.me/race/?", url)):
        return None
    candidate = race.get("calendarDetail")
    if isinstance(candidate, str) and re.fullmatch(r"https://(?:www\.)?runable\.me/comp/[0-9]+", candidate):
        return candidate
    return None


def series_links(links, title):
    """Keep the matching nested menu on multi-event sites, never sibling races.

    Translations here only select which menu to follow. They cannot authenticate
    a race. The guide still has to establish the name, date and location.
    """
    def words(s):
        s = re.sub(r"[\W_]", "", s.casefold())
        for key, value in (("장수", "jangsu"), ("쿨밸리", "coolvalley"), ("나이트", "night"),
                           ("트레일", "trail"), ("레이스", "race")):
            s = s.replace(key, value)
        return s

    wanted = words(title)
    matches = set()
    for item in links:
        for section in item.get("sections", []):
            if words(section) in {"race", "races", "trail", "marathon", "마라톤"}:
                continue
            if not re.search(r"trail|race|트레일|마라톤|\|\s*[A-Z]{2,}", section, re.I):
                continue
            if any(len(words(part)) >= 3 and words(part) in wanted for part in section.split("|")):
                matches.add(section)
    if not matches:
        return links
    return [item for item in links if matches.intersection(item.get("sections", []))]


def expanded_links(page: Page):
    if not isinstance(page, Page):
        return []
    budget = getattr(page, "_race_budget", {"actions":0})
    links = {}
    def collect():
        for item in page.eval_on_selector_all("a[href]", """links=>links.map(a=>({
             text:a.innerText.trim().slice(0,60),href:a.href}))"""):
            links[(item["href"], item["text"])] = item

    collect()
    # Only disclosures / navigation. Never participate in, or submit, forms.
    for label in ["닫기", "닫기", "메뉴 열기", "대회안내", "대회정보", "기념품", "게시판"]:
        if budget["actions"] >= 30:
            break
        buttons = page.get_by_role("button", name=label, exact=True)
        if not buttons.count():
            continue
        btn = buttons.first
        try:
            if not btn.is_visible() or btn.evaluate("b => !!b.form || !!b.closest('form')"):
                continue
            budget["actions"] += 1
            if label == "닫기":
                if not page.get_by_text("오늘 하루 보지 않음", exact=True).count():
                    continue
                btn.evaluate("b => b.click()")
            elif btn.get_attribute("aria-expanded") is not None:
                if btn.get_attribute("aria-expanded") == "false":
                    btn.evaluate("b => b.click()")
                btn.evaluate("b=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(()=>resolve(true))))")
        except Error:
            pass
        collect()
    # Some desktop menus create their anchors only on pointer entry. Never
    # click the parent or interact with application controls to expose them.
    menus = page.locator("header, nav, [role=navigation]").get_by_text(
        re.compile(r"^대회\s*(?:안내|정보)$"))
    for item in menus.all()[:3]:
        if budget["actions"] >= 30:
            break
        try:
            if (not item.is_visible() or item.evaluate(
                    "e=>!!e.closest('form,button,input,select,textarea') || !e.closest('li,[role=menuitem]')")):
                continue
            budget["actions"] += 1
            item.hover(timeout=2400)
            collect()
        except Error:
            continue
    tabs = page.get_by_role("tab", name=re.compile(
        r"^(대회\s*(?:안내|개요|요강|정보)|참가\s*(?:안내|비|부문)|코스\s*(?:도|안내)|기념품(?:\s*안내)?)$"))
    for tab in tabs.all()[:8]:
        try:
            if tab.evaluate("b=>!!b.closest('form') || b.tagName==='A'"):
                continue
            if budget["actions"] >= 30:
                break
            budget["actions"] += 1
            tab.click(timeout=600)
            collect()
        except Error:
            continue
    return list(links.values())
