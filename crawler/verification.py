"""Explicitly labelled organizer facts. Keep verbatim evidence with each observation."""
import logging
import re
from datetime import date
from typing import Literal

import requests
from pydantic import BaseModel

from . import config, extraction_api
from .identity import course_section
from .timeline import DATE, Milestone, PROMPT, STAMP, parse_stamp, proposals, valid_date
from .timeline_sources import collect_registered as collect

logger = logging.getLogger("marathon_crawler")


class Course(BaseModel):
    name: str
    fee: int | None


class Fact(BaseModel):
    field: Literal['title', 'location', 'address', 'organizer', 'description', 'start_time',
                   'race_end_date', 'distances']
    value: str | list[Course]
    evidence: str


class OfficialNotice(BaseModel):
    title: str
    race_date: date
    fields: list[Fact]
    events: list[Milestone]


def read_notice(race, body, images):
    prompt = (PROMPT + '\n대회 요강의 명시된 항목도 fields에 포함한다. 날짜는 YYYY-MM-DD, 시각은 HH:MM, '
              'distances는 코스명과 원 단위 참가비 목록이다. 단일 출발 시각만 start_time에 기록한다. '
              '근거 없는 필드는 생략하고 문서에 인쇄된 대회명과 개최일을 그대로 보고한다.\n'
              f"대상 {race['title']} ({race['raceDate']})\n{body}")
    notice = extraction_api._extract(prompt, OfficialNotice, images)
    if (notice.race_date.isoformat() != race['raceDate']
            or ''.join(notice.title.split()) != ''.join(race['title'].split())):
        raise ValueError('다른 대회 또는 회차')
    return notice


LABELS = {
    '대회명': 'title', '행사명': 'title', '대회일': 'race_date', '대회일시': 'race_date',
    '개최일': 'race_date', '대회기간': 'race_date', '행사일시': 'race_date',
    '대회장소': 'location', '장소': 'location', '개최장소': 'location',
    '상세주소': 'address', '주소': 'address', '주최': 'organizer', '주최사': 'organizer',
    '출발시간': 'start_time', '출발시각': 'start_time',
    '종목': 'distances', '참가비': 'distances', '참가종목': 'distances',
    '대회소개': 'description',
}
BOUNDARIES = list(LABELS) + [
    '승인', '주관', '후원', '문의', '접수기간', '신청기간', '모집기간', '접수', '신청', '참가자격',
    '참가대상', '모집인원', '참가인원', '코스', '일시', '일정', '집결시간', '기념품', '접수방법',
]
LABEL = re.compile(r'(?<!\S)(' + '|'.join(r'\s*'.join(word) for word in BOUNDARIES) + r')(?:\s*[:：]\s*|\s+)')
COURSE = re.compile(r'(하프(?:코스)?|풀(?:코스)?|[0-9]+(?:\.[0-9]+)?\s*(?:km?|m))\s*[:(]?\s*([\d,]+)\s*원', re.I)


# Only split the venue, so unrelated fields retain their original boundaries.
VENUE_END = re.compile(
    r'\s+(?:대회\s*종목|주최\s*[/·]|탈의\s*및|접수\s*일정|모집\s+총|행사장\s*안내|'
    r'참가\s*신청|집결\s+\d{1,2}:\d{2}|'
    r'카카오톡\s*문의|대회일정/|※|■|주차\s+|[0-9]+\.\s+탈의|[\u200b]+|[*]\s*교통)'
)
NOT_VENUE = re.compile(
    r'^(?:시\s*간|출발\s*[:：]|및\s|사용\s*불허|셔틀버스\s*운행|대회\s*홈페이지에서\s*확인)|'
    r'[*]\s*(?:풀|하프|[0-9]+\s*km)\s*코스', re.I,
)


def labelled(body):
    body = re.split(r'\bcopyright\s*(?:\(c\)|©)', body, maxsplit=1, flags=re.I)[0]
    labels = list(LABEL.finditer(body))
    for index, match in enumerate(labels):
        field = LABELS.get(''.join(match[1].split()))
        if not field:
            continue
        stop = labels[index + 1].start() if index + 1 < len(labels) else len(body)
        if field == 'location' and re.match(r'코스\s+일원\b', body[stop:]):
            stop = labels[index + 2].start() if index + 2 < len(labels) else len(body)
        evidence = body[match.start():stop].rstrip().removesuffix('○').rstrip()
        raw = body[match.end():stop].strip().removesuffix('○').rstrip()
        if field == 'address' and raw in {'검색', '검색하기', '찾기'}:
            continue
        if field == 'address' and raw.endswith(' ✕'):
            raw = raw[:-2].rstrip()
            evidence = evidence[:-2].rstrip()
        if field == 'organizer' and re.match(r'측(?:은|이|의|에서|으로|과|에|\s)', raw):
            continue
        if field == 'location':
            raw = VENUE_END.split(raw, maxsplit=1)[0].strip(' ·•★\t\r\n')
            # A repeated venue in a following sentence describes how to get there.
            raw = re.sub(r'(\S{3,30})\s+.{0,50}\1에서\s+출발합니다\.?$', r'\1', raw)
            if NOT_VENUE.search(raw) or len(raw) > 100:
                continue
            evidence = body[match.start():body.index(raw, match.end()) + len(raw)]
        if not raw or len(evidence) > 800:
            continue
        if field == 'race_date':
            dates = list(re.finditer(STAMP, raw))
            if dates and valid_date(dates[0][0]):
                yield field, parse_stamp(dates[0][0])[0].isoformat(), evidence
                if len(dates) == 2 and valid_date(dates[1][0]) and re.fullmatch(
                        r'\s*(?:~|～|–|-|부터)\s*', raw[dates[0].end():dates[1].start()]):
                    yield 'race_end_date', parse_stamp(dates[1][0])[0].isoformat(), evidence
        elif field == 'distances':
            courses = [dict(name=m[1], fee=int(m[2].replace(',', ''))) for m in COURSE.finditer(raw)]
            if courses:
                yield field, courses, evidence
        elif field == 'start_time':
            if re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d', raw):
                yield field, raw, evidence
        else:
            yield field, raw, evidence


def schedule_table_day(race, body):
    """Only use a unique row in the organizer's title/distance/race-day/deadline table."""
    _, header, table = body.partition('대회명 참가종목 대회일 마감일')
    if not header:
        return None
    year, _, name = race['title'].partition(' ')
    if not re.fullmatch(r'20\d\d', year):
        year, name = '', race['title']
    pattern = (r'(?:^|\d{8})\s+(' + re.escape(name)
               + r'(?:\s+\d+(?:\.\d+)?km)+\s+(\d{8})\s+\d{8})(?=\s|$)')
    matches = list(re.finditer(pattern, table, re.I))
    if len(matches) != 1:
        return None
    evidence, stamp = matches[0].groups()
    if year and not stamp.startswith(year):
        return None
    try:
        day = date(int(stamp[:4]), int(stamp[4:6]), int(stamp[6:]))
    except ValueError:
        return None
    if day.year in race.get('years', [int(race['raceDate'][:4])]):
        return dict(field='race_date', value=day.isoformat(), evidence=evidence, review_only=True)
    return None


def verify(race):
    issues, docs, fields = [], [], []
    root = race.get('officialUrl') or ''
    try:
        docs.extend(collect(root, issues, media=bool(race.get('llm'))))
    except (ValueError, OSError, requests.RequestException) as exc:
        message = str(exc)[:120] if isinstance(exc, ValueError) else type(exc).__name__
        issues.append(dict(source_url=root, message=message))
    if not docs and not issues:
        issues.append(dict(source_url=root, message='본문 없음'))
    matched = []
    confirmed = set()
    title = ''.join(race['title'].split()).casefold()
    for url, body, _ in docs:
        compact = ''.join(body.split()).casefold()
        if title and title in compact and '대회개최취소안내' in compact:
            issues.append(dict(source_url=url, message='대회 개최 취소 공지 확인 필요'))
            return dict(pages=len(docs), fields=[], events=[], issues=issues)
    for url, body, images in docs:
        if race.get('scheduleUnderReview') and (row := schedule_table_day(race, body)):
            fields.append(dict(source=url, **row))
            issues.append(dict(source_url=url, message='개최일 확인 필요'))
            continue
        facts = list(labelled(body))
        section = course_section(race, body)
        if section != body:
            facts = [fact for fact in facts if fact[0] != 'distances']
            facts.extend(fact for fact in labelled(section) if fact[0] == 'distances')
        days = {v for k, v, _ in facts if k == 'race_date'}
        names = [''.join(v.split()).casefold() for k, v, _ in facts if k == 'title']
        named = title and all(title in name for name in names or [''.join(body.split()).casefold()])
        if named and (race.get('scheduleUnderReview') or (days and days != {race['raceDate']})):
            if race.get('scheduleUnderReview') and not days and names == [title]:
                name_evidence = next(e for k, _, e in facts if k == 'title')
                after_title = body.partition(name_evidence)[2].lstrip()
                when = re.match(r'일\s*시(?:\s*[:：]\s*|\s+)(' + DATE + ')', after_title)
                if when and valid_date(when[1]):
                    facts.append(('race_date', parse_stamp(when[1])[0].isoformat(), when[0]))
            for field, value, evidence in facts:
                if field == 'race_date' and int(value[:4]) in race.get('years', [int(race['raceDate'][:4])]):
                    fields.append(dict(source=url, field=field, value=value, evidence=evidence, review_only=True))
            issues.append(dict(source_url=url, message='개최일 확인 필요'))
            continue
        dates = {parse_stamp(m[0])[0].isoformat() for m in re.finditer(DATE, body) if valid_date(m[0])}
        if not named or race['raceDate'] not in dates:
            issues.append(dict(source_url=url, message='대회명 또는 회차 확인 필요'))
            continue
        # A calendar can mention our race and date alongside unrelated events.
        locations = {value for field, value, _ in facts if field == 'location'}
        course_gathering = re.search(r'(?:풀|하프|\d+\s*km)\s*코스\s*[-:：]\s*집결', body, re.I)
        if (len(locations) > 1 and len(dates) > 1) or (locations and course_gathering):
            issues.append(dict(source_url=url, message='대회 또는 종목별 장소 확인 필요'))
            facts = [fact for fact in facts if fact[0] != 'location']
        matched.append((url, body, images))
        if days == {race['raceDate']}:
            confirmed.add(url)
        for field, value, evidence in facts:
            fields.append(dict(source=url, field=field, value=value, evidence=evidence, review_only=url not in confirmed))
    events = list(proposals(race, matched, issues))
    explicit_count = len(events)
    if race.get('llm') and not race.get('scheduleUnderReview'):
        notices = {}
        for url, body, images in docs:
            try:
                section = course_section(race, body)
                notice = read_notice(race, section, images)
                notices[url] = notice
                for fact in notice.fields:
                    if fact.field == 'distances' and section != body and fact.evidence not in section:
                        continue
                    if not images and fact.evidence not in body:
                        issues.append(dict(source_url=url, message='원문 근거 불일치'))
                        continue
                    data = fact.model_dump(mode='json')
                    if not any(row['field'] == fact.field and row['value'] == data['value'] for row in fields):
                        fields.append(dict(source=url, review_only=True, **data))
            except Exception as exc:
                config.log_failure(logger, '공식 안내 판독 실패', exc)
                issues.append(dict(source_url=url, message=type(exc).__name__))
        events.extend(proposals(race, [doc for doc in docs if doc[0] in notices], issues, notices=notices))
    for index, event in enumerate(events):
        if event['kind'] in ('open', 'close') and not event['course'] and not event['phase']:
            field = 'registration_start' if event['kind'] == 'open' else 'registration_end'
            fields.append(dict(field=field, value=event['day'], source=event['source'],
                               evidence=event['evidence'], review_only=index >= explicit_count or event['source'] not in confirmed))
    return dict(pages=len(docs), fields=fields, events=events, issues=issues)
