from datetime import datetime, timezone
import unittest
from unittest.mock import MagicMock, patch

import requests

from crawler.instagram_client import InstagramAuthError, InstagramClient, InstagramError


_CDN_IMAGE = "https://scontent-seoul.cdninstagram.com/poster.jpg?sig=temporary"
_NOW = datetime(2026, 12, 3, tzinfo=timezone.utc)


def _response(data, status=200):
    response = MagicMock(status_code=status)
    response.json.return_value = data
    return response


def _page(entries, cursor=None, **account):
    media = {"data": entries}
    if cursor:
        media["paging"] = {
            "cursors": {"after": cursor},
            "next": "https://untrusted.example/?access_token=token-in-url",
        }
    return _response({"business_discovery": {"media": media, **account}})


def _post(post_id, timestamp, **changes):
    return {
        "id": post_id,
        "caption": "동호인 참가자 모집",
        "permalink": f"https://www.instagram.com/p/{post_id}/?igsh=tracking",
        "timestamp": timestamp,
        "media_type": "IMAGE",
        "media_url": _CDN_IMAGE,
        **changes,
    }


class InstagramClientTests(unittest.TestCase):
    def setUp(self):
        self.client = InstagramClient("my-private-token", "123456789")

    def test_reads_nested_media_by_cursor_with_bearer_header(self):
        older = _post("100", "2026-12-01T12:00:00+0000")
        valid = _post("101", "2026-12-04T12:00:00Z")
        newer = _post("102", "2026-12-05T12:00:00+0000", media_type="CAROUSEL_ALBUM", children={"data": [
            {"media_type": "JPEG", "media_url": "https://scontent.cdninstagram.com/invalid.jpg"},
            {"media_type": "IMAGE", "media_url": "https://scontent.cdninstagram.com/child.jpg"},
            {"media_type": "VIDEO", "media_url": "https://scontent.cdninstagram.com/video.mp4"},
        ]})
        site = "https://www.hugrun.kr/?utm_source=profile"
        pages = [_page([older, valid], "after123", website=site), _page([newer, valid])]
        with patch.object(self.client._session, "get", side_effect=pages) as get:
            posts = self.client.fetch_posts("Race_Organizer", since=_NOW, limit=2)

        self.assertEqual([post.id for post in posts], ["102", "101"])
        self.assertEqual(posts[0].username, "race_organizer")
        self.assertEqual([post.website for post in posts], [site, site])
        self.assertNotIn(site, repr(posts))
        self.assertTrue(get.call_args_list[0].kwargs["params"]["fields"].endswith("},website}"))
        self.assertNotIn("website", get.call_args_list[1].kwargs["params"]["fields"])
        self.assertEqual(posts[0].caption, "동호인 참가자 모집")
        self.assertEqual(posts[0].permalink, "https://www.instagram.com/p/102/")
        self.assertEqual(posts[0].timestamp, datetime(2026, 12, 5, 12, tzinfo=timezone.utc))
        self.assertEqual(posts[0].image_urls, (_CDN_IMAGE, "https://scontent.cdninstagram.com/child.jpg"))
        for call in get.call_args_list:
            self.assertEqual(call.args[0], "https://graph.facebook.com/v27.0/123456789")
            self.assertEqual(call.kwargs["headers"], {"Authorization": "Bearer my-private-token"})
            self.assertNotIn("access_token", call.kwargs["params"])
            self.assertFalse(call.kwargs["allow_redirects"])
        self.assertEqual(get.call_count, 2)
        self.assertIn("business_discovery.username(race_organizer){media.limit(2){", get.call_args_list[0].kwargs["params"]["fields"])
        self.assertIn("media.limit(2).after(after123){", get.call_args.kwargs["params"]["fields"])

    def test_missing_or_invalid_website_preserves_post(self):
        item = _post("1", "2026-12-04T12:00:00Z", caption="프로필 링크")
        for value in (None, "", 1, ["example.com"], {}, "not a website", "file:///etc/passwd",
                      "https://[", "https://bad.example:invalid", "https://user@example.com",
                      "https://example.com/path\nhttps://other.example"):
            with self.subTest(value=value), patch.object(self.client._session, "get",
                                                       return_value=_page([item], website=value)) as get:
                post, = self.client.fetch_posts("race", _NOW)
                self.assertIsNone(post.website)
                self.assertEqual(post.caption, "프로필 링크")
                get.assert_called_once()
        with patch.object(self.client._session, "get", return_value=_page([item], website=" www.hugrun.kr ")):
            self.assertEqual(self.client.fetch_posts("race", _NOW)[0].website, "www.hugrun.kr")

    def test_unsupported_website_field_retries_media_without_losing_pagination(self):
        unavailable = _response({"error": {"code": 100, "message": "nonexisting field (website)"}}, 400)
        item = _post("1", "2026-12-04T12:00:00Z")
        pages = [unavailable, _page([item], "nextPage"), _page([dict(item, id="2")])]
        with patch.object(self.client._session, "get", side_effect=pages) as get:
            posts = self.client.fetch_posts("race", _NOW, limit=2)
        self.assertEqual(len(posts), 2)
        self.assertTrue(all(p.website is None for p in posts))
        queries = [call.kwargs["params"]["fields"] for call in get.call_args_list]
        self.assertEqual(queries[1], queries[0].replace(",website", ""))
        self.assertNotIn("website", queries[2])
        self.assertIn(".after(nextPage)", queries[2])

    def test_no_fallback_on_auth_or_unrelated_error_and_no_leaked_urls(self):
        for code, reason in ((190, "website"), (100, "invalid username"), (4, "website")):
            message = f"{reason} https://private.example/?token=my-private-token"
            response = _response({"error": {"code": code, "message": message}}, 400)
            with self.subTest(code=code), patch.object(self.client._session, "get", return_value=response) as get:
                with self.assertRaises(InstagramAuthError if code == 190 else InstagramError) as error:
                    self.client.fetch_posts("race", _NOW)
                self.assertNotIn("private", str(error.exception))
                get.assert_called_once()

    def test_rejects_invalid_request_values_without_network_call(self):
        with patch.object(self.client._session, "get") as get:
            for username in ("someone}{media", "@user", "user/?", "", "a" * 31):
                with self.subTest(username=username), self.assertRaises(ValueError):
                    self.client.fetch_posts(username, since=_NOW)
            with self.assertRaises(ValueError):
                self.client.fetch_posts("organizer", since=datetime(2026, 12, 3))
            with self.assertRaises(ValueError):
                self.client.fetch_posts("organizer", since=_NOW, limit=0)
            get.assert_not_called()

    def test_invalid_posts_and_repeated_cursor_are_tolerated(self):
        entries = [
            _post("1", "invalid time"),
            _post("2", "2026-12-04T12:00:00"),
            _post("3", "2026-12-04T12:00:00Z", permalink="https://instagram.com.evil.example/p/3/"),
            _post("4", "2026-12-04T12:00:00Z", media_url="https://evil.example/poster.jpg"),
        ]
        with patch.object(self.client._session, "get", return_value=_page(entries, "repeated")) as get:
            posts = self.client.fetch_posts("organizer", _NOW)
        self.assertEqual(get.call_count, 2)
        self.assertEqual([post.id for post in posts], ["4"])
        self.assertEqual(posts[0].image_urls, ())

    def test_graph_error_never_exposes_credentials_or_response_text(self):
        response = _response({"error": {"code": 190, "message": "sensitive URL token=my-private-token"}}, 400)
        with patch.object(self.client._session, "get", return_value=response), self.assertRaises(InstagramAuthError) as error:
            self.client.fetch_posts("organizer", _NOW)
        self.assertIn("HTTP 400, Meta 코드 190", str(error.exception))
        self.assertNotIn("my-private-token", str(error.exception))
        with patch.object(self.client._session, "get", side_effect=requests.ConnectionError("secret")), self.assertRaises(InstagramError) as error:
            self.client.fetch_posts("organizer", _NOW)
        self.assertNotIn("secret", str(error.exception))

    def test_reads_cdn_image_without_graph_auth_or_redirects(self):
        with patch.object(self.client._session, "get") as get:
            response = get.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {"Content-Type": "image/jpeg; charset=utf-8"}
            response.iter_content.return_value = iter([b"file", b"bytes"])
            self.assertEqual(self.client.fetch_image(_CDN_IMAGE), b"filebytes")

        kwargs = get.call_args.kwargs
        self.assertNotIn("headers", kwargs)
        self.assertFalse(kwargs["allow_redirects"])
        self.assertTrue(kwargs["stream"])

    def test_rejects_non_meta_cdn_and_size_without_following_redirect(self):
        with patch.object(self.client._session, "get") as get:
            for url in ("http://cdninstagram.com/image.jpg", "https://cdninstagram.com.attacker.example/a",
                        "https://notcdninstagram.com/a", "https://attacker@cdninstagram.com/a",
                        "https://cdninstagram.com:8443/a", "https://cdninstagram.com@attacker.example/a"):
                with self.subTest(url=url), self.assertRaises(InstagramError):
                    self.client.fetch_image(url)
            get.assert_not_called()

            response = get.return_value.__enter__.return_value
            response.status_code = 302
            response.headers = {"Location": "https://untrusted.example/p"}
            with self.assertRaises(InstagramError):
                self.client.fetch_image(_CDN_IMAGE)
            self.assertEqual(get.call_count, 1)

            response.status_code = 200
            response.headers = {"Content-Type": "image/webp", "Content-Length": "9000000"}
            with self.assertRaisesRegex(InstagramError, "크기 제한"):
                self.client.fetch_image(_CDN_IMAGE)
            response.iter_content.assert_not_called()

            response.headers.pop("Content-Length")
            response.iter_content.return_value = iter([b"too", b"large"])
            with patch("crawler.instagram_client._MAX_IMAGE_BYTES", 5), self.assertRaisesRegex(InstagramError, "크기 제한"):
                self.client.fetch_image(_CDN_IMAGE)
