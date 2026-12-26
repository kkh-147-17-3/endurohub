"""Offline tests for the explicit Instagram Page-token installation command."""

import json
import os
from pathlib import Path
from stat import S_IMODE
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from dotenv import dotenv_values
import requests

from crawler.instagram_client import InstagramClient, InstagramError
from crawler.instagram_page_token import install


_GRAPH = "https://graph.facebook.com/v27.0"
_PAGE_ID = "123456789012345"
_IG_ID = "17840000000000000"
_USER_TOKEN = "OfflineUserTokenForTestingOnly" * 3
_PAGE_TOKEN = "OfflinePageTokenForTestingOnly" * 3
_ORIGINAL = f"# Keep this comment\nINSTAGRAM_IG_USER_ID={_IG_ID}\nINSTAGRAM_ACCESS_TOKEN=old\nOTHER='keep # me'\n"
_PAGE = {"id": _PAGE_ID, "instagram_business_account": {"id": _IG_ID}, "access_token": _PAGE_TOKEN}
_VALID = {"is_valid": True, "type": "PAGE", "expires_at": 0}


def _response(payload, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = json.dumps(payload).encode()
    return response


class InstagramPageTokenTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.env = Path(temp.name) / ".env"
        self.env.write_text(_ORIGINAL, encoding="utf-8")
        self.env.chmod(0o644)
        self.get = self.enterContext(patch.object(requests.Session, "get", autospec=True))
        self.fetch = self.enterContext(patch.object(InstagramClient, "fetch_posts", autospec=True, return_value=[]))

    def assert_not_installed(self, page_id=_PAGE_ID, token=_USER_TOKEN):
        original = self.env.read_bytes()
        with self.assertRaises((InstagramError, ValueError)) as caught:
            install(self.env, page_id, token)
        self.assertNotIn(_USER_TOKEN, str(caught.exception))
        self.assertNotIn(_PAGE_TOKEN, str(caught.exception))
        self.assertEqual(self.env.read_bytes(), original)
        self.assertEqual(list(self.env.parent.iterdir()), [self.env])

    def test_checks_bound_account_and_capability_before_replacing_only_page_token(self):
        expiry = 2000000000
        debug = dict(_VALID, profile_id=_PAGE_ID, data_access_expires_at=expiry)
        self.get.side_effect = [_response(_PAGE), _response({"data": debug})]

        def check_posts(client, username, since, limit):
            self.assertEqual(client._token, _PAGE_TOKEN)
            self.assertEqual(client._url, f"{_GRAPH}/{_IG_ID}")
            self.assertEqual(username, "runkorea")
            self.assertEqual(limit, 1)
            self.assertEqual(self.env.read_text(encoding="utf-8"), _ORIGINAL)
            return []

        self.fetch.side_effect = check_posts
        self.assertEqual(install(self.env, _PAGE_ID, _USER_TOKEN), expiry)
        first, second = self.get.call_args_list
        self.assertEqual(first.args[1], f"{_GRAPH}/{_PAGE_ID}")
        self.assertCountEqual(first.kwargs["params"]["fields"].split(","),
                              ["id", "instagram_business_account{id}", "access_token"])
        self.assertEqual(second.args[1], f"{_GRAPH}/debug_token")
        self.assertEqual(second.kwargs["params"]["input_token"], _PAGE_TOKEN)
        for call in (first, second):
            auth = call.kwargs.get("headers", {}).get("Authorization") or call.args[0].headers.get("Authorization")
            self.assertEqual(auth, f"Bearer {_USER_TOKEN}")
            self.assertFalse(call.kwargs["allow_redirects"])
            self.assertNotIn(_USER_TOKEN, str(call.kwargs["params"]))
        self.fetch.assert_called_once()
        self.assertEqual(dotenv_values(self.env), {
            "INSTAGRAM_IG_USER_ID": _IG_ID, "INSTAGRAM_ACCESS_TOKEN": _PAGE_TOKEN, "OTHER": "keep # me",
        })
        self.assertNotIn(_USER_TOKEN, self.env.read_text(encoding="utf-8"))
        self.assertEqual(list(self.env.parent.iterdir()), [self.env])
        if os.name == "posix":
            self.assertEqual(S_IMODE(self.env.stat().st_mode), 0o600)

    def test_missing_optional_profile_and_data_expiry_and_no_previous_token(self):
        self.env.write_text(f"INSTAGRAM_IG_USER_ID={_IG_ID}\n", encoding="utf-8")
        self.get.side_effect = [_response(_PAGE), _response({"data": _VALID})]
        self.assertEqual(install(self.env, _PAGE_ID, _USER_TOKEN), 0)
        self.assertEqual(dotenv_values(self.env)["INSTAGRAM_ACCESS_TOKEN"], _PAGE_TOKEN)
        if os.name == "posix":
            self.assertEqual(S_IMODE(self.env.stat().st_mode), 0o600)

    def test_export_style_setting_preserves_comments_line_endings_and_unrelated_content(self):
        original = _ORIGINAL.replace("INSTAGRAM_ACCESS_TOKEN=old", "export INSTAGRAM_ACCESS_TOKEN='old'  # note")
        original = original.replace("\n", "\r\n").rstrip()
        self.env.write_bytes(original.encode())
        self.get.side_effect = [_response(_PAGE), _response({"data": _VALID})]
        install(self.env, _PAGE_ID, _USER_TOKEN)
        self.assertEqual(self.env.read_bytes(), original.replace("'old'", _PAGE_TOKEN).encode())

    def test_duplicate_setting_does_not_install(self):
        self.env.write_text(_ORIGINAL + "INSTAGRAM_ACCESS_TOKEN=other\n", encoding="utf-8")
        self.get.side_effect = [_response(_PAGE), _response({"data": _VALID})]
        self.assert_not_installed()

    def test_concurrent_edit_is_preserved_and_temporary_file_removed(self):
        latest = _ORIGINAL + "OTHER_SETTING=changed\n"
        self.get.side_effect = [_response(_PAGE), _response({"data": _VALID})]
        self.fetch.side_effect = lambda *a, **kw: self.env.write_text(latest, encoding="utf-8")
        with self.assertRaises(ValueError):
            install(self.env, _PAGE_ID, _USER_TOKEN)
        self.assertEqual(self.env.read_text(encoding="utf-8"), latest)
        self.assertEqual(list(self.env.parent.iterdir()), [self.env])

    def test_invalid_inputs_never_contact_graph(self):
        self.assert_not_installed(page_id="../me")
        self.assert_not_installed(token="")
        self.env.write_text("OTHER=unchanged\n", encoding="utf-8")
        self.assert_not_installed()
        self.get.assert_not_called()
        self.fetch.assert_not_called()

    def test_mismatched_page_or_instagram_account_fails_before_token_debug(self):
        for change in ({"id": "321"}, {"instagram_business_account": {"id": "456"}},
                       {"instagram_business_account": None}, {"access_token": ""}, {"access_token": _USER_TOKEN}):
            with self.subTest(field=next(iter(change))):
                self.get.reset_mock()
                self.get.side_effect = [_response(_PAGE | change)]
                self.assert_not_installed()
                self.get.assert_called_once()
        self.fetch.assert_not_called()

    def test_rejects_invalid_wrong_type_expiring_or_unbound_debug_result(self):
        for data in (dict(_VALID, is_valid=False), dict(_VALID, type="USER"), dict(_VALID, profile_id="987"),
                     dict(_VALID, expires_at=2000000000), dict(_VALID, expires_at=False),
                     dict(_VALID, data_access_expires_at=1), dict(_VALID, data_access_expires_at="0"),
                     {"type": "PAGE", "is_valid": True}, {}):
            with self.subTest(data=data):
                self.get.side_effect = [_response(_PAGE), _response({"data": data})]
                self.assert_not_installed()
        self.fetch.assert_not_called()

    def test_graph_and_transport_errors_preserve_file_and_redact_tokens(self):
        self.get.side_effect = [_response({"error": {"code": 190, "message": _USER_TOKEN}}, status=400)]
        self.assert_not_installed()
        self.get.side_effect = [_response(_PAGE), requests.ConnectionError(f"input_token={_PAGE_TOKEN}")]
        self.assert_not_installed()
        self.fetch.assert_not_called()

    def test_actual_business_discovery_permission_is_required_even_after_debug_succeeds(self):
        self.get.side_effect = [_response(_PAGE), _response({"data": _VALID})]
        self.fetch.side_effect = InstagramError("권한 없음")
        self.assert_not_installed()
        self.fetch.assert_called_once()
