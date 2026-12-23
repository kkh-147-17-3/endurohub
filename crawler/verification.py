"""Explicitly labelled organizer facts. Keep verbatim evidence with each observation."""
import re
from datetime import date
from typing import Literal

import requests
from pydantic import BaseModel

from . import extraction_api
from .timeline import DATE, Milestone, PROMPT, STAMP, parse_stamp, proposals, valid_date
from .timeline_sources import collect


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


def labelled(body):
    labels = list(LABEL.finditer(body))
    for index, match in enumerate(labels):
        field = LABELS.get(''.join(match[1].split()))
        if not field:
            continue
        stop = labels[index + 1].start() if index + 1 < len(labels) else len(body)
        evidence = body[match.start():stop].strip()
        raw = body[match.end():stop].strip()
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
    for url, body, images in docs:
        facts = list(labelled(body))
        days = {v for k, v, _ in facts if k == 'race_date'}
        names = [''.join(v.split()).casefold() for k, v, _ in facts if k == 'title']
        named = title and all(title in name for name in names or [''.join(body.split()).casefold()])
        if named and (race.get('scheduleUnderReview') or (days and days != {race['raceDate']})):
            for field, value, evidence in facts:
                if field == 'race_date' and int(value[:4]) in race.get('years', [int(race['raceDate'][:4])]):
                    fields.append(dict(source=url, field=field, value=value, evidence=evidence, review_only=True))
            issues.append(dict(source_url=url, message='개최일 확인 필요'))
            continue
        if (not named
                or not any(parse_stamp(m[0])[0].isoformat() == race['raceDate']
                           for m in re.finditer(DATE, body) if valid_date(m[0]))):
            issues.append(dict(source_url=url, message='대회명 또는 회차 확인 필요'))
            continue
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
                notice = read_notice(race, body, images)
                notices[url] = notice
                for fact in notice.fields:
                    if not images and fact.evidence not in body:
                        issues.append(dict(source_url=url, message='원문 근거 불일치'))
                        continue
                    data = fact.model_dump(mode='json')
                    if not any(row['field'] == fact.field and row['value'] == data['value'] for row in fields):
                        fields.append(dict(source=url, review_only=True, **data))
            except Exception as exc:
                issues.append(dict(source_url=url, message=type(exc).__name__))
        events.extend(proposals(race, [doc for doc in docs if doc[0] in notices], issues, notices=notices))
    for index, event in enumerate(events):
        if event['kind'] in ('open', 'close') and not event['course'] and not event['phase']:
            field = 'registration_start' if event['kind'] == 'open' else 'registration_end'
            fields.append(dict(field=field, value=event['day'], source=event['source'],
                               evidence=event['evidence'], review_only=index >= explicit_count or event['source'] not in confirmed))
    return dict(pages=len(docs), fields=fields, events=events, issues=issues)
