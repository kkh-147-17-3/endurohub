"""Read-only organizer navigation. Do not operate registration controls."""
import re
from urllib.parse import urlsplit

from playwright.sync_api import Error, Page


def event_id(url):
    p = urlsplit(url)
    if p.hostname and p.hostname.removeprefix("www.") == "mara1080.com":
        match = re.match(r"^/event/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(?:/|$)", p.path)
        return match[1] if match else None


def expanded_links(page: Page):
    if not isinstance(page, Page):
        return []
    budget = getattr(page, "_race_budget", {"actions":0})
    links = {}
    def collect():
        for item in page.eval_on_selector_all("a[href]", """links=>links.map(a=>({
             text:a.innerText.trim().slice(0,60),href:a.href}))"""):
            links[item["href"]] = item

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
