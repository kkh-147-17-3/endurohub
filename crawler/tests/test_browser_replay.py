"""The registered URL is the only starting point, including when a different browser is required."""
import re
from pathlib import Path
from urllib.parse import urljoin

import pytest
import requests
from bs4 import BeautifulSoup

from crawler.tests.browser_replay import BrowserReplay, CAPTURE, CASES, verify_capture
from crawler.tests.identity_replay import DocumentLinks, replay_browser


@pytest.fixture(scope="module")
def archive():
    with replay_browser("resources-browser.zip") as bundle:
        yield bundle


@pytest.fixture
def session(archive):
    return BrowserReplay(*archive)


def replay(session, number, **changes):
    row = CASES[str(number)]
    data, files = session.crawl(number, fields=row["missing"], **changes)
    assert session.pages[0] == requests.Request("GET", row["officialUrl"]).prepare().url
    assert not session.missing and not session.undiscovered and not session.errors
    print(number, len(session.pages), len(set(session.image_requests)), session.calls)
    return data, files


@pytest.mark.parametrize("number", CASES)
def test_registered_browser_capture(archive, pytestconfig, number):
    session = BrowserReplay(*archive, live=pytestconfig.getoption("--live-ai"))
    data, files = session.crawl(number, fields=CASES[number]["missing"])
    verify_capture(session, number, data, files)


def test_existing_image_lock_applies_to_the_recovered_page(session):
    data, files = replay(session, 716, lockedFields=["distances", "giveaway_image_uploads"])
    assert data["detailUrl"] in session.pages and session.retries == 1
    assert "distances" not in data and "giveaway" not in files
    assert len(files["course"]) == 3


@pytest.mark.parametrize("short_title", [False, True])
def test_other_event_souvenir_detail_alone_is_insufficient(session, monkeypatch, short_title):
    # Remove the two independent cards from the copy, keeping the original menu and gift page.
    home = CASES["716"]["officialUrl"].replace("http:", "https:") + "/"
    detail = urljoin(home, "/awarding/souvenir.asp")
    root_hash, detail_hash = (session.ordinary[u]["sha256"] for u in (home, detail))
    read = session.read
    doc = BeautifulSoup(read(root_hash).decode(), "html.parser")
    for anchor in doc.select('a[href="/awarding/souvenir.asp"]'):
        if anchor.find("img") and ("티셔츠" in anchor.text or "메달" in anchor.text):
            anchor.decompose()

    def without_cards(digest):
        if digest == root_hash:
            return doc.encode()
        body = read(digest)
        if short_title and digest == detail_hash:
            return body.replace("청춘 릴레이 마라톤".encode(), "청춘 릴레이".encode())
        return body

    monkeypatch.setattr(session, "read", without_cards)
    data, files = replay(session, 716)
    assert data["detailUrl"] == home and detail in session.pages and detail in session.links
    assert not files.get("giveaway")
    assert not any("/board/upload" in url for url in session.assets)


@pytest.mark.parametrize("headers", [{"Retry-After": "3600"}, {"WWW-Authenticate": "Basic"}])
def test_no_further_request_after_origin_requires_a_wait_or_authentication(session, headers):
    root = CASES["624"]["officialUrl"] + "/"
    session.documents[root] = {**session.documents[root], "headers": headers}
    assert replay(session, 624) == ({}, {})
    assert session.pages == [root] and session.retries == 0
    assert set(session.race["_report"].values()) == {"PAGE_LOAD_FAILED"}


def test_short_denial_containing_a_sign_in_form_is_never_retried(session, monkeypatch):
    root = CASES["624"]["officialUrl"] + "/"
    denied = session.documents[root]["sha256"]
    read = session.read
    monkeypatch.setattr(session, "read", lambda key: (
        b'Forbidden<form><input type="password"></form>' if key == denied else read(key)
    ))
    assert replay(session, 624) == ({}, {})
    assert session.pages == [root] and session.retries == 0 and not session.calls


def test_enduring_denial_never_becomes_evidence_or_starts_another_retry(session):
    secure = CASES["624"]["officialUrl"].replace("http:", "https:") + "/"
    # Even a copy of the real cancellation notice under a failed status is not proof.
    session.ordinary[secure] = {**session.ordinary[secure], "status": 403}
    assert replay(session, 624) == ({}, {})
    assert session.retries == 1 and session.pages[1:] == [secure, secure]
    assert all(step["status"] == 403 and "evidence" not in step for step in session.race["_trace"])
    assert not session.calls and not session.assets
    assert set(session.race["_report"].values()) == {"PAGE_LOAD_FAILED"}


def test_disabled_automatic_update_never_opens_an_organizer_or_a_retry(session):
    assert session.crawl(624, fields=CASES["624"]["missing"], autoUpdateEnabled=False) == ({}, {})
    assert not session.pages and not session.retries and not session.calls


def test_every_capture_is_intact_and_reachable_from_a_registered_url(session):
    reached = {requests.Request("GET", r["officialUrl"]).prepare().url for r in CASES.values()}
    visited = set()
    documents = session.ordinary
    for url, record in CAPTURE["denied"].items():
        assert record["status"] == 403
        assert BeautifulSoup(session.read(record["sha256"]), "html.parser").get_text(strip=True) == "Forbidden"
        if url in reached:
            reached.add(url.replace("http://", "https://"))
    assert set(CAPTURE["denied"]) <= reached
    while unseen := (reached & documents.keys()) - visited:
        for url in unseen:
            visited.add(url)
            item = documents[url]
            if "redirect" in item:
                reached.add(urljoin(url, item["redirect"]))
                continue
            html = session.read(item["sha256"]).decode()
            DocumentLinks(url, reached).feed(html)
            doc = BeautifulSoup(html, "html.parser")
            assert not doc.select("form, input, script, iframe, object, [onclick], [onload]")
            assert not re.search(r"mailto:|tel:|[\w.+-]+@[\w.-]+\.\w+", html, re.I)
            assert not re.search(r"(?<!\d)(?:01[016789]|0[2-6]\d?)[.) -]*\d{3,4}[. -]\d{4}(?!\d)", doc.get_text())
    assert visited == set(documents)
    for image in session.images.values():
        content = session.read(image["sha256"])
        if image["mime"].startswith("image/svg+xml"):
            assert image["noLength"] and b":target" in content
            assert not re.search(rb'<script|<foreignObject|<!ENTITY|\bonload=|href="(?!#)', content, re.I)
    referenced = {obj["sha256"] for group in ("pages", "denied", "images")
                  for obj in CAPTURE[group].values() if "sha256" in obj}
    added = {key for key, archive in session.files.items() if Path(archive.filename).name == "resources-browser.zip"}
    assert added and added <= referenced
