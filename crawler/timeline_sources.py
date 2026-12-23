"""Read public organizer schedules from a reviewed list of hosts, without credentials."""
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


def public_link(url, hosts):
    if not allowed_url(url, hosts) or len(url) > 1000:
        return None
    parts = urlsplit(url)
    if not PATH.fullmatch(parts.path or '/') or '..' in parts.path:
        return None
    if parts.query and not all(QUERY.fullmatch(q) for q in parts.query.split('&')):
        return None
    if re.search(r'logout|login|delete|write|action|modify|admin|payment|checkout|callback', parts.path, re.I):
        return None
    return urlunsplit(('https', parts.hostname, parts.path or '/', parts.query, ''))


def official_root(url):
    parts = urlsplit(url)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.port:
        return None
    host = parts.hostname.encode('idna').decode()
    return public_link(urlunsplit(('https', host, parts.path, parts.query, '')), HOSTS)


def collect(url, issues, *, media=False):
    root = official_root(url)
    if not root:
        raise ValueError('공식 주소 확인 필요')
    # The Bucheon landing page embeds >7 MB of images. Its linked HTML
    # overview carries the race facts within the normal page budget.
    if root == 'https://bskrun.co.kr/':
        root = 'https://bskrun.co.kr/outline.php'
    host = urlsplit(root).hostname
    hosts = {host, host.removeprefix('www.'), 'www.' + host.removeprefix('www.')} & HOSTS

    proxies = requests.utils.get_environ_proxies(root)

    def policy(target):
        safe = public_link(target, hosts)
        if safe and (requests.utils.select_proxy(safe, proxies) or all(ipaddress.ip_address(a[4][0]).is_global for a in
                        socket.getaddrinfo(urlsplit(safe).hostname, 443))):
            return safe
        return None

    with requests.Session() as session:
        session.trust_env = False
        session.proxies.update(proxies)
        session.headers['User-Agent'] = 'EnduroHub/1.0 (+https://www.endurohub.kr)'
        fetch = OfficialFetcher(session, hosts, issues, link_policy=policy)
        pages = [root]
        assets = {}
        for page in pages:
            soup = fetch(page)
            for tag in soup.select('script,style,noscript,form,footer'):
                tag.decompose()
            if soup.title and soup.title.get_text(strip=True) == '시스템 점검 중입니다':
                issues.append(dict(source_url=page, message='공식 사이트 점검 중'))
                continue
            body = ' '.join(soup.stripped_strings)
            if body:
                yield page, body[:36000], ()
            elif len(pages) < 5:
                refresh = soup.find('meta', attrs={'http-equiv': re.compile('^refresh$', re.I)})
                target = re.fullmatch(r'\s*0\s*;\s*url\s*=\s*(\S+)\s*', refresh.get('content', ''), re.I) if refresh else None
                if target:
                    link = public_link(urljoin(page, target[1].strip("'\"")), {urlsplit(page).hostname})
                    if link and link not in pages:
                        pages.append(link)
            for a in soup.select('a[href],img[src]'):
                link = public_link(urljoin(page, a.get('href') or a.get('src') or ''), hosts)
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
                yield link, body[:36000], images
            except (ValueError, requests.RequestException, OSError) as exc:
                issues.append({'source_url': link, 'message': type(exc).__name__})
