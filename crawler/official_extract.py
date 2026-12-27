"""Turn one official event page into a supported amateur race or a review item."""

from dataclasses import asdict, dataclass
import json
import re
from typing import Literal

from pydantic import BaseModel

from .extraction_api import _extract
from .instagram_extract import RaceAnnouncement, _ADDITIONAL, _AMATEUR, _EXCLUDED, _PRO_ONLY, _normalize_text
from .models import DistanceFee
from .official_source import OfficialPage


class OfficialRace(RaceAnnouncement):
    host_organizer: str | None = None
    region: str | None = None
    distances: list[DistanceFee] | None = None


class Assessment(BaseModel):
    decision: Literal["amateur", "review", "excluded"]
    reason: str
    event: OfficialRace | None


@dataclass(frozen=True)
class VerifiedRegistrationDeadline:
    url: str
    end_date: str
    deadline: str
    superseded_dates: tuple[str, ...] = ()


_PROMPT = """주최사 공식 대회 안내 1건을 검토한다. 다음 JSON과 첨부된 요강만 근거로 사용한다.
- 국내에서 개최되는 마라톤·로드 러닝 대회(기부런·브랜드 행사 포함, marathon),
  트레일러닝(trail_running), 수영 경영·오픈워터(swimming), 로드·그란폰도·MTB(cycling), 철인3종(triathlon),
  듀애슬론(duathlon), 아쿠아슬론(aquathlon)만 해당한다.
- 일반 참가, 동호인, 누구나 신청, 마스터즈 참가자 또는 일반 연령 기준 등 아마추어 출전 근거가 명확해야 amateur다.
  전문선수·학생선수 전용, 대표 선발전, 강습·훈련·투어·테스트, 친목 모임, 결과 글, 해외 대회는 excluded다.
  온라인 전용 행사, 러닝 크루 모임, 홍보·경품 추첨도 excluded다. 오프라인 대회 모집 근거가 필요하다.
  혼합 대회는 일반부 조건과 접수가 분리된 경우에 한해 일반부만 추출한다. 수영의 지역 거주, 동호인 등록, 연령 제한은
  조건을 충족하는 일반 참가자 또는 동호회에 공개 접수된 경우 포함할 수 있다. 시·도 대표로 선발·지명된 사람만
  출전할 수 있는 경우는 제외한다. 실업·대학의 일반부라는 표기만으로 생활체육을 인정하지 않는다.
  참가자격 불명, 정보 충돌,
  취소·연기, 일정 미확정은 review다. 연령 규정이 코스별로 다른 경우, 일반 참가가 확실한 성인 코스만 포함할 수 있다. amateur 외에는 event=null을 반환하고 reason에 간단히 사유를 쓴다.
- 제목이나 종목이 비었다면 공식 요강이나 포스터의 명시적 근거에서만 추출한다.
  대회가 여럿이거나 홈페이지에서 어느 대회인지 특정할 수 없으면 review다.
- 입력의 title과 discipline에 해당하는 대회 한 건만 추출한다. 다른 대회나 다른 연도 정보를 섞지 않는다.
  event_date는 공식 행사 첫날, event_end_date는 마지막 날(하루는 null)이다. 사이트가 지정한 기간을 우선한다.
  개최 연도를 추측하지 않는다. 날짜는 YYYY-MM-DD. 접수기간은 일반 접수 기준이며 선착순이라는 이유로 종료일을 만들지 않는다.
  첨부 공식 요강과 게시판 목록의 동일 참가 부문 일정이 다르면 review다. 개정 공지가 어떤 내용을 대체하는지 명확할 때만 사용한다.
  첨부 요강에서 일반 참가 근거를 찾아도 제목에 아마추어 표현이 없다는 이유만으로 제외하지 않는다.
  registration_phase는 일반 접수(general), 추가 모집·취소분·재접수(additional), 불명(unknown)으로 구분한다.
  추가 모집 일정이나 마감 상태를 일반 접수 정보에 섞지 않는다. 구분하기 어렵다면 review다.
  추가 신청 불가, 수정 기간, 선착순 대기 또는 일반 접수 마감 뒤 예외 처리 안내만으로 추가 모집으로 판정하지 않는다.
- event_evidence에는 개최일 또는 해당 대회에 대한 짧은 구절, amateur_evidence에는 일반 참가가 가능한
  근거 구절을 원문 그대로 인용한다. 포스터 글자도 동일하게 인용한다. 생략 기호를 넣거나 문구를 고쳐 쓰지 않는다.
- host_organizer는 '주최' 항목에서 확인한 실제 주최 기관만 쓴다. 포스터에 있으면 그대로 읽고
  명시되지 않으면 null이다. 입력의 organizer는 사이트 운영사일 수 있다.
- region은 개최지의 시도 약칭(서울,경기,인천,부산,대구,광주,대전,울산,세종,강원,충북,충남,전북,전남,경북,경남,제주),
  location은 구체적 출발장소다. distances는 각 코스명과 원 단위 참가비이며 코스별 금액이 불명확하면 fee=null이다.
- registration_status는 명시적 접수예정(upcoming), 접수중(open), 접수마감(closed), 정원마감(sold_out)만 인정한다.
  상태 근거는 registration_status_evidence로 원문 그대로 인용한다. 날짜만 있을 때는 unknown, 근거는 null이다.
  registration_url은 실제 명시된 신청 URL만 기록한다. 확인 불가능한 항목은 null로 둔다.
"""

_DEADLINE_UPDATE_PROMPT = """별도 공식 공지로 확인한 일반 접수 마감 변경은 verified_registration_deadline에 있다.
같은 대회의 일반 접수 마감은 end_date를 사용한다. superseded_dates에 명시된 날짜는 이전 마감으로 이미 대체되었다.
이 마감 변경만으로 review로 돌리지 않는다. 참가자격, 부문별 접수 기간, 추가 모집, 개최일이나 다른 정보의 충돌은
그대로 검토한다. 공지가 적용되는 일반 접수 시작일과 상태는 원래대로 공식 근거를 확인한다.
"""

_PARTICIPATION = re.compile(
    r"중학생\s*이상|고등학생\s*이상|성인\s*(?:부|남녀)|성인이면|남녀노소|[0-9]+\s*세\s*이상|"
    r"자전거\s*동호|마스터즈\s*(?:등록|선수|참가자)|일반\s*남녀"
)
_RESTRICTED = re.compile(
    r"(?:전문|엘리트|프로|실업|학생)\s*(?:등록\s*)?선수\s*만|동호인\s*(?:부)?\s*참가\s*(?:제한|불가)|"
    r"(?:국가|청소년)\s*대표\s*선발|접수\s*테스트|심판\s*(?:강습|교육)|"
    r"(?:전문|엘리트|프로|실업|학생)\s*(?:선수|부)?\s*전용|(?:일반인|일반부|아마추어)\s*참가\s*(?:제한|불가)"
)
_REGIONS = set("서울 경기 인천 부산 대구 광주 대전 울산 세종 강원 충북 충남 전북 전남 경북 경남 제주".split())


def _review(message: str) -> Assessment:
    return Assessment(decision="review", reason=message, event=None)


def _fee_in_text(fee: int, text: str) -> bool:
    if not fee:
        return "무료" in text or bool(re.search(r"(?<![\d,])0원", text))
    prices = text.replace(",", "").casefold()
    amounts = [str(fee), f"{fee / 10000:g}만"]
    return any(re.search(rf"(?<![\d.]){re.escape(amount)}\s*(?:원|krw)", prices) for amount in amounts)


def _osk_guide(page: OfficialPage) -> Assessment | None:
    """Read the labeled fields and linked eligibility clause, including the two package fees."""
    notices = page.text.replace("기상 악화로 인한 대회 취소 및 중단 천재지변", "천재지변")
    notices = notices.replace("기상 악화로 인해 대회 취소가 가능", "")
    if (page.url != "https://www.osk.run/46" or "https://www.osk.run/48" not in page.evidence_urls
            or page.discipline != "trail_running" or "울릉도 국제 트레일러닝" not in page.title
            or not page.event_date or page.event_end_date or page.status != "unknown"
            or page.text.count("▣ 대회명") != 1 or page.text.count("▣ 참가비:") != 1
            or re.search(r"대회\s*(?:취소|연기|잠정|일정\s*변경\s*확정)|접수\s*마감|등록\s*마감", notices)):
        return None
    year, month, day = map(int, page.event_date.split("-"))
    evidence = f"▣ 대회명 : {page.title} ▣ 일 시 : {year}. {month}. {day}."
    eligibility = "만 18세 이상의 건강한 성인에 한하여 대회 신청 자격이 주어집니다."
    fees = re.search(r"▣ 코스길이: 16km / 40km ▣ 참가비: 16km : ([\d,]+) / 40km : ([\d,]+) 원 ▣", page.text)
    if (evidence not in page.text or "참가 자격 " + eligibility not in page.text
            or "▣ 장 소 : 울릉도 해담길 일대 (출발 : 울릉군공설운동장)" not in page.text
            or "▣ 주최 / 주관: OSK아웃도어스포츠코리아" not in page.text or not fees
            or not all(re.fullmatch(r"\d{1,3},\d{3}", amount) for amount in fees.groups())):
        return None
    race = OfficialRace(
        title=page.title, discipline="trail_running", event_date=page.event_date,
        region="경북", location="울릉도 해담길 일대 (출발 : 울릉군공설운동장)",
        host_organizer="OSK아웃도어스포츠코리아", event_evidence=evidence, amateur_evidence=eligibility,
        distances=[DistanceFee(name=course, fee=int(price.replace(",", "")))
                   for course, price in zip(("16km", "40km"), fees.groups())],
    )
    return Assessment(decision="amateur", event=race, reason="")


def assess(page: OfficialPage, images: tuple[bytes, ...] = (), *,
           deadline_update: VerifiedRegistrationDeadline | None = None) -> Assessment:
    if page.registration_conflict:
        return _review("부문별 접수 기간 또는 마감 상태가 달라 확인 필요")
    if _RESTRICTED.search(page.title) or _PRO_ONLY.search(page.title):
        return Assessment(decision="excluded", reason="참가 제한 또는 대회 외 공지", event=None)
    payload = asdict(page)
    del payload["image_urls"], payload["evidence_urls"], payload["attachments"]
    prompt = _PROMPT
    if deadline_update:
        payload["verified_registration_deadline"] = asdict(deadline_update)
        prompt += _DEADLINE_UPDATE_PROMPT
    # Send the public race text, never cookies, access tokens or unrelated site content.
    payload["text"] = page.text[:28000]
    if (_ADDITIONAL.search(page.title)
            or (not (page.discipline == "swimming" and page.attachments) and _ADDITIONAL.search(page.text))):
        return _review("추가 모집과 일반 접수 정보 구분 필요")
    if _RESTRICTED.search(payload["text"]) or _EXCLUDED.search(payload["text"]) or _PRO_ONLY.search(payload["text"]):
        return _review("공식 안내에 참가 제한 또는 선발전 문구가 있음")
    if guide := _osk_guide(page):
        return guide
    result = _extract(prompt + json.dumps(payload, ensure_ascii=False), Assessment, images)
    race = result.event
    if result.decision != "amateur":
        return result.model_copy(update={"event": None})
    if not race or (page.discipline and race.discipline != page.discipline):
        return _review("공식 종목과 추출 결과 불일치")
    if race.registration_phase == "additional" or _ADDITIONAL.search(race.registration_status_evidence or ""):
        return _review("추가 모집과 일반 접수 정보 구분 필요")
    quote = race.amateur_evidence
    # KOREA 50K lists birth cutoffs per course. Invitation/discount thresholds
    # elsewhere on the same page do not establish eligibility.
    age_table = re.search(r"종목별\s*참가\s*연령\s*기준.{0,450}", payload["text"])
    age_eligible = (
        page.url in {"https://korea50k.com/racescheduleinfo", "https://korea50k.com/ccinfo"}
        and age_table and _normalize_text(quote) in _normalize_text(age_table[0])
        and re.search(r"연령\s*제한\s*없음|(?:19|20)\d\d\.\s*\d\d?\.\s*\d\d\.?\s*이전\s*출생", quote)
    )
    if (_EXCLUDED.search(quote) or _RESTRICTED.search(quote) or _PRO_ONLY.search(quote)
            or not (_AMATEUR.search(quote) or _PARTICIPATION.search(quote) or age_eligible)):
        return _review("일반 참가 자격 확인 필요")
    source = _normalize_text(page.title + "\n" + payload["text"])
    if not images and any(_normalize_text(item) not in source for item in (quote, race.event_evidence)):
        return _review("대회 또는 참가 근거가 공식 원문과 불일치")
    if not page.title and not images and _normalize_text(race.title) not in source:
        return _review("공식 대회명 확인 필요")
    if not page.event_date and race.event_date[:4] not in source and not images:
        return _review("개최 연도 확인 필요")
    if page.event_date and not (page.event_date <= race.event_date <= (page.event_end_date or page.event_date)):
        return _review("목록과 요강의 개최일이 다름")

    if page.event_date and race.event_end_date and race.event_end_date != (page.event_end_date or page.event_date):
        return _review("목록과 요강의 종료일이 다름")
    end_dates = {deadline_update.end_date, *deadline_update.superseded_dates} if deadline_update else set()
    # A same-race general extension can replace the previously listed deadline without repeating it.
    if (deadline_update and not deadline_update.superseded_dates and page.registration_end
            and page.registration_end <= deadline_update.end_date):
        end_dates.add(page.registration_end)
    for key in ("registration_start", "registration_end"):
        listed, extracted = getattr(page, key), getattr(race, key)
        if key == "registration_end" and deadline_update:
            if any(day and day not in end_dates for day in (listed, extracted)):
                return _review("별도 접수 변경 공지로 해결되지 않은 마감일 차이가 있음")
            continue
        if listed and extracted and listed != extracted:
            return _review("목록과 요강의 접수 기간이 다름")
    fields = race.model_dump()
    fields["title"] = page.title or race.title
    for name in ("event_date", "event_end_date", "registration_start", "registration_end", "location"):
        if getattr(page, name):
            fields[name] = getattr(page, name)
    if deadline_update:
        fields["registration_end"] = deadline_update.end_date
    if fields["event_date"] == fields["event_end_date"]:
        fields["event_end_date"] = None
    if not fields["location"] or fields["region"] not in _REGIONS:
        return _review("국내 개최지 확인 필요")
    host = (race.host_organizer or "").strip()
    if host and not images and _normalize_text(host) not in source:
        host = ""
    fields["host_organizer"] = host or None
    if not host and page.organizer in {"스피드에이전시", "더바이크"}:
        return _review("접수 대행사 외에 실제 주최 기관 확인 필요")
    if (len(fields["title"]) > 200 or len(host or page.organizer) > 100
            or len(fields["location"]) > 100 or len(page.url) > 500):
        return _review("대회명, 장소 또는 주최사 표기 확인 필요")
    if (fields["registration_start"] and fields["registration_end"]
            and fields["registration_start"] > fields["registration_end"]):
        return _review("접수 기간의 순서가 잘못됨")
    if any(fields[name] and fields[name] > (fields["event_end_date"] or fields["event_date"])
           for name in ("registration_start", "registration_end")):
        return _review("접수일이 행사 종료일보다 늦음")
    if (page.status != "unknown" and race.registration_status != "unknown"
            and page.status != race.registration_status
            and {page.status, race.registration_status} != {"sold_out", "closed"}):
        return _review("목록과 요강의 접수 상태가 다름")
    if page.status != "unknown":
        fields["registration_status"] = page.status
        fields["registration_status_evidence"] = f"공식 접수 페이지 표시 ({page.status})"
    elif not race.registration_status_evidence or (
        not images and _normalize_text(race.registration_status_evidence) not in source
    ):
        fields.update(registration_status="unknown", registration_status_evidence=None)
    # Only use application links actually found by the organizer's adapter.
    fields["registration_url"] = page.registration_url
    for course in fields["distances"] or []:
        fee = course["fee"]
        if not course["name"].strip() or fee is not None and not 0 <= fee <= 10_000_000:
            return _review("코스명 또는 참가비 확인 필요")
        if fee is not None and not images and not _fee_in_text(fee, payload["text"]):
            course["fee"] = None
    return Assessment(decision="amateur", reason=result.reason, event=OfficialRace.model_validate(fields))
