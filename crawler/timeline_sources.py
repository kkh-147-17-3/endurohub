"""Use the registered race host for DB snapshots and a fixed list for CLI imports."""
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import requests

from .official_documents import read_document
from .official_source import OfficialAttachment, OfficialFetcher, allowed_url

HOSTS = frozenset(Path(__file__).with_name('timeline_hosts.txt').read_text().split())
MENU = re.compile(r'접수|요강|유의|참가|대회안내|대회개요|일정|환불|취소규정|공지|모집|FAQ|registration|schedule|guide|notice', re.I)
PATH = re.compile(r'/(?:[\w.-]+/)*[\w.-]*$')
QUERY = re.compile(r'(?:(?:game_code|menu_id|tourcd|wr_id|idx|no|id|page|seq)=\d{1,16}|mode=(?:overview|view|info)|bo_table=\w{1,24})', re.I)


class PublicAdapter(requests.adapters.HTTPAdapter):
    """Pin each request to its checked IP, preserving the original TLS and HTTP identity."""

    def get_connection_with_tls_context(self, request, verify, proxies=None, cert=None):
        params, options = self.build_connection_pool_key_attributes(request, verify, cert)
        host = params['host']
        secure = params['scheme'] == 'https'
        answers = socket.getaddrinfo(host, 443 if secure else 80, type=socket.SOCK_STREAM)
        addresses = [ipaddress.ip_address(addr[4][0]) for addr in answers]
        if not addresses or any(not ip.is_global or ip.is_multicast or ip.is_reserved
                                or ip.is_loopback or ip.is_link_local for ip in addresses):
            raise ValueError('공개 IP 주소 확인 필요')
        params['host'] = str(min(addresses, key=lambda ip: ip.version))
        request.headers['Host'] = host
        if secure:
            options.update(server_hostname=host, assert_hostname=host)
        return self.poolmanager.connection_from_host(**params, pool_kwargs=options)


def public_link(url, hosts, *, http_host=None):
    if not allowed_url(url, hosts, http_host=http_host) or len(url) > 1000:
        return None
    parts = urlsplit(url)
    if not PATH.fullmatch(parts.path or '/') or '..' in parts.path:
        return None
    asp_guide = (re.fullmatch(r'/run/(?:9\d{3}|daeheread)\.asp', parts.path, re.I)
                 and re.fullmatch(r'T=[12]', parts.query, re.I))
    if parts.query and not asp_guide and not all(QUERY.fullmatch(q) for q in parts.query.split('&')):
        return None
    if re.search(r'logout|login|delete|write|action|modify|admin|payment|checkout|callback', parts.path, re.I):
        return None
    return urlunsplit((parts.scheme, parts.hostname, parts.path or '/', parts.query, ''))


def official_root(url, *, registered=False):
    if len(url) > 1000 or '\\' in url or any(c.isspace() for c in url):
        return None
    parts = urlsplit(url)
    default_port = 80 if parts.scheme == 'http' else 443
    if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.username is not None
            or (parts.port is not None and (not registered or parts.port != default_port))):
        return None
    host = parts.hostname.encode('idna').decode()
    if not re.fullmatch(r'(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z][a-z0-9-]{1,62}', host):
        return None
    scheme = parts.scheme if registered else 'https'
    return public_link(urlunsplit((scheme, host, parts.path, parts.query, '')),
                       {host} if registered else HOSTS, http_host=host if scheme == 'http' else None)


def collect_registered(url, issues, *, media=False):
    yield from collect(url, issues, media=media, registered=True)


def collect(url, issues, *, media=False, registered=False):
    root = official_root(url, registered=registered)
    if not root:
        raise ValueError('공식 주소 확인 필요')
    # The Bucheon landing page embeds >7 MB of images. Its linked HTML
    # overview carries the race facts within the normal page budget.
    if root in ('https://bskrun.co.kr/', 'http://bskrun.co.kr/'):
        root = urljoin(root, 'outline.php')
    host = urlsplit(root).hostname
    hosts = {host}
    http_host = host if root.startswith('http://') else None
    if not http_host and host in HOSTS:
        hosts |= {host.removeprefix('www.'), 'www.' + host.removeprefix('www.')} & HOSTS

    def policy(target):
        return public_link(target, hosts, http_host=http_host)

    with requests.Session() as session:
        session.trust_env = False
        session.mount('https://', PublicAdapter())
        session.mount('http://', PublicAdapter())
        session.headers['User-Agent'] = 'EnduroHub/1.0 (+https://www.endurohub.kr)'
        fetch = OfficialFetcher(session, hosts, issues, link_policy=policy, http_host=http_host)
        pages = [root]
        assets = {}
        seen = set()
        for requested in pages:
            if requested in seen:
                continue
            soup = fetch(requested)
            page = fetch.destination(requested)
            if page in seen:
                continue
            seen.add(page)

            def page_link(href):
                target = urljoin(page, href)
                return public_link(target, hosts) if page.startswith('https://') else policy(target)

            for tag in soup.select('script,style,noscript,form,footer'):
                tag.decompose()
            if soup.title and soup.title.get_text(strip=True) == '시스템 점검 중입니다':
                issues.append(dict(source_url=page, message='공식 사이트 점검 중'))
                continue
            body = ' '.join(soup.stripped_strings)
            if body:
                if page.startswith('http://') and not any(i['message'].startswith('등록 HTTP') for i in issues):
                    issues.append(dict(source_url=page, message='등록 HTTP 주소에서 수집'))
                yield page, body[:36000], ()
            elif len(pages) < 5:
                refresh = soup.find('meta', attrs={'http-equiv': re.compile('^refresh$', re.I)})
                target = re.fullmatch(r'\s*0\s*;\s*url\s*=\s*(\S+)\s*', refresh.get('content', ''), re.I) if refresh else None
                if target:
                    link = page_link(target[1].strip("'\""))
                    if link and link not in pages:
                        pages.append(link)
            for a in soup.select('a[href],img[src]'):
                link = page_link(a.get('href') or a.get('src') or '')
                if not link:
                    continue
                label = a.get_text(strip=True) + (a.get('alt') or '') + urlsplit(link).path
                ext = urlsplit(link).path.lower().split('.')[-1]
                if ext == 'pdf' or ext in ('jpg', 'jpeg', 'png', 'webp'):
                    if media and len(assets) < 4 and not re.search(r'logo|icon|banner|sprite', label, re.I):
                        assets[link] = OfficialAttachment(link, 'pdf' if ext == 'pdf' else 'image', label, page)
                elif len(pages) < 5 and link not in pages and MENU.search(label) and a.name == 'a':
                    pages.append(link)
        for link, item in assets.items():
            try:
                body, images = read_document(item.kind, fetch.attachment(item, policy))
                yield fetch.destination(link), body[:36000], images
            except (ValueError, requests.RequestException, OSError) as exc:
                issues.append({'source_url': link, 'message': type(exc).__name__})
