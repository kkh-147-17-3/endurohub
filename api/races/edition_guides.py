"""Organizer information scoped to each reviewed edition and revision."""

from dataclasses import dataclass
from datetime import date, time
from typing import TYPE_CHECKING, Any

from django.utils import timezone

if TYPE_CHECKING:
    from .models import Race


@dataclass(frozen=True)
class Edition:
    slug: str
    day: date
    sport: str
    venue: str
    official: str
    deadline: date
    organizer: str
    meters: tuple[int, ...]
    guide: dict[str, Any]
    last_day: date | None = None
    cutoff: time | None = None
    revised: date = date(2026, 12, 13)

    def identity(self) -> dict[str, Any]:
        return dict(slug=self.slug, race_date=self.day, sport=self.sport, location=self.venue,
                    official_url=self.official, race_end_date=self.last_day)

    def matches(self, race: 'Race') -> bool:
        return all(getattr(race, field) == value for field, value in self.identity().items())


_MUJU_URL = 'https://rocknrun.kr/program/?idx=248'
_GOHEUNG_URL = 'https://mara1080.com/event/c0c0a4a4-eb54-4f93-a0b8-f21d9b2bd168'
_GEUMSAN_URL = 'https://mara1080.com/event/6397382b-be8d-4aee-b724-68f9fad03f29'
_LIMITS = ('제한시간은 5km 1시간, 10km 2시간, 하프 3시간입니다. '
           '10km와 하프는 제한시간 안에 완주할 수 있는 만 15세 이상이 참가할 수 있습니다.')

MUJU = Edition(
    '무주-베리-로드-트레일-덕유산', date(2026, 6, 27), 'trail_running', '덕유산국립공원다목적광장',
    _MUJU_URL, date(2026, 6, 19), '(주)락앤런', (19000,), last_day=date(2026, 6, 28),
    guide={
        'heading': '덕유산 19km 코스와 숙박 선택',
        'summary': ('두 참가권 모두 덕유산 19km 코스를 걷거나 달리는 비경쟁 트레일 투어였습니다. '
                    '공식 기록은 측정하지 않았고, 숙박을 선택하면 당일권보다 2만 원이 더 들었습니다.'),
        'untimed': True,
        'entries': [
            {'name': '19km 당일권', 'price': 50000, 'note': '숙박 없이 트레일 투어에 참가'},
            {'name': '19km 1박 2일권', 'price': 70000, 'note': '도미토리 1박 포함'},
        ],
        'notes': [
            '코스 중간에 보급소를 운영했고 식사권 1장, 베리 간식, 티셔츠, 반다나와 완주 메달을 제공했습니다.',
            '잠실 왕복 셔틀은 참가비와 별도로 5만 원이었습니다. 무주에서 돌아오는 버스는 행사 둘째 날인 6월 28일 오전 10시에 출발하는 일정이었습니다.',
        ],
        'sources': [
            {'label': '참가권 안내', 'url': _MUJU_URL},
            {'label': '셔틀 운행 안내', 'url': 'https://rocknrun.kr/program/?idx=308'},
        ],
    },
)
GOHEUNG = Edition(
    '2027-전마협-고흥-누리호-마라톤대회', date(2027, 2, 13), 'running', '고흥만 수변노을공원',
    _GOHEUNG_URL, date(2027, 1, 1), '전국마라톤협회', (5000, 10000, 21098), cutoff=time(6), revised=date(2026, 12, 17),
    guide={
        'heading': '하프와 10km 짝꿍런 신청 안내',
        'summary': ('고흥만 수변노을공원에서 열리는 대회로, 5km와 10km, 하프 중에서 거리를 고를 수 있습니다. '
                    '10km 짝꿍런에 참가하려면 먼저 단체로 신청한 뒤 짝꿍런을 선택하세요.'),
        'start_time': '09:00:00',
        'entries': [
            {'name': '5km', 'meters': 5000, 'price': 35000, 'note': '긴팔 기능성 티셔츠'},
            {'name': '10km', 'meters': 10000, 'price': 50000},
            {'name': '10km 짝꿍런', 'meters': 10000, 'price': 50000, 'note': '단체 신청 후 선택'},
            {'name': '하프', 'meters': 21098, 'price': 50000},
        ],
        'notes': [_LIMITS, '10km와 짝꿍런, 하프 참가자는 네파 시계와 폴라폴리스 재킷 중 하나를 고를 수 있습니다.'],
        'sources': [{'label': '고흥 대회요강', 'url': _GOHEUNG_URL + '/guide/overview'}],
    },
)
GEUMSAN = Edition(
    '2027-금산-인삼-웰빙-마라톤대회', date(2027, 3, 13), 'running', '금산인삼엑스포주차장',
    _GEUMSAN_URL, date(2027, 1, 31), '금산군육상연맹', (5000, 10000, 21098), cutoff=time(6), revised=date(2026, 12, 17),
    guide={
        'heading': '금산군민과 타지역 참가비 비교',
        'summary': ('금산 5km 참가비는 금산군민 1만 5천 원, 타지역 참가자 4만 원입니다. '
                    '타지역 5km 참가자에게는 러닝화를 제공합니다. 10km와 하프는 거주지와 관계없이 5만 원입니다.'),
        'start_time': '09:00:00', 'operator': '로컬투데이, 전국마라톤협회',
        'minimum_condition': '최저가는 금산군민 5km 기준',
        'entries': [
            {'name': '5km 금산군민', 'meters': 5000, 'price': 15000},
            {'name': '5km 타지역', 'meters': 5000, 'price': 40000, 'note': '러닝화 제공'},
            {'name': '10km', 'meters': 10000, 'price': 50000},
            {'name': '하프', 'meters': 21098, 'price': 50000},
        ],
        'notes': [_LIMITS, '10km와 하프 참가자는 월드런 고글과 폴라폴리스 재킷 중 하나를 고를 수 있습니다.'],
        'sources': [{'label': '금산 대회요강', 'url': _GEUMSAN_URL + '/guide/overview'}],
    },
)
_EDITIONS = {edition.slug: edition for edition in (MUJU, GOHEUNG, GEUMSAN)}


def elapsed_cutoff(today: date) -> list[Edition]:
    """Only amend the normal date-based status on the verified closing day."""
    return [e for e in _EDITIONS.values()
            if e.deadline == today and e.cutoff and timezone.localtime().time() >= e.cutoff]


def _compatible_fee(edition: Edition, meters: int | None, fee: Any) -> bool:
    # The importer knows a distance and at most one fee. Matching that fee
    # does not replace other eligibility groups (e.g. Geumsan's local price).
    if fee is None:
        return True
    return any(meters is not None and option.get('meters') == meters
               and fee in (option['price'], str(option['price'])) for option in edition.guide['entries'])


def apply_edition_guide(race: 'Race', data: dict[str, Any]) -> date | None:
    edition = _EDITIONS.get(race.slug)
    if (not edition or data.get('status') == 'cancelled' or data.get('schedule_under_review')
            or not edition.matches(race)):
        return None

    organizer = race.organizer
    if edition is GEUMSAN and organizer == '전국마라톤협회':
        organizer = GEUMSAN.organizer
        if 'organizer' in data:
            data['organizer'] = organizer

    # Both serializers derive entry_fee from the same distances. Compare each
    # imported price to the options for its own distance.
    rows = data.get('distances') or []
    if (race.registration_end != edition.deadline or organizer != edition.organizer
            or race.registration_phases or len(rows) != len(edition.meters)
            or any(not _compatible_fee(edition, row.get('distance_meter'), row.get('fee'))
                   or row.get('start_time') or row.get('cutoff') for row in rows)
            or not all(any(row.get('distance_meter') == m for row in rows) for m in edition.meters)):
        return None
    start = edition.guide.get('start_time')
    if start and (not race.start_time or race.start_time.isoformat() != start):
        return None
    # Tickets, accommodation and residence discounts are not record categories.
    data['entry_fee'] = [{'distance': row['name'], 'fee': str(row['price'])} for row in edition.guide['entries']]
    if 'minimum_condition' in edition.guide:
        data['minimum_condition'] = edition.guide['minimum_condition']
    if 'description' in data:
        data['entry_guide'] = {**edition.guide, 'checked': edition.revised.isoformat()}
        if edition.cutoff:
            data['entry_guide']['cutoff'] = edition.cutoff.isoformat()
    return edition.revised


def guide_last_modified(race: 'Race') -> date | None:
    """Only stamp content actually published on this valid sitemap entry."""
    if race.slug not in _EDITIONS or race.schedule_under_review:
        return None
    from accounts.courses import course_rows

    # Load deferred guide fields together for just these three slugs, keeping
    # descriptions and course payloads off the full sitemap scan.
    missing = race.get_deferred_fields() & {
        'sport', 'location', 'official_url', 'status', 'description', 'organizer',
        'distances', 'registration_phases', 'start_time',
    }
    if missing:
        race.refresh_from_db(fields=missing)
    return apply_edition_guide(race, {
        'status': race.computed_status, 'distances': course_rows(public_distances(race)),
    })


PUBLIC_COURSE_FIELDS = ('distances', 'slug', 'sport', 'race_date', 'race_end_date', 'location', 'official_url',
                        'schedule_under_review', 'status', 'registration_start', 'registration_end', 'registration_end_time', 'organizer_review')


def _original_course(row: Any, name: str, meters: int) -> bool:
    if isinstance(row, str):
        return row == name
    return (isinstance(row, dict) and row.get('name') == name
            and row.get('distance_meter') in (None, meters)
            and _compatible_fee(GOHEUNG, meters, row.get('fee'))
            and all(key in ('name', 'distance_meter', 'fee') or value is None for key, value in row.items()))


def public_distances(race: 'Race') -> Any:
    """Preserve existing record codes. Paired entries use the same 10 km course."""
    rows = race.distances
    if race.slug != GOHEUNG.slug or race.schedule_under_review or not GOHEUNG.matches(race):
        return rows
    from .models import schedule_errors

    if (isinstance(rows, list) and len(rows) == 2
            and any(_original_course(row, '10km', 10000) for row in rows)
            and any(_original_course(row, '5km', 5000) for row in rows)
            and race.computed_status != 'cancelled'
            and not schedule_errors(race.race_date, race.race_end_date, race.registration_start, race.registration_end)):
        return [*rows, {'name': '21.0975km', 'distance_meter': 21098}]
    return rows
