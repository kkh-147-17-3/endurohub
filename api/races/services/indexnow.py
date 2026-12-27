import hashlib
import json
import logging
import re
from collections.abc import Callable
from urllib.parse import quote
from xml.etree import ElementTree

import httpx
from django.db import transaction

from races.models import IndexNowSnapshot, Race
from races.publication import has_public_schedule, public_races

HOST = 'www.endurohub.kr'
KEY = 'be22f7d651bc4dd9bb725350e7bdf02a'
BLOG = 'blog.endurohub.kr'
BLOG_KEY = 'ff1ad674cf024d6f984e43d5d3686068'


PUBLIC_FIELDS = Race.CRAWLER_TRACKED_FIELDS + (
    'sport', 'edition', 'period_race', 'registration_phases', 'status', 'organizer_notices',
    'recap_url', 'ai_summary', 'image_url', 'image_path', 'giveaways', 'course_images',
    'giveaway_images', 'course_image_uploads', 'giveaway_image_uploads', 'course_surface',
    'course_difficulty', 'aid_stations', 'timing_method', 'parking',
)


def race_pages() -> dict[str, str]:
    pages = {}
    for race in public_races().order_by().iterator():
        if has_public_schedule(race):
            url = f'https://{HOST}/races/' + quote(race.slug, safe="-_.!~*'()")
            data = {field: getattr(race, field) for field in PUBLIC_FIELDS}
            pages[url] = hashlib.sha256(json.dumps(data, default=str, sort_keys=True).encode()).hexdigest()
    return pages


def sitemap(url: str, expected: str) -> ElementTree.Element:
    response = httpx.get(url, timeout=10)
    if response.status_code != 200:
        raise RuntimeError(f'{url}: HTTP {response.status_code}')
    root = ElementTree.fromstring(response.content)
    if root.tag.split('}')[-1] != expected:
        raise ValueError(f'Unexpected sitemap at {url}')
    return root


def blog_pages() -> dict[str, str]:
    base = f'https://{BLOG}/'
    index = sitemap(base + 'sitemap_index.xml', 'sitemapindex')
    pages = {}
    for loc in index.findall('{*}sitemap/{*}loc'):
        url = (loc.text or '').strip()
        if not re.fullmatch(re.escape(base) + r'post-sitemap[0-9]*\.xml', url):
            continue
        posts = sitemap(url, 'urlset').findall('{*}url')
        if not posts:
            raise ValueError('Empty blog post sitemap')
        for post in posts:
            link = (post.findtext('{*}loc') or '').strip()
            if not link.startswith(base):
                raise ValueError('Unexpected blog post host')
            pages[link] = (post.findtext('{*}lastmod') or '').strip()
    if not pages:
        raise ValueError('Missing blog post sitemap')
    return pages


@transaction.atomic
def sync_pages(host: str, key: str, load: Callable[[], dict[str, str]]) -> None:
    # Serialize overlapping workers per host. Only this job touches the locked row.
    snapshot, _ = IndexNowSnapshot.objects.select_for_update().get_or_create(host=host)
    old = snapshot.fingerprints
    current = load()
    urls = sorted(url for url in old.keys() | current.keys() if old.get(url) != current.get(url))
    if not urls:
        return
    verification = httpx.get(f'https://{host}/{key}.txt', timeout=10)
    if verification.status_code != 200 or verification.text.strip() != key:
        raise ValueError(f'IndexNow key unavailable for {host}')
    batch = urls[:10000]
    response = httpx.post('https://api.indexnow.org/indexnow', timeout=10,
                          json={'host': host, 'key': key, 'urlList': batch})
    if response.status_code not in (200, 202):
        raise RuntimeError(f'IndexNow {host}: HTTP {response.status_code}')
    for url in batch:
        if url in current:
            old[url] = current[url]
        else:
            del old[url]
    snapshot.save()
    logging.getLogger(__name__).info('IndexNow %s HTTP %d submitted=%d remaining=%d',
                                     host, response.status_code, len(batch), len(urls) - len(batch))
