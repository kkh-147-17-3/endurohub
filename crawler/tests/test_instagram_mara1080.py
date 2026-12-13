"""Public, synthetic KMA responses. No network or live credentials."""

import json
import unittest
from unittest.mock import MagicMock, call

from crawler.instagram_mara1080 import is_official_poster, read_event


ID = "3dfc6737-6633-40a0-bffb-0d07c69d638a"
URL = "https://mara1080.com/event/" + ID
API = "https://user-api.mara1080.com/api/v1/public/event/" + ID
POSTER = ("https://cdn.mara1080.com/IMAGE/EVENT/58692cb1-01e5-4113-845d-66614406c1fd_"
          "%EB%8C%80%ED%9A%8C%EC%9A%94%EA%B0%95.jpg")
INFO = {
    "id": ID, "eventsPageUrl": URL, "nameKr": "2027 월드런 마라톤 페스타", "region": "금산 인삼 엑스포 광장",
    "eventType": "KMA", "visibleStatus": "OPEN", "eventStatus": "OPEN",
    "startDate": "2027-04-10T06:00:00", "registDeadline": "2027-03-31T06:00:00",
    "paymentDeadline": "2027-03-29T06:00:00", "host": "없음", "organizer": "없음",
}


def response(data, *, status=200, mime="application/json; charset=utf-8"):
    reply = MagicMock()
    reply.__enter__.return_value = reply
    reply.status_code = status
    reply.headers = {"Content-Type": mime}
    body = data if isinstance(data, bytes) else json.dumps(data).encode()
    reply.iter_content.return_value = [body[:20], body[20:]]
    return reply


class KmaEventTests(unittest.TestCase):
    def test_reads_only_public_event_and_pinned_guide(self):
        session = MagicMock()
        session.get.side_effect = [
            response({"eventInfo": INFO, "distances": ["10km", "Half"],
                      "eventCategories": [{"name": "기념품", "amount": 149000}]}),
            response([{"imageUrl": POSTER, "mediaType": "IMAGE"}]),
        ]
        page = read_event(URL, session)
        self.assertEqual(session.get.call_args_list, [
            call(endpoint, stream=True, timeout=(5, 15), allow_redirects=False)
            for endpoint in (API, API + "/event-outline-images")
        ])
        self.assertEqual((page.url, page.title, page.event_date), (URL, INFO["nameKr"], "2027-04-10"))
        self.assertEqual((page.registration_start, page.registration_end, page.status), (None, "2027-03-31", "open"))
        self.assertEqual(page.location, INFO["region"])
        self.assertEqual(page.image_urls, (POSTER,))
        self.assertEqual(page.evidence_urls, (API, URL + "/guide/overview"))
        self.assertIn("10km, Half", page.text)
        self.assertNotIn("149000", page.text)
        self.assertNotIn("누구나", page.text)

    def test_rejects_noncanonical_routes_before_get(self):
        session = MagicMock()
        for target in (URL + "/apply", URL + "?token=secret", URL + "#fragment", URL + "/../other",
                       URL.replace("https:", "http:"), URL.replace("mara1080", "evil.mara1080"),
                       API, POSTER, URL[:-1], URL.upper()):
            with self.subTest(target=target):
                self.assertIsNone(read_event(target, session))
        session.get.assert_not_called()

    def test_rejects_unrelated_hidden_or_invalid_events(self):
        session = MagicMock()
        samples = (
            {"id": "different"}, {"eventType": "OTHER"}, {"visibleStatus": "CLOSED"},
            {"eventsPageUrl": "https://untrusted.example/"}, {"nameKr": "해외 훈련"},
            {"region": "금산\nhttps://untrusted.example"}, {"startDate": "2027-02-31T09:00:00"},
            {"registDeadline": "2027-04-11T09:00:00"}, {"startDate": None},
        )
        for bad in samples:
            with self.subTest(bad=bad):
                session.get.return_value = response({"eventInfo": {**INFO, **bad}})
                self.assertIsNone(read_event(URL, session))
        self.assertEqual(session.get.call_count, len(samples))

    def test_fails_closed_on_redirect_wrong_mime_and_bad_payload(self):
        session = MagicMock()
        for reply in (response({}, status=302), response({}, mime="text/html"), response(b"not json"),
                      response(b" " * 270000), response([]), response(None)):
            session.get.return_value = reply
            self.assertIsNone(read_event(URL, session))

    def test_never_trusts_other_cdn_files_or_replaced_guide(self):
        self.assertTrue(is_official_poster(POSTER))
        for url in (POSTER + "?secret=value", POSTER.replace("cdn.", "a."), POSTER[:-6] + "x.jpg"):
            with self.subTest(url=url):
                session = MagicMock()
                session.get.side_effect = [response({"eventInfo": INFO}), response([{"imageUrl": url, "mediaType": "IMAGE"}])]
                self.assertFalse(is_official_poster(url))
                self.assertIsNone(read_event(URL, session))
                self.assertEqual(session.get.call_count, 2)
