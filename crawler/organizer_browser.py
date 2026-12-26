"""One public desktop-browser retry for a plain denial at the registered organizer origin."""
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit


def plain_denial(headers, text):
    """Do not retry a login, access challenge, or explicit instruction to wait."""
    return not {"www-authenticate", "retry-after"}.intersection(headers) and bool(re.fullmatch(
        r"(?:HTTP\s*)?(?:403\s*[-:]?\s*)?(?:Forbidden|Access Denied)?[.\s]*", text, re.I,
    ))


def retry_url(official_url, current_url):
    """Only the HTTPS equivalent, with every event selector and path preserved."""
    try:
        original = urlsplit(official_url)
        current = urlsplit(current_url)
        for address in (original, current):
            if (address.scheme not in {"http", "https"} or not address.hostname
                    or address.username is not None or address.port is not None or "\\" in address.netloc):
                return None
        if (current.scheme != "https" or original.hostname != current.hostname
                or (original.path or "/") != (current.path or "/")
                or original.query != current.query or original.fragment != current.fragment):
            return None
        return original._replace(scheme="https").geturl()
    except (ValueError, UnicodeError):
        return None


@contextmanager
def ordinary_page(original):
    """Use a disposable browser, without persistent profiles, cookies or custom client headers."""
    from .public_assets import protect_browser

    engine = original.context.browser.browser_type
    with ExitStack() as stack:
        options = {"headless": False, "timeout": 15000}
        if sys.platform == "linux" and not os.environ.get("DISPLAY"):
            from pyvirtualdisplay import Display

            display = stack.enter_context(Display(visible=False, size=(1280, 960), use_xauth=True,
                                                  manage_global_env=False, extra_args=["-nolisten", "tcp"]))
            options["env"] = display.env()
        if not Path(engine.executable_path).is_file():
            options["channel"] = "chrome"
        browser = stack.enter_context(engine.launch(**options))
        context = stack.enter_context(browser.new_context(service_workers="block", accept_downloads=False))
        protect_browser(context)
        yield context.new_page()
