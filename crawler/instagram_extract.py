"""Extract amateur race announcements or unconfirmed discovery leads from Instagram."""

import json
import re
import unicodedata
from datetime import date
from typing import Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, field_validator, model_validator

from .extraction_api import _DATA_ONLY, _extract

_AMATEUR = re.compile(
    r"아마추어|동호인|생활체육|동호회\s*(?:부문|부|참가)|일반\s*(?:부|참가|신청|인|시민)|누구나|비경쟁|"
    r"연령\s*(?:대|별|그룹)|에이지\s*그룹|만\s*\d+\s*세\s*이상|"
    r"\bamateur\b|\bage[\s-]*group\b|\bopen to (?:all|everyone)\b|\bgeneral public\b",
    re.IGNORECASE,
)
_EXCLUDED = re.compile(
    r"(?:일반\s*부|동호인\s*부|아마추어)(?:에는|의|은|는|이|가)?\s*(?:없|미운영|제외|참가\s*불가)"
)
UNKNOWN_ELIGIBILITY = "참가 자격 미확인"
_PRO_ONLY = re.compile(
    r"(?:엘리트|실업|전문|학생|등록|프로)\s*(?:등록\s*)?(?:선수|선수부|부)?\s*(?:만(?:\s|참가|출전|신청|참여|$)|전용)|"
    r"(?:국가|청소년)\s*대표\s*선발|(?:elite|professionals?)\s+only", re.I,
)
_NOT_RACE = re.compile(
    r"(?:클래스|레슨|훈련|밋업|정기런|번개런|크루원|회원|체험단|서포터즈)\s*(?:참가자\s*)?(?:모집|신청|접수)|"
    r"참가권\s*(?:증정|추첨|이벤트)|(?:회원|크루원)\s*(?:만|전용)",
)
_SCHEDULE_CHANGE = re.compile(r"(?:대회|개최|행사|일정|마라톤|레이스)\s*(?:일자|일시|일)?\s*(?:변경|취소(?!분)|연기)|postponed|cancelled", re.I)
_RECRUIT = re.compile(r"접수|신청|참가자\s*모집|추가\s*모집|티켓\s*(?:구매|판매|오픈)|매진|참가\s*마감|registration|sign\s*up|sold\s*out", re.I)
_ADDITIONAL = re.compile(r"취소\s*분|추가\s*(?:모집|티켓|접수|신청|판매)|재\s*접수|[2-9]차\s*(?:접수|모집)|reopen", re.I)
_STRICT = """주최자의 공식 공지만 대상으로 한다. 일반부, 동호인부, 연령대별 참가, 누구나 신청 가능한 공개 참가 자격 등 명시적인 아마추어 참가 근거가 없으면 제외한다."""
_DISCOVERY = f"""주최자와 인플루언서가 알린 대회를 찾아 운영자 검토용 후보로만 제시한다. 게시자를 주최자로 간주하지 않는다.
- 일반 참가 자격이 명시되지 않은 경우에도 명확한 대회 모집 문구가 있으면 포함하되 amateur_evidence에 정확히 '{UNKNOWN_ELIGIBILITY}'를 쓴다. 원문에 없는 자격은 만들지 않는다.
- event_evidence는 실제 대회 접수·모집·마감·변경을 확인할 수 있는 원문의 짧은 구절로 쓴다."""
_SYSTEM = """한국에서 열리는 아마추어 대회의 참가 모집·접수 변경 공지를 추출한다.
- category는 한국 개최 대회 공지(domestic), 해외 개최만 있는 글(overseas), 대회 무관(unrelated), 근거 부족(unknown) 중 하나다.
- 개최 국가를 게시자 국적으로 추정하지 않는다. 여러 대회를 소개하면 한국 개최 대회만 events에 포함한다.
- 앰버서더·봉사자·서포터즈 채용, 강연 홍보, 행사 사진 배포, 앱 광고만 있는 글은 unrelated다.
- 대회 일정 변경·연기·취소 공지도 국내 대회라면 보존한다. 취소분 재접수와 행사 취소를 구분한다.
- 미래 일정이나 과거 일정 여부는 추정하지 말고, 대회명과 연도를 포함한 실제 개최일을 자료에서 확인한다.
- 마라톤·로드러닝 대회(marathon), 트레일러닝 대회(trail_running), 철인3종(triathlon), 듀애슬론(duathlon), 아쿠아슬론(aquathlon), 경영·오픈워터 수영(swimming), 그란폰도·메디오폰도·로드·MTB 자전거 대회(cycling)만 추출한다.
- 듀애슬론은 달리기·사이클, 아쿠아슬론은 수영·달리기 종목이다. 단순 소개나 다른 종목만 적힌 글은 제외한다.
- 전문·등록 선수 전용 대회와 선발전은 제외한다. 엘리트 부문과 일반부를 함께 운영하는 경우 일반부만 다룬다.
- #광고·협찬도 실제 대회의 참가 모집·마감·추가 접수 정보가 있으면 포함한다. 단순 상품 광고, 참가권 추첨, 후기·결과, 인증 이벤트, 훈련·레슨·친목 모임, 크루 전용 모집은 제외한다.
- registration_phase는 일반 모집(general), 취소분·재접수·추가 모집(additional), 미확인(unknown) 중 하나다. 일반 마감 후 추가 모집이 시작되면 추가 모집의 접수 기간과 현재 상태만 추출한다.
- event_evidence는 개최일이나 참가대회임을 뒷받침하는 원문 한 구절, amateur_evidence는 일반 참가 자격을 명시하는 원문 한 구절을 각각 그대로 인용한다. 포스터라도 줄바꿈을 제외하면 원문을 바꾸지 않는다.
- 날짜는 YYYY-MM-DD로 반환하고, 개최일과 게시일 및 접수일을 구분한다. 연도를 자료에서 확인할 수 없으면 개최일을 지어내지 않는다. 종료일·장소·접수일·접수 URL이 불명확하면 null을 쓴다. 장소는 실제 개최지이며 개최일은 명시된 경기 당일 또는 행사 첫날이다.
- registration_status는 접수예정(upcoming), 접수중(open), 접수종료(closed), 정원 마감·매진(sold_out), 미확인(unknown) 중 하나다. 명시된 상태만 추출하고 접수일만으로 현재 상태를 계산하지 않는다. 예를 들어 '접수 마감일 5월 1일' 자체는 마감 상태 근거가 아니다.
- registration_status_evidence는 해당 상태가 명시된 원문 한 구절을 그대로 인용하며, 상태가 unknown이면 null이다. registration_url은 원문에서 확인되는 실제 절대 http(s) 신청 링크만 쓴다. 프로필 링크 안내에 주소가 없으면 null이다.
- 여러 대회가 명시되면 각각 추출한다. 게시물에 해당하는 대회가 없다면 events는 빈 목록이다.
"""


class RaceAnnouncement(BaseModel):
    title: str
    discipline: Literal["marathon", "trail_running", "triathlon", "duathlon", "aquathlon", "swimming", "cycling"]
    event_date: str
    event_end_date: str | None = None
    location: str | None = None
    registration_start: str | None = None
    registration_end: str | None = None
    registration_status: Literal["upcoming", "open", "closed", "sold_out", "unknown"] = "unknown"
    registration_phase: Literal["general", "additional", "unknown"] = "unknown"
    registration_url: str | None = None
    amateur_evidence: str
    event_evidence: str
    registration_status_evidence: str | None = None

    @field_validator("event_date", "event_end_date", "registration_start", "registration_end")
    @classmethod
    def check_iso_date(cls, value: str | None) -> str | None:
        if value is not None and date.fromisoformat(value).isoformat() != value:
            raise ValueError("date must use YYYY-MM-DD")
        return value

    @field_validator("title", "amateur_evidence", "event_evidence")
    @classmethod
    def non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("title and supporting evidence cannot be empty")
        return value.strip()

    @field_validator("location", "registration_status_evidence")
    @classmethod
    def empty_to_null(cls, value: str | None) -> str | None:
        return (value or "").strip() or None

    @field_validator("registration_url")
    @classmethod
    def validate_registration_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        parts = urlsplit(value)
        if (
            any(character.isspace() or ord(character) < 32 for character in value)
            or parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
        ):
            raise ValueError("registration URL must be a public HTTP(S) link")
        return value

    @model_validator(mode="after")
    def validate_date_order(self) -> Self:
        if self.event_end_date and self.event_end_date < self.event_date:
            raise ValueError("event end precedes event date")
        if self.registration_start and self.registration_end and self.registration_end < self.registration_start:
            raise ValueError("registration end precedes registration start")
        return self


class InstagramExtraction(BaseModel):
    events: list[RaceAnnouncement]
    # A separate decision for links without a date. Mixed posts keep domestic races only.
    category: Literal["domestic", "overseas", "unrelated", "unknown"] = Field(default_factory=lambda: "unknown")


def _normalize_text(value: str) -> str:
    return "".join(unicodedata.normalize("NFKC", value).casefold().split())


def _supported_by_source(event: RaceAnnouncement, caption: str, has_poster: bool) -> bool:
    eligibility = unicodedata.normalize("NFKC", event.amateur_evidence)
    if not _AMATEUR.search(eligibility) or _EXCLUDED.search(eligibility):
        return False
    return has_poster or all(
        _normalize_text(evidence) in caption for evidence in (event.amateur_evidence, event.event_evidence)
    )


def extract_announcement(caption: str, image: bytes | None = None) -> InstagramExtraction:
    """Read event fields and filter candidates without evidence of amateur participation."""
    return _parse(caption, image, discovery=False)


def extract_leads(caption: str, image: bytes | None = None) -> InstagramExtraction:
    """Collect leads for independent verification. No entry here is approval evidence."""
    return _parse(caption, image, discovery=True)


def _parse(caption: str, image: bytes | None, *, discovery: bool) -> InstagramExtraction:
    if not caption.strip() and image is None:
        return InstagramExtraction(events=[])

    policy = _DISCOVERY if discovery else _STRICT
    prompt = f"{_SYSTEM}\n{policy}\n{_DATA_ONLY}\n\n캡션(JSON 문자열)\n{json.dumps(caption, ensure_ascii=False)}"
    parsed = _extract(prompt, InstagramExtraction, image)
    if parsed.category in {"overseas", "unrelated"}:
        return InstagramExtraction(events=[], category=parsed.category)
    normalized_caption = _normalize_text(caption)
    events = []
    for event in parsed.events:
        evidence = f"{event.title} {event.event_evidence} {event.amateur_evidence}"
        if len(parsed.events) == 1:
            evidence += " " + caption
        if _PRO_ONLY.search(evidence) or _EXCLUDED.search(evidence) or _NOT_RACE.search(evidence):
            continue
        changes = {}
        if _ADDITIONAL.search(evidence):
            changes["registration_phase"] = "additional"
        if discovery:
            proof = event.event_evidence
            if image is None and (_normalize_text(proof) not in normalized_caption or event.event_date[:4] not in caption):
                continue
            # In a roundup an unrelated race's enrollment is not support for this one.
            invitation = proof + (" " + caption if len(parsed.events) == 1 else "")
            if not _RECRUIT.search(invitation) and not _SCHEDULE_CHANGE.search(invitation):
                continue
        if not _supported_by_source(event, normalized_caption, image is not None):
            if not discovery:
                continue
            changes["amateur_evidence"] = UNKNOWN_ELIGIBILITY
        status_evidence = event.registration_status_evidence
        if not status_evidence or (image is None and _normalize_text(status_evidence) not in normalized_caption):
            changes.update(registration_status="unknown", registration_status_evidence=None)
        if image is None and event.registration_url and event.registration_url not in caption:
            changes["registration_url"] = None
        events.append(event.model_copy(update=changes))
    return InstagramExtraction(events=events, category=parsed.category)
