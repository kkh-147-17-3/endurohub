"""Offline Chromium replay of the Dec 24 organizer cohort, with optional live model inference."""
import base64
import hashlib
import json
import zipfile
from contextlib import ExitStack, contextmanager
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urldefrag, urljoin, urlsplit

from playwright.sync_api import Error, sync_playwright

from crawler import enrich, extraction_api, guides
from crawler.models import EnrichExtraction
from crawler.public_assets import Asset

FIXTURES = Path(__file__).parent / "fixtures" / "identity"
RACES = json.loads((FIXTURES / "races.json").read_text(encoding="utf8"))["races"]
SOURCES = json.loads((FIXTURES / "sources.json").read_text(encoding="utf8"))
PAGES = SOURCES["pages"]
IMAGES = SOURCES["images"]
READINGS = json.loads((FIXTURES / "readings.json").read_text(encoding="utf8"))
IMAGE_REVIEWS = json.loads((FIXTURES / "image_reviews.json").read_text(encoding="utf8"))


@contextmanager
def replay_browser(*extra_archives):
    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except Error as exc:
            if "Executable doesn't exist" not in str(exc):
                raise
            browser = pw.chromium.launch(channel="chrome")
        with browser, ExitStack() as stack:
            files = {}
            for name in [*SOURCES.get("archives", ["resources.zip"]), *extra_archives]:
                archive = stack.enter_context(zipfile.ZipFile(FIXTURES / name))
                files.update(dict.fromkeys(archive.namelist(), archive))
            yield browser, files


class DocumentLinks(HTMLParser):
    """Track HTML-initiated navigation and notice links outside the ranked menu."""
    def __init__(self, url, found):
        super().__init__()
        self.base, self.found = url, found

    def handle_starttag(self, tag, attrs):
        if tag not in {"a", "area", "base", "iframe", "frame"}:
            return
        value = dict(attrs).get("src" if tag in {"iframe", "frame"} else "href")
        if not value:
            return
        target = urldefrag(urljoin(self.base, value)).url
        if tag == "base":
            self.base = target
        else:
            self.found.add(target)


def fulfill(cdp, event, status, headers, body):
    cdp.send("Fetch.fulfillRequest", {
        "requestId": event["requestId"], "responseCode": status,
        "responseHeaders": [{"name": k, "value": v} for k, v in headers.items()],
        "body": base64.b64encode(body).decode("ascii"),
    })


class Replay:
    def __init__(self, browser, files, live=False, *, sources=SOURCES, races=RACES):
        self.browser, self.files, self.live = browser, files, live
        self.documents, self.images = sources["pages"], sources["images"]
        self.races = races
        self.pages = []
        self.assets = []
        self.browser_only = []
        self.missing = []
        self.declared = set()
        self.undiscovered = []
        self.calls = []
        self.errors = []
        self.links = set()
        self.searches = []

    def read(self, digest):
        data = self.files[digest].read(digest)
        assert hashlib.sha256(data).hexdigest() == digest
        return data

    def asset(self, url, **kwargs):
        url = urldefrag(url).url
        self.assets.append(url)
        if url not in self.images:
            self.missing.append(url)
            raise ValueError("Uncaptured image")
        image = self.images[url]
        if urlsplit(url).port not in (None, 80, 443) or image.get("browserOnly"):
            self.browser_only.append(url)
            raise ValueError("Unavailable to the standalone image downloader")
        return Asset(self.read(image["sha256"]), {"Content-Type": image["mime"]})

    def image_review(self, raw):
        return IMAGE_REVIEWS.get(hashlib.sha256(raw).hexdigest())

    def serve(self, event):
        url = urldefrag(event["request"]["url"]).url
        fulfill(self.cdp, event, *self.response(url, event["resourceType"]))

    def response(self, url, kind):
        status, headers, body = 204, {}, b""
        if kind == "Document":
            # A deep-link 404 permits a single same-origin / request. Its menu must be discovered anew.
            home = (len(self.pages) == 1 and self.documents[self.pages[0]]["status"] == 404
                    and url == urljoin(self.pages[0], "/"))
            if self.pages and not home and url not in self.declared and url not in self.links:
                self.undiscovered.append(url)
            self.pages.append(url)
            doc = self.documents.get(url)
            if not doc:
                self.missing.append(url)
                status = 404
            elif "redirect" in doc:
                status, headers = doc["status"], {"Location": doc["redirect"]}
                self.declared.add(doc["redirect"])
            else:
                status = doc["status"]
                headers.update(doc.get("headers", {}))
                headers["Content-Type"] = "text/html; charset=utf-8"
                headers["Content-Security-Policy"] = (
                    "default-src 'none'; frame-src 'self'; style-src 'unsafe-inline'; form-action 'none'; "
                    "img-src data: " + " ".join(self.origins)
                )
                body = self.read(doc["sha256"])
                DocumentLinks(url, self.declared).feed(body.decode("utf8"))
        elif kind == "Image" and url in self.images:
            item = self.images[url]
            status = item["status"]
            headers["Content-Type"] = item["mime"]
            body = self.read(item["sha256"])
            if not item.get("noLength"):
                headers["Content-Length"] = str(len(body))
        return status, headers, body

    def prepare(self, page):
        self.cdp = page.context.new_cdp_session(page)
        self.cdp.on("Fetch.requestPaused", self.serve)
        self.cdp.send("Fetch.enable", {})

    def crawl(self, number, fields=("schedule",), **changes):
        row = self.races[str(number)]
        race = {**row, "identity": str(number), "missing": list(fields), **changes}
        assert race["officialUrl"] == row["officialUrl"]
        self.race = race
        self.origins = sorted({urlsplit(u).scheme + "://" + urlsplit(u).netloc for u in self.images})
        with ExitStack() as stack:
            ctx = stack.enter_context(self.browser.new_context(offline=True, service_workers="block"))
            if urlsplit(row["officialUrl"]).hostname == "runable.me":
                # Replay the result of a GET search only when the crawler submits the original query.
                results = {q: self.read(h).decode() for q, h in SOURCES["search"].items()}
                ctx.expose_function("recordQuery", self.searches.append)
                ctx.add_init_script("""document.addEventListener('submit', event => {
                    event.preventDefault();
                    if (!event.target.matches('form#search')) return;
                    const query = event.target.querySelector('input').value;
                    window.recordQuery(query);
                    const html = (%s)[query];
                    if (html) event.target.insertAdjacentHTML('afterend', html);
                })""" % json.dumps(results))
            page = ctx.new_page()
            self.prepare(page)
            stack.enter_context(patch.object(page, "wait_for_timeout"))
            stack.enter_context(patch.object(enrich, "read_public", side_effect=self.asset))
            blocked = stack.enter_context(patch("requests.sessions.Session.request", side_effect=AssertionError))
            discover = enrich._candidate_links

            def track(*args, **kwargs):
                links = discover(*args, **kwargs)
                self.links.update(urldefrag(u).url for u in links)
                return links

            stack.enter_context(patch.object(enrich, "_candidate_links", side_effect=track))
            extract = extraction_api._extract
            if not self.live:
                # Map reviews by original bytes, not by a version-dependent JPEG encoder.
                previews = {}
                preview = extraction_api._review_preview

                def track_preview(raw):
                    data = preview(raw)
                    if item := self.image_review(raw):
                        previews[hashlib.sha256(data).digest()] = item
                    return data

                stack.enter_context(patch.object(extraction_api, "_review_preview", side_effect=track_preview))
                read_note = guides.notice_text

                def recorded_notice(data, cache):
                    record = READINGS.get(hashlib.sha256(data).hexdigest(), {})
                    if "text" in record:
                        self.calls.append("NoticeText")
                        return record["text"]
                    return read_note(data, cache)

                stack.enter_context(patch.object(guides, "notice_text", side_effect=recorded_notice))
                read_guide = guides.read
                read_set = guides.timetable

                def recorded_set(images, cache):
                    key = ",".join(hashlib.sha256(b).hexdigest() for b in images)
                    if key in READINGS:
                        self.calls.append("PosterSet")
                        return guides.PosterSet.model_validate(READINGS[key])
                    return read_set(images, cache)

                stack.enter_context(patch.object(guides, "timetable", side_effect=recorded_set))

                def recorded(data, cache):
                    record = READINGS.get(hashlib.sha256(data).hexdigest())
                    if record is not None and "text" not in record:
                        self.calls.append("Guide")
                        return guides.Guide.model_validate(record)
                    return read_guide(data, cache)

                stack.enter_context(patch.object(guides, "read", side_effect=recorded))

            def model(prompt, schema, image=None):
                self.calls.append(schema.__name__)
                if self.live:
                    try:
                        return extract(prompt, schema, image)
                    except Exception as exc:
                        self.errors.append((schema.__name__, type(exc).__name__))
                        raise
                if schema is EnrichExtraction:
                    return EnrichExtraction()
                if schema is guides.NoticeText:
                    return schema(text=None)
                if schema is guides.Guide:
                    return guides.Guide(title=None, date=None, venue=None, start=None, gathering=None, entries=[])
                if schema is extraction_api._RaceImage:
                    if item := previews.get(hashlib.sha256(image).digest()):
                        return schema.model_validate(item)
                    return schema(kind="other", has_map=False, has_route=False, edition_year=None, is_bib=False)
                return schema(value=None)

            stack.enter_context(patch.object(extraction_api, "_extract", side_effect=model))
            result = enrich.enrich_race(page, race, {})
            blocked.assert_not_called()
            assert not self.errors
            return result
