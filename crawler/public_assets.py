"""Bounded downloads from public origins. Resolve and pin each redirect hop."""
from dataclasses import dataclass
from ipaddress import ip_address
import socket
from urllib.parse import urljoin, urlsplit

import requests
import urllib3


@dataclass
class Asset:
    content: bytes
    headers: dict


def address(host):
    addresses = [ip_address(row[4][0]) for row in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)]
    if not addresses or any(not a.is_global or a.is_multicast or a.is_reserved for a in addresses):
        raise ValueError("non-public destination")
    return str(min(addresses, key=lambda a: a.version))


def _fetch(url, host, addr, headers, limit):
    parts = urlsplit(url)
    if parts.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(addr, server_hostname=host, assert_hostname=host,
                                          cert_reqs="CERT_REQUIRED", ca_certs=requests.certs.where())
    else:
        pool = urllib3.HTTPConnectionPool(addr)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    with pool:
        with pool.urlopen("GET", path, headers={**headers, "Host": parts.netloc, "Accept-Encoding": "identity"},
                          timeout=urllib3.Timeout(total=15), redirect=False, retries=False,
                          preload_content=False) as response:
            if response.status == 200:
                if response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError("unexpected encoding")
                body = response.read(limit + 1)
                if len(body) > limit:
                    raise ValueError("oversized asset")
                return Asset(body, response.headers)
            return response


def read_public(url, *, headers, limit):
    for _ in range(5):
        parts = urlsplit(url)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                or parts.port not in (None, 443 if parts.scheme == "https" else 80) or "\\" in url):
            raise ValueError("invalid asset address")
        url = requests.Request("GET", url).prepare().url
        host = urlsplit(url).hostname
        result = _fetch(url, host, address(host), headers, limit)
        if isinstance(result, Asset):
            return result
        if result.status not in (301, 302, 303, 307, 308) or not result.headers.get("location"):
            raise ValueError(f"HTTP {result.status}")
        url = urljoin(url, result.headers["location"])
    raise ValueError("redirect limit")


def browser_allowed(url, method):
    try:
        parts = urlsplit(url)
        if (method not in ("GET", "HEAD", "OPTIONS") or parts.scheme not in ("http", "https")
                or parts.username is not None or not parts.hostname):
            return False
        address(parts.hostname)
        return True
    except (OSError, ValueError):
        return False


def protect_browser(context):
    # This navigation filter supplements, but does not replace, network egress rules.
    def check(route):
        req = route.request
        if browser_allowed(req.url, req.method):
            route.continue_()
        else:
            route.abort("blockedbyclient")
    context.route("**/*", check)

