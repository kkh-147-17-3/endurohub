from unittest.mock import MagicMock, patch

import pytest

from crawler import organizer_browser


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_retry_only_the_identical_secure_edition(scheme):
    secure = "https://guide.example/view?id=26&race=12#when"
    original = secure.replace("https:", scheme + ":")
    assert organizer_browser.retry_url(original, secure) == secure
    for other in [
        "https://guide.example/other?id=26&race=12",
        "https://guide.example/view?id=27&race=12",
        "https://guide.example/view?id=26&race=12#another-event",
        "https://guide.example/view",
        "https://other.example/view?id=26&race=12",
        "https://someone@guide.example/view?id=26&race=12",
        "https://guide.example:8080/view?id=26&race=12",
        "http://guide.example/view?id=26&race=12",
    ]:
        assert organizer_browser.retry_url(original, other) is None
    for bad in ["https://user@guide.example", "https://guide.example:8010", "file:///tmp/forbidden"]:
        assert organizer_browser.retry_url(bad, bad) is None


@pytest.mark.parametrize("text", ["verify you are human", "403 Forbidden - log in", "CAPTCHA", "접근 권한이 필요합니다"])
def test_challenge_and_login_pages_are_terminal(text):
    assert not organizer_browser.plain_denial({}, text)


def test_disposable_browser_is_guarded_before_navigation(monkeypatch):
    monkeypatch.setattr(organizer_browser.sys, "platform", "win32")
    original = MagicMock()
    engine = original.context.browser.browser_type
    browser = engine.launch.return_value.__enter__.return_value
    context = browser.new_context.return_value.__enter__.return_value
    with patch("crawler.public_assets.protect_browser") as protect:
        with organizer_browser.ordinary_page(original) as page:
            protect.assert_called_once_with(context)
            assert engine.launch.call_args.kwargs["headless"] is False
            browser.new_context.assert_called_once_with(service_workers="block", accept_downloads=False)
            assert page == context.new_page.return_value
    browser.new_context.return_value.__exit__.assert_called_once()
    engine.launch.return_value.__exit__.assert_called_once()
