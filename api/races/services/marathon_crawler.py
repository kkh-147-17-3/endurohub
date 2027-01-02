import json
import logging
import re
import time
from collections import Counter
from collections.abc import Callable
from datetime import date, datetime, time as dt_time, timedelta
from decimal import Decimal
from typing import Any
from unicodedata import normalize

import httpx
from django.db import transaction
from django.utils import timezone

from races.constants import REGIONS
from races.listing_cache import batch_listing_changes
from races.models import Race, missing_race_text
from races.services.course_labels import departure, matches_label
from races.services.crawl_policy import PROVINCES, REGISTRATION_FIELDS, can_fill_registration, title_year_mismatch
from races.services.merge_races import merged_source_race
from races.services.field_sources import conflict as log_conflict, is_roadrun, owner, remember
from races.status import CANCELLATION_ONLY, PLACEHOLDER_PHONE, has_cancellation_notice

logger = logging.getLogger(__name__)


class MarathonCrawlerService:
    SOURCE_URL = 'http://www.roadrun.co.kr/schedule/list.php'
    DETAIL_URL = 'http://www.roadrun.co.kr/schedule/view.php?no='
    CRITICAL_FIELDS = [
        'race_date',
        'race_end_date',
        'location',
        'registration_start',
        'registration_end',
    ]

    def __init__(self) -> None:
        self.extra_patterns = {
            '장수': '전북',
            '청주': '충북',
            '천안': '충남',
            '전주': '전북',
            '목포': '전남',
            '여수': '전남',
            '순천': '전남',
            '포항': '경북',
            '구미': '경북',
            '경주': '경북',
            '창원': '경남',
            '김해': '경남',
            '거제': '경남',
            '통영': '경남',
            '속초': '강원',
            '춘천': '강원',
            '원주': '강원',
            '강릉': '강원',
            '수원': '경기',
            '용인': '경기',
            '성남': '경기',
            '고양': '경기',
            '부천': '경기',
            '안산': '경기',
            '안양': '경기',
            '평택': '경기',
            '파주': '경기',
            '김포': '경기',
            '광명': '경기',
            '하남': '경기',
            '과천': '경기',
            '양산': '경남',
        }

    @staticmethod
    def target_years(year: int | None = None) -> tuple[int, ...]:
        if year is not None:
            return (year,)
        today = timezone.localdate()
        if today.month >= 9:
            return (today.year, today.year + 1)
        return (today.year,)

    def _fetch_races(self, year: int | None, month: int | None) -> list[dict[str, Any]]:
        races = []
        for target_year in self.target_years(year):
            html = self._fetch_list_html(target_year, month)
            races.extend(self.parse_html(html, target_year))
        return races

    def crawl(self, year: int | None = None, month: int | None = None, dry_run: bool = False) -> dict[str, Any]:
        races = self._fetch_races(year, month)

        if dry_run:
            return {
                'success': True,
                'total': len(races),
                'created': 0,
                'updated': 0,
                'skipped': 0,
                'races': races,
            }

        return self._persist_races(races, self.save_race, 'Marathon crawl completed')

    def crawl_with_details(self, year: int | None = None, month: int | None = None, dry_run: bool = False) -> dict[str, Any]:
        races = self._fetch_races(year, month)

        detailed_races = []
        for race in races:
            race_no = int(race['race_no'])
            try:
                detail = self.crawl_detail(race_no)
            except Exception:
                logger.exception('Race detail crawl failed', extra={'race_no': race_no})
                detail = None
            if detail:
                detailed_races.append({**race, **detail})
            else:
                race['_detail_failed'] = True
                detailed_races.append(race)
            time.sleep(0.2)

        if dry_run:
            return {
                'success': True,
                'total': len(detailed_races),
                'created': 0,
                'updated': 0,
                'skipped': 0,
                'races': detailed_races,
            }

        return self._persist_races(
            detailed_races,
            self.save_detailed_race,
            'Marathon detailed crawl completed',
        )

    def crawl_detail(self, race_no: int) -> dict[str, Any] | None:
        response = httpx.get(
            f'{self.DETAIL_URL}{race_no}',
            timeout=30,
            verify=False,
        )
        if response.status_code != 200:
            logger.warning('Race detail crawl failed', extra={'race_no': race_no, 'status': response.status_code})
            return None
        html = self._decode_body(response.content)
        return self.parse_detail_html(html, race_no)

    def parse_html(self, html: str, year: int) -> list[dict[str, Any]]:
        # 아직 열리지 않은 연도 요청에 기본 목록이 돌아오면 올해 대회에 내년 날짜를 붙이지 않는다.
        selected = re.search(r'''mSelect\(\s*["']syear_key["']\s*,\s*["'](\d*)["']''', html)
        if selected and selected.group(1) != str(year):
            raise ValueError(f'Roadrun returned year {selected.group(1)!r} for {year}')

        races: list[dict[str, Any]] = []
        # Roadrun은 올해가 아닌 연도의 날짜 앞에 '2027<br>'처럼 연도를 표시한다.
        pattern = re.compile(
            r'<tr>\s*<td[^>]*>\s*<div[^>]*>\s*'
            rf'(?:{year}\s*<br\s*/?>\s*)?'
            r'<b><font[^>]*>(\d{1,2})\/(\d{1,2})<\/font><\/b>'
            r'<br><font[^>]*>\(([일월화수목금토])\)<\/font>.*?<\/div>\s*<\/td>\s*'
            r'<td[^>]*><b><font[^>]*><a[^>]*view\.php\?no=(\d+)[^>]*>'
            r'((?:[^<]|<br\s*\/?>)*)<\/a>(?:<img[^>]*>)?<br><font[^>]*>((?:[^<]|<br\s*\/?>)*)<\/font>'
            r'<\/font><\/b><\/td>\s*<td[^>]*>\s*<div[^>]*>((?:[^<]|<br\s*\/?>)*)'
            r'<\/div>\s*<\/td>\s*<td[^>]*>\s*<div[^>]*>((?:[^<]|<br\s*\/?>)*)<br>\s*☎([^<]*)<br>(.*?)'
            r'<\/div>\s*<\/td>\s*<\/tr>',
            re.IGNORECASE | re.DOTALL,
        )

        # 형식이 다른 행의 날짜가 다음 대회에 붙지 않도록 한 행씩 파싱한다.
        for row in re.finditer(r'<tr>.*?</tr>', html, re.IGNORECASE | re.DOTALL):
            match = pattern.fullmatch(row.group())
            if not match:
                continue
            month = int(match.group(1))
            day = int(match.group(2))
            race_no = match.group(4)
            title = self._clean_html_text(match.group(5))
            distances = self.parse_distances(match.group(6))
            location = self._clean_html_text(match.group(7))
            organizer = self._clean_html_text(match.group(8))
            phone = match.group(9).strip()
            extra_html = match.group(10) or ''

            official_url = None
            url_match = re.search(r'href="(https?:\/\/[^"]+)"[^>]*target="_new"', extra_html, re.IGNORECASE)
            if url_match:
                official_url = url_match.group(1)

            races.append({
                'race_no': race_no,
                'title': title,
                'race_date': self.normalize_date(year, month, day),
                'day_of_week': match.group(3),
                'distances': distances,
                'location': location,
                'region': self.detect_region(location),
                'organizer': organizer,
                'phone': phone,
                'official_url': official_url,
                'source_url': f'{self.DETAIL_URL}{race_no}',
            })

        return self._dedupe_by_title_and_date(races)

    def parse_detail_html(self, html: str, race_no: int) -> dict[str, Any]:
        data: dict[str, Any] = {
            'external_id': str(race_no),
            'source_url': f'{self.DETAIL_URL}{race_no}',
        }

        title = re.search(r'<td[^>]*>.*?대회명.*?<\/td>\s*<td[^>]*>.*?<B>([^<]+)<\/B>', html, re.IGNORECASE | re.DOTALL)
        if title:
            data['title'] = self._clean_html_text(title.group(1))

        representative = re.search(
            r'<td[^>]*>.*?대표자명.*?<\/td>\s*<td[^>]*>.*?<p>([^<]+)<\/p>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if representative:
            data['representative'] = representative.group(1).strip()

        email = re.search(r'mail_url=([^\'"&]+)', html, re.IGNORECASE)
        if email:
            data['organizer_email'] = email.group(1).strip()

        date_time_match = re.search(
            r'<td[^>]*>.*?대회일시.*?<\/td>\s*<td[^>]*>.*?<p>([^<]+)<\/p>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if date_time_match:
            date_time_text = date_time_match.group(1).strip()
            date_match = re.search(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일', date_time_text)
            if date_match:
                data['race_date'] = self.normalize_date(
                    int(date_match.group(1)),
                    int(date_match.group(2)),
                    int(date_match.group(3)),
                )
            time_match = re.search(r'출발시간\s*:\s*(\d{1,2}):(\d{2})', date_time_text)
            if time_match:
                data['start_time'] = dt_time(hour=int(time_match.group(1)), minute=int(time_match.group(2)))

        organizer_contact = re.search(
            r'<td[^>]*>.*?전화번호.*?<\/td>\s*<td[^>]*>([^<]+)',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if organizer_contact:
            data['organizer_contact'] = self._clean_html_text(organizer_contact.group(1))

        # Parse the whole cell, including line breaks and inline formatting.
        distances = re.search(
            r'<td\b[^>]*>(?:(?!</?td\b).)*?대회종목(?:(?!</?td\b).)*?</td>\s*'
            r'<td\b[^>]*>((?:(?!</?td\b).)*)</td>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if distances and (courses := self.parse_distances(distances.group(1))):
            data['distances'] = courses

        region = re.search(
            r'<td[^>]*>.*?대회지역.*?<\/td>\s*<td[^>]*>([^<]+)',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if region:
            value = region.group(1).strip()
            data['region'] = self.detect_region(value)

        location = re.search(
            r'<td[^>]*>.*?대회장소.*?<\/td>\s*<td[^>]*>.*?<p>([^<]+)<\/p>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if location:
            data['location'] = self._clean_html_text(location.group(1))
            if data.get('region', '기타') == '기타':
                data['region'] = self.detect_region(data['location'])

        organizer = re.search(
            r'<td[^>]*>.*?주최단체.*?<\/td>\s*<td[^>]*>.*?<p>([^<]+)<\/p>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if organizer:
            data['organizer'] = self._clean_html_text(organizer.group(1))

        period = re.search(
            r'<td[^>]*>.*?접수기간.*?<\/td>\s*<td[^>]*>([^<]+)',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if period:
            period_text = period.group(1).strip()
            # A closing date without a start ("~ 2027년 1월 22일") must not become both.
            parts = re.split(r'[~∼〜]', period_text)
            dates = {}
            for field, part in zip(('registration_start', 'registration_end'), parts):
                found = re.findall(r'(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일', part)
                if not found:
                    continue
                if len(found) != 1 or len(parts) > 2:
                    data['_invalid_registration'] = True
                    break
                if len(parts) == 1:
                    if '마감' in part or '까지' in part:
                        field = 'registration_end'
                    elif '시작' not in part and '부터' not in part:
                        data['_invalid_registration'] = True
                        break
                try:
                    dates[field] = date(*(int(value) for value in found[0]))
                except ValueError:
                    data['_invalid_registration'] = True
                    break
            if not data.get('_invalid_registration'):
                data.update(dates)

        homepage = re.search(
            r'<td[^>]*>.*?홈페이지.*?<\/td>\s*<td[^>]*>.*?<a[^>]*href="([^"]+)"[^>]*target="_new"',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if homepage:
            data['official_url'] = homepage.group(1).strip()

        description = re.search(
            r'<td[^>]*>.*?기타소개.*?<\/td>\s*<td[^>]*>.*?<p>(.*?)<\/p>',
            html,
            re.IGNORECASE | re.DOTALL,
        )
        if description:
            raw = self._clean_html_text(description.group(1))
            data['description'] = re.sub(r'\s+', ' ', raw).strip()

        lat_lng = re.search(
            r'center:\s*new\s+naver\.maps\.LatLng\s*\(\s*([\d.]+)\s*,\s*([\d.]+)\s*\)',
            html,
            re.IGNORECASE,
        )
        if lat_lng:
            data['latitude'] = Decimal(lat_lng.group(1))
            data['longitude'] = Decimal(lat_lng.group(2))

        address = re.search(r"iw_inner[^']*',\s*'([^']+)',", html, re.IGNORECASE)
        if address:
            cleaned = re.sub(r'[\r\n\t]+', ' ', address.group(1))
            cleaned = re.sub(r'\s+', ' ', cleaned).strip()
            if cleaned and len(cleaned) > 3:
                data['address'] = cleaned

        return data

    def parse_distances(self, distance_string: str) -> list[dict[str, Any]]:
        text = normalize('NFKC', self._clean_html_text(distance_string))
        # Keep the units and thousands with their number before tokenizing.
        text = re.sub(r'(?<=\d),(?=\d{3}\s*m\b)', '', text, flags=re.I)
        text = re.sub(r'(?<=\d)\s+(?=km?|m\b)', '', text, flags=re.I)
        text = re.sub(r'(\d{1,2})\s*시(?:\s*(\d{1,2})\s*분)?',
                      lambda m: f' {m[1]}:{int(m[2] or 0):02d} ', text)
        text = re.sub(r'(?:출발(?:시간)?|시작)\s*:?', ' ', text)
        # Wave labels qualify the start times, not the course names.
        text = re.sub(r'(?<!\w)(?:제\s*)?\d+\s*(?:차|조|웨이브)(?![가-힣])\s*:?', ' ', text)
        text = re.sub(r'(?:참가비\s*:?\s*)?\d+(?:,\d{3})*\s*(?:만\s*)?원\b', ' ', text)
        text = re.sub(r'(?<=[kKmM풀프]):(?=\s*\d)', ' ', text)
        text = re.sub(r'(오전|오후)\s*(1[0-2]|0?[1-9]):',
                      lambda m: f" {int(m[2]) % 12 + (12 if m[1] == '오후' else 0):02d}:", text)
        distances: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        current: dict[str, Any] | None = None
        for part in re.split(r'[,;/·ㆍ|()\[\]\s]+', text):
            if not part or part.lower() in {'및', 'km', 'k', 'm', '코스', '종목', '부문', '추후안내', '미정'}:
                continue
            if ':' in part:
                # A second wave is another start for the same course. A time
                # without a preceding course (or a broken token) is not a race.
                clock = re.fullmatch(r'([01]?\d|2[0-3]):([0-5]\d)', part)
                if not clock:
                    current = None
                elif current is not None:
                    start = f'{int(clock[1]):02d}:{clock[2]}'
                    key = (current['name'], start)
                    if key in seen:
                        continue
                    seen.add(key)
                    if 'start_time' in current:
                        current = current.copy()
                        distances.append(current)
                    current['start_time'] = start
                continue

            if '하프' in part:
                name = '21.0975km'
            elif '풀' in part:
                name = '42.195km'
            elif km := re.search(r'(\d+(?:\.\d+)?)km?(?![a-z])', part, re.I):
                name = f'{km[1]}km'
            elif '울트라' in part:
                name = 'Ultra'
            else:
                name = part
            current = {'name': name}
            length = Race.parse_distance_km(name)
            if length is not None:
                current['distance_meter'] = round(length * 1000)
            distances.append(current)
        # Repeated names are common, but separately announced start times
        # must remain selectable. Suppress a standalone name if waves exist.
        timed = {name for name, _ in seen}
        result = []
        for row in distances:
            name = row['name']
            if 'start_time' not in row:
                if name in timed or (name, '') in seen:
                    continue
                seen.add((name, ''))
            result.append(row)
        return result

    def detect_region(self, location: str) -> str:
        # Prefer explicit province names and token starts. In particular 경기장
        # isn't 경기, and 통일전주차장 does not mention 전주.
        words: list[str] = re.findall(r'[가-힣]+', location)
        for word in words:
            for province, region in PROVINCES.items():
                if word.startswith(province):
                    return region
        # A facility name may begin with a different region (서울랜드 경기 과천시).
        for word in words:
            if word in REGIONS:
                return word
        for word in words:
            city = word.removesuffix('시')
            if city in self.extra_patterns:
                return self.extra_patterns[city]
        for word in words:
            # A school or a park can take its name from a different city.
            if word.startswith(('안양천', '서울대공원', '서울랜드')) or word.endswith(('대학교', '대학')):
                continue
            if word[:2] in REGIONS and word[:2] != '경기':
                return word[:2]
            if word[:2] in self.extra_patterns:
                return self.extra_patterns[word[:2]]
        return '기타'

    def normalize_date(self, year: int, month: int, day: int) -> date:
        last_day = (date(year + (month // 12), (month % 12) + 1, 1) - timedelta(days=1)).day if month != 12 else 31
        day = min(day, last_day)
        return date(year, month, day)

    def build_description(self, data: dict[str, Any]) -> str:
        parts = []
        if data.get('organizer') and not CANCELLATION_ONLY.fullmatch(data['organizer']):
            parts.append(f"주최: {data['organizer']}")
        if data.get('phone') and not PLACEHOLDER_PHONE.fullmatch(data['phone'].strip()):
            parts.append(f"연락처: {data['phone']}")
        return '\n'.join(parts)

    @staticmethod
    def _merged_listing(data: dict[str, Any]) -> Race | None:
        external_id = data.get('external_id') or data.get('race_no')
        return merged_source_race(
            source_url=data.get('source_url'),
            external_id=str(external_id) if external_id else None,
            source='crawl',
            race_date=data.get('race_date'),
        )

    @transaction.atomic
    def save_race(self, data: dict[str, Any]) -> dict[str, Any]:
        existing = Race.objects.select_for_update().filter(source_url=data['source_url']).first()
        if not existing:
            merged = self._merged_listing(data)
            if merged:
                return {'status': 'skipped', 'race': merged, 'reason': 'merged_duplicate_source'}
        if not existing:
            existing = self._find_by_title_and_date(data.get('title'), data.get('race_date'))
        race_data: dict[str, Any] = {
            'title': data['title'],
            'sport': 'running',
            'race_date': data['race_date'],
            'location': data['location'],
            'region': data['region'],
            'distances': data['distances'],
            'official_url': data['official_url'],
            'source': 'crawl',
            'source_url': data['source_url'],
            'description': self.build_description(data),
        }
        return self._save_race_record(existing, race_data, detailed=False)

    @transaction.atomic
    def save_detailed_race(self, data: dict[str, Any]) -> dict[str, Any]:
        external_id = data.get('external_id') or data.get('race_no')
        existing = None
        if external_id:
            existing = Race.objects.select_for_update().filter(
                source='crawl', external_id=str(external_id),
            ).first()
        if not existing and data.get('source_url'):
            existing = Race.objects.select_for_update().filter(source_url=data['source_url']).first()
        if not existing:
            merged = self._merged_listing(data)
            if merged:
                return {'status': 'skipped', 'race': merged, 'reason': 'merged_duplicate_source'}
        if not existing:
            existing = self._find_by_title_and_date(data.get('title'), data.get('race_date'))

        if data.get('_detail_failed') and existing:
            return {'status': 'skipped', 'race': existing, 'reason': 'detail_crawl_failed'}

        race_data: dict[str, Any] = {
            'title': data.get('title', ''),
            'sport': 'running',
            'race_date': data.get('race_date'),
            'start_time': data.get('start_time'),
            'location': data.get('location', ''),
            'address': data.get('address'),
            'latitude': data.get('latitude'),
            'longitude': data.get('longitude'),
            'region': data.get('region', '기타'),
            'distances': data.get('distances', []),
            'registration_start': data.get('registration_start'),
            'registration_end': data.get('registration_end'),
            'official_url': data.get('official_url'),
            'source': 'crawl',
            'source_url': data.get('source_url'),
            'external_id': str(external_id) if external_id else None,
            'description': data.get('description'),
            'organizer': data.get('organizer'),
            'organizer_contact': data.get('organizer_contact'),
            'organizer_email': data.get('organizer_email'),
        }
        # Validate the resulting pair even if only one date was present on the page.
        start, end = race_data['registration_start'], race_data['registration_end']
        proposed_start = start or (existing.registration_start if existing is not None else None)
        proposed_end = end or (existing.registration_end if existing is not None else None)
        review = None
        problem = ''
        event_date = race_data['race_date'] or (existing.race_date if existing is not None else None)
        # A reused listing may advertise a new date and a valid signup period
        # for another event. Compare it with the protected event as well.
        if existing and existing.is_field_locked('race_date'):
            event_date = min(event_date, existing.race_end_date or existing.race_date) if event_date else existing.race_date
        if data.get('_invalid_registration'):
            problem = '원문 접수 날짜 또는 기간 구분이 불분명해'
        elif (start or end) and (boundary := proposed_end or proposed_start):
            if proposed_start and proposed_end and proposed_end < proposed_start:
                problem = f'접수 마감일({proposed_end})이 시작일({proposed_start})보다 빨라'
            elif event_date and boundary > event_date:
                problem = f'접수 기간({proposed_start} ~ {proposed_end})이 대회일보다 늦어'
        if problem:
            review = {
                'title': race_data['title'], 'discipline': race_data['sport'],
                'event_date': str(race_data['race_date']), 'source_url': race_data['source_url'],
                'reason': f'{problem} 두 날짜 모두 반영하지 않았습니다.',
            }
            logger.warning('Ignoring invalid Roadrun registration period for %s: %s to %s', external_id, start, end)
            # Missing values are not observations. In particular they cannot withdraw a prior proposal.
            race_data['registration_start'] = race_data['registration_end'] = None
        result = self._save_race_record(existing, race_data, detailed=True)
        if review and not result.get('review'):
            result['review'] = review
        return result

    def _save_race_record(self, existing: Race | None, race_data: dict[str, Any], detailed: bool) -> dict[str, Any]:
        if existing and not existing.auto_update_enabled:
            return {'status': 'skipped', 'race': existing, 'reason': 'auto_update_disabled'}

        # The surviving listing can also replay the old programme. Do not
        # mix its venue, courses or registration window into the final race.
        incoming_day = race_data.get('race_date')
        if existing and incoming_day and incoming_day < existing.race_date and (
            owner(existing, 'race_date') in {'admin', 'official', 'official_notice'}
            or existing.legacy_aliases.exclude(source_race_id=existing.pk).exists()
        ):
            log_conflict(existing, 'race_date', incoming_day, 'roadrun', race_data.get('source_url'))
            return {'status': 'skipped', 'race': existing, 'reason': 'superseded_schedule'}

        title = (race_data['title'] or '').strip()
        if missing_race_text(race_data.get('description')):
            race_data['description'] = None
        cancellation = bool(CANCELLATION_ONLY.fullmatch(title))
        same_source = bool(existing and (
            (existing.source_url and existing.source_url == race_data.get('source_url'))
            or (existing.source == 'crawl' and existing.external_id and existing.external_id == race_data.get('external_id'))
        ))
        cancelled_notice = has_cancellation_notice(title, race_data.get('description'))
        missing_title = missing_race_text(title) or re.fullmatch(r'수정[\s-]*중', title)
        if missing_title or (cancellation and (not existing or existing.race_date != race_data['race_date'])):
            # A date or a status alone is not enough to identify a race.
            return {
                'status': 'skipped', 'race': existing, 'reason': 'missing_identity',
                'review': {
                    'title': existing.title if existing else title, 'discipline': race_data['sport'],
                    'event_date': str(race_data['race_date']), 'source_url': race_data['source_url'],
                    'reason': '대회명을 확인할 수 없어 반영하지 않았습니다. 원문과 기존 일정을 대조해 주세요.',
                },
            }

        for field in ('location', 'address', 'organizer', 'organizer_contact'):
            value = race_data.get(field) or ''
            if (CANCELLATION_ONLY.fullmatch(value)
                    or (field == 'organizer_contact' and PLACEHOLDER_PHONE.fullmatch(value.strip()))):
                race_data[field] = '' if field == 'location' else None

        event_date = race_data['race_date'] or (existing.race_date if existing is not None else None)
        year_mismatch = event_date and title_year_mismatch(title, event_date)
        venue = race_data['location'] or (existing and existing.location) or ''
        venue_region = self.detect_region(venue)
        region_mismatch = (venue_region != '기타' and race_data['region'] in REGIONS
                           and venue_region != race_data['region'])
        conflict = not cancellation and (year_mismatch or region_mismatch)
        if not existing and conflict:
            return {
                'status': 'skipped', 'race': None, 'reason': 'conflicting_identity',
                'review': {
                    'title': title, 'discipline': race_data['sport'],
                    'event_date': str(event_date), 'source_url': race_data['source_url'],
                    'reason': '대회명과 개최 연도 또는 대회장과 지역이 일치하지 않습니다.',
                },
            }

        if existing:
            observed = {key: value for key, value in race_data.items() if self._observed(key, value)}
            status_review = (existing.organizer_review or {}).get('status')
            if status_review and existing.pending_changes.filter(
                pk=status_review, field_name='status', new_value='cancelled', source='organizer', status='pending',
            ).exists():
                # Do not let an old listing invalidate a cancellation's identity or fill
                # any still-empty registration fields while an editor is deciding.
                if not cancelled_notice and same_source:
                    for name, diff in self._get_changes(existing, observed, detailed=detailed).items():
                        log_conflict(existing, name, diff['new'], 'roadrun', race_data.get('source_url'), status_review)
                return {'status': 'skipped', 'race': existing, 'reason': 'cancellation_pending'}
            if cancelled_notice:
                # A suffix in the title or a sentence in the description also changes
                # computed_status. Never persist either as a shortcut to cancellation.
                original = self._normalize_title(existing.title)
                incoming = self._normalize_title(title)
                matches = (cancellation or incoming == original or (
                    incoming.startswith(original) and CANCELLATION_ONLY.fullmatch(incoming[len(original):])
                ))
                if not same_source or not matches or existing.race_date != event_date:
                    if (same_source and not existing.verified_at and not existing.schedule_under_review
                            and owner(existing, 'title') in {'', 'roadrun'}):
                        existing.schedule_under_review = True
                        existing.save(update_fields=['schedule_under_review', 'updated_at'])
                    return {'status': 'skipped', 'race': existing, 'applied_changes': {},
                            'review': {'title': title, 'discipline': existing.sport, 'event_date': str(event_date),
                                       'source_url': race_data.get('source_url'), 'reason': '취소 공지의 대회를 확인해 주세요.'}}
                if existing.computed_status == 'cancelled':
                    return {'status': 'skipped', 'race': existing}
                changes = {'status': {'old': existing.status, 'new': 'cancelled'}}
            else:
                changes = self._get_changes(existing, observed, detailed=detailed)
                if not same_source and existing.source == 'crawl' and changes:
                    # A second listing may represent a second signup window.
                    # No approval link should overwrite the first listing's.
                    return {
                        'status': 'skipped', 'race': existing, 'reason': 'possible_duplicate',
                        'review': {
                            'title': title, 'discipline': existing.sport,
                            'event_date': str(event_date), 'source_url': race_data['source_url'],
                            'reason': '같은 날 비슷한 이름의 대회가 있습니다. 주최 측과 접수 기간을 확인해 주세요.',
                        },
                    }
                elif not same_source:
                    # Never replace another organizer's website or course details.
                    changes = {field: diff for field, diff in changes.items() if field in REGISTRATION_FIELDS}
            identity_changed = (
                conflict or 'title' in changes
                or ('region' in changes and bool({'race_date', 'location'}.intersection(changes)))
            )
            if (identity_changed and same_source and existing.source == 'crawl'
                    and not existing.verified_at and not existing.schedule_under_review
                    and owner(existing, 'title') not in {'official', 'official_notice', 'admin'}):
                existing.schedule_under_review = True
                existing.save(update_fields=['schedule_under_review', 'updated_at'])
            if same_source and not identity_changed and not cancelled_notice:
                matched = (set(observed) & set(Race.CRAWLER_TRACKED_FIELDS)) - changes.keys()
                if observed.get('distances') != existing.distances:
                    matched.discard('distances')
                remember(existing, matched, 'roadrun', race_data.get('source_url'))
            if not changes:
                return {'status': 'skipped', 'race': existing}

            pending_fields = {item.field_name: item for item in existing.pending_changes.filter(status='pending')}
            locked_fields = existing.locked_fields or []
            allowed_changes: dict[str, Any] = {}
            pending_changes: dict[str, Any] = {}
            dates = {field: observed[field] for field in REGISTRATION_FIELDS.intersection(changes)}
            fill_dates = (same_source and existing.source == 'crawl'
                          and not {'title', 'race_date', 'location'}.intersection(changes)
                          and can_fill_registration(existing, dates))

            for field, change in changes.items():
                pending = pending_fields.get(field)
                # A single official review can cover a group of values (both ends of a
                # registration window, or a period event with phases and team details).
                if not pending and existing.registration_review and field in {*REGISTRATION_FIELDS, 'registration_end_time', 'status'}:
                    pending = next((p for name, p in pending_fields.items()
                                    if name in (existing.organizer_review or {}) and p.source == 'organizer'
                                    and name in {*REGISTRATION_FIELDS, 'registration_end_time', 'status'}), None)
                if not pending and 'period_race' in pending_fields:
                    from .period_races import AFFECTED
                    if field in (*AFFECTED, 'status', 'race_date', 'title', 'location', 'official_url'):
                        pending = pending_fields['period_race']
                source = owner(existing, field)
                if pending or (not cancelled_notice and source in {'official', 'official_notice', 'admin'}
                               and not existing.is_field_locked(field)):
                    if not pending or pending.new_value != self._serialize_pending_value(change['new']):
                        log_conflict(existing, field, change['new'], 'roadrun', race_data.get('source_url'),
                                     pending.pk if pending else None)
                    continue
                protected = (cancelled_notice or identity_changed or field in locked_fields
                             or (field in {'start_time', 'official_url'} and bool(change['old']))
                             or (field == 'distances' and bool(existing.distances))
                             or existing.schedule_under_review or (existing.verified_at and field != 'description')
                             or (field in self.CRITICAL_FIELDS and not (fill_dates and field in dates)))
                if protected:
                    if self._queue_change(existing, field, change['old'], change['new']):
                        pending_changes[field] = change
                else:
                    allowed_changes[field] = change

            if not allowed_changes and not pending_changes:
                return {'status': 'skipped', 'race': existing}
            if allowed_changes:
                update_fields = []
                for field in allowed_changes:
                    setattr(existing, field, race_data.get(field))
                    update_fields.append(field)
                existing.save(update_fields=update_fields + ['updated_at'])
                remember(existing, update_fields, 'roadrun', race_data.get('source_url'))

            return {
                'status': 'updated' if allowed_changes else 'pending',
                'race': existing,
                'applied_changes': allowed_changes,
                'pending_changes': pending_changes,
            }

        if cancelled_notice:
            return {'status': 'skipped', 'race': None, 'reason': 'unmatched_cancellation',
                    'review': {'title': title, 'discipline': race_data['sport'], 'event_date': str(event_date),
                               'source_url': race_data.get('source_url'), 'reason': '취소 공지의 대회를 확인해 주세요.'}}
        if re.search(r'(?:트레일(?:레이스|런|러닝)?|\btrail(?:run(?:ning)?|race)?)(?![가-힣a-z])', title, re.I):
            race_data['sport'] = 'trail_running'
        create_data: dict[str, Any] = {
            **race_data,
            'slug': Race.generate_unique_slug(race_data['title']),
        }
        race = Race.objects.create(**create_data)
        fields = [field for field in Race.CRAWLER_TRACKED_FIELDS if self._observed(field, race_data.get(field))]
        remember(race, fields, 'roadrun', race.source_url)
        if race.official_url and not is_roadrun(race.official_url) and race.computed_status not in {'cancelled', 'finished'}:
            from celery import current_app
            transaction.on_commit(
                lambda: current_app.send_task('crawler.enrich', kwargs={'race_ids': [race.pk]}, queue='crawler'),
                robust=True,
            )
        return {'status': 'created', 'race': race}

    def _get_changes(self, existing: Race, new_data: dict[str, Any], detailed: bool = False) -> dict[str, Any]:
        changes: dict[str, Any] = {}
        compare_fields = [
            'title',
            'race_date',
            'location',
            'region',
            'official_url',
            'description',
        ]
        if detailed:
            compare_fields = [
                'title',
                'race_date',
                'start_time',
                'location',
                'address',
                'latitude',
                'longitude',
                'region',
                'registration_start',
                'registration_end',
                'official_url',
                'description',
                'organizer',
                'organizer_contact',
                'organizer_email',
            ]

        for field in compare_fields:
            if field not in new_data:
                continue
            old_value = self._normalize_for_compare(getattr(existing, field))
            new_value = self._normalize_for_compare(new_data[field])
            if isinstance(old_value, str) and isinstance(new_value, str):
                if old_value.split() == new_value.split():
                    continue
                if (field in ('title', 'location', 'address')
                        and self._normalize_title(old_value) == self._normalize_title(new_value)):
                    continue
            if old_value != new_value:
                changes[field] = {'old': old_value, 'new': new_value}

        if 'distances' in new_data:
            courses = self._distance_change(existing.distances, new_data['distances'])
            if courses is not None:
                changes['distances'] = {'old': existing.distances, 'new': courses}

        return changes

    @staticmethod
    def _distance_change(previous: Any, incoming: Any) -> list[dict[str, Any]] | None:
        """Merge only observed attributes. Match waves before comparing course metadata."""
        def rows(value: Any) -> list[dict[str, Any]]:
            return [
                {'name': item} if isinstance(item, str) else item
                for item in (value or [])
                if (isinstance(item, str) and item.strip()) or (isinstance(item, dict) and item.get('name'))
            ]

        # Work on copies so the stored JSON remains a reliable approval baseline.
        original_order = [row.copy() for row in rows(previous)]
        remaining = original_order.copy()
        courses = rows(incoming)
        if not courses:
            return None
        merged = []
        changed = False
        fees_only = True
        for course in courses:
            matches = [item for item in remaining if item['name'] == course['name']]
            aliases = [item for item in remaining if matches_label(item['name'], course['name'])] if not matches else []
            if aliases:
                # A bare distance is not a new category. Resolve a named wave
                # only by its own departure, never by position in the scrape.
                start = course.get('start_time')
                candidates = [item for item in aliases if not start or departure(item) == start]
                if len(candidates) != 1:
                    continue
                wave = candidates[0]
                remaining.remove(wave)
                merged.append(wave)
                if course.get('fee') is not None and course['fee'] != wave.get('fee'):
                    wave['fee'] = course['fee']
                    changed = True
                continue
            if (len(matches) > 1 and not course.get('start_time')
                    and sum(item['name'] == course['name'] for item in courses) == 1):
                # The list view may only mention a distance once, even when
                # the detailed page has several departures for that distance.
                merged.extend(matches)
                for item in matches:
                    remaining.remove(item)
                continue
            # Reserve exact matches for other starts before matching a changed
            # wave. Never pair the 11:00 fee with the 08:00 course on reorder.
            starts = {item.get('start_time') for item in courses if item['name'] == course['name']}
            unassigned = [item for item in matches if item.get('start_time') not in starts]
            fallback = unassigned[0] if len(unassigned) == 1 else None
            base = next((item for item in matches if item.get('start_time') == course.get('start_time')), fallback)
            if base is None:
                original_order.append(course)
                merged.append(course)
                changed = True
                fees_only = False
                continue
            remaining.remove(base)
            for field in ('distance_meter', 'start_time', 'fee', 'cutoff'):
                value = course.get(field)
                if value is not None and str(value).strip() and base.get(field) != value:
                    base[field] = value
                    changed = True
                    if field != 'fee':
                        fees_only = False
            merged.append(base)
        # Absence from one scrape is never evidence of a removal. A fee
        # change for a single course must leave other courses and waves intact.
        if not changed:
            return None
        # A protected fee correction must retain the original wave order.
        return original_order if remaining or fees_only else merged

    @staticmethod
    def _observed(field: str, value: Any) -> bool:
        if field == 'distances':
            return bool(Race.distance_names(value or []))
        if isinstance(value, str):
            return bool(value.strip()) and not (field == 'region' and value.strip() == '기타')
        return value is not None

    def _queue_change(self, race: Race, field_name: str, old_value: Any, new_value: Any) -> bool:
        if race.is_field_locked(field_name) and field_name != 'distances' and old_value not in (None, ''):
            return False
        old, new = self._serialize_pending_value(old_value), self._serialize_pending_value(new_value)
        if race.pending_changes.filter(field_name=field_name, old_value=old, new_value=new, status='rejected').exists():
            return False
        race.pending_changes.create(field_name=field_name, old_value=old, new_value=new, source='roadrun')
        return True

    @batch_listing_changes()
    def _persist_races(
        self,
        races: list[dict[str, Any]],
        save_func: Callable[[dict[str, Any]], dict[str, Any]],
        log_message: str,
    ) -> dict[str, Any]:
        created = 0
        updated = 0
        skipped = 0
        failures: list[Exception] = []
        created_races = []
        updated_races = []
        review = []

        metrics: dict[str, Counter[str]] = {}
        for race_data in races:
            try:
                result = save_func(race_data)
            except Exception as exc:
                logger.exception('Race save failed', extra={'race_no': race_data.get('race_no')})
                failures.append(exc)
                continue
            sport = getattr(result.get('race'), 'sport', None) or race_data.get('sport') or 'unknown'
            stats = metrics.setdefault(sport, Counter())
            stats['found'] += 1
            stats[result['status']] += 1
            if result.get('review') or result.get('pending_changes') or result['status'] == 'pending':
                stats['review'] += 1
            if result.get('review'):
                review.append(result['review'])
            if result['status'] == 'created':
                created += 1
                created_races.append(result['race'])
            elif result['status'] == 'updated':
                updated += 1
                updated_races.append(result)
            else:
                skipped += 1

        for sport, stats in metrics.items():
            logger.info('race_crawl source=roadrun sport=%s found=%d created=%d updated=%d review=%d',
                        sport, stats['found'], stats['created'], stats['updated'], stats['review'])
        logger.info(
            log_message,
            extra={'total': len(races), 'created_count': created, 'updated_count': updated, 'skipped_count': skipped},
        )
        if failures:
            # Every other race is saved by now; the run itself still has to end as failed.
            raise failures[0]
        return {
            'success': True,
            'total': len(races),
            'created': created,
            'updated': updated,
            'skipped': skipped,
            'createdRaces': created_races,
            'updatedRaces': updated_races,
            'review': review,
        }

    def _fetch_list_html(self, year: int, month: int | None) -> str:
        response = httpx.post(
            self.SOURCE_URL,
            data={
                'syear_key': year,
                'smonth_key': month or '',
                'course1_key': '',
                'syoil_key': '',
                'take_key': '',
                'area_key': '',
                'search_f': '',
                'search_k': '',
            },
            timeout=30,
            verify=False,
        )
        if response.status_code >= 400:
            logger.error('Marathon crawl failed', extra={'status': response.status_code})
            raise RuntimeError('HTTP request failed')
        return self._decode_body(response.content)

    def _decode_body(self, content: bytes) -> str:
        return content.decode('cp949', errors='replace')

    def _clean_html_text(self, value: str) -> str:
        text = re.sub(r'<br\s*/?>', ' ', value, flags=re.IGNORECASE)
        text = re.sub(r'<[^>]+>', '', text)
        text = text.replace('&nbsp;', ' ')
        return re.sub(r'\s+', ' ', text).strip()

    def _dedupe_by_title_and_date(self, races: list[dict[str, Any]]) -> list[dict[str, Any]]:
        # 날짜가 다른 동명 대회는 보존하고, 같은 날 중복 등록된 건은 마지막 항목을 쓴다.
        seen = set()
        deduped = []
        for race in reversed(races):
            norm = self._normalize_title(race.get('title'))
            key = (norm, race['race_date'])
            if norm and not CANCELLATION_ONLY.fullmatch(norm) and key in seen:
                logger.info(
                    'Marathon crawl deduped duplicate title and date',
                    extra={'race_no': race.get('race_no'), 'title': race.get('title')},
                )
                continue
            seen.add(key)
            deduped.append(race)
        deduped.reverse()
        return deduped

    def _find_by_title_and_date(self, title: Any, race_date: date | None) -> Race | None:
        norm = self._normalize_title(title)
        if not norm or not race_date or CANCELLATION_ONLY.fullmatch(norm):
            return None
        # Editions often get a second listing with an optional year or 대회
        # suffix. Never merge participant data or replace a primary source here.
        year = str(race_date.year)

        def event_name(name: str) -> str:
            return name.removeprefix(year + '년').removeprefix(year).removesuffix('대회')

        key = event_name(norm)
        candidate = None
        for race in Race.objects.select_for_update().filter(
            race_date=race_date, sport__in=('running', 'trail_running'),
        ).order_by('pk'):
            other = self._normalize_title(race.title)
            if other == norm:
                return race
            if len(key) >= 6 and event_name(other) == key:
                candidate = race
        return candidate

    @staticmethod
    def _normalize_title(title: Any) -> str:
        if not title:
            return ''
        return re.sub(r'\s+', '', str(title)).lower()

    def _normalize_for_compare(self, value: Any) -> Any:
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, dt_time):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value.normalize())
        return value

    def _serialize_pending_value(self, value: Any) -> Any:
        if isinstance(value, (list, dict)):
            return json.dumps(value, ensure_ascii=False)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, dt_time):
            return value.isoformat()
        if isinstance(value, Decimal):
            return str(value)
        return value
