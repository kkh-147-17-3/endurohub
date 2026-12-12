from datetime import date
from html import escape
from unittest.mock import patch

import httpx
from django.test import SimpleTestCase

from races.services.triathlon_source import CollectionResult, collect_events


OVERVIEW_PATH = '/events/tour/overview/'
TRIATHLON_COURSE = '수영 (swim) 1.9km, 사이클 (bike) 90.1km, 달리기 (run) 21.1km'
DUATHLON_COURSE = '달리기 (run) 8km, 사이클 (bike) 84km, 달리기 (run) 8km'
AQUATHLON_COURSE = '수영 (swim) 1.5km, 달리기 (run) 10km'


class TriathlonSourceTests(SimpleTestCase):
    def collect_fixture(
        self,
        *,
        external_id: str = '2134',
        title: str = '2027 고성 아이언맨 70.3 대회',
        list_date: str = '2027.06.11 ~ 13',
        event_date: str = '2027-06-11 ~ 2027-06-13',
        location: str = '고성군 당항포 엑스포 공원',
        registration: str = '2026-11-18 14:00 ~ 2027-03-31 24:00',
        divisions: str = '<table><tr><td>생활체육</td><td>개인</td><td>남자 18~24세</td></tr></table>',
        items: str = f'<table><tr><td>생활체육 (Age)</td><td>{TRIATHLON_COURSE}</td></tr></table>',
        eligibility: str = '',
        years: set[int] | None = None,
        hidden_by_year_filter: bool = False,
    ) -> CollectionResult:
        escaped_title = escape(title)
        listing_row = f'''
            <tr><td><div class="event_wrap"><span>접수마감</span>
                <a href="{OVERVIEW_PATH}?mode=overview&amp;tourcd={external_id}&amp;sYear=2026">
                    <strong>{escaped_title}</strong>
                    <p><span class="subcomment">장소: {escape(location)}</span></p>
                </a>
            </div></td><td><p>{escape(list_date)}</p></td><td></td></tr>
        '''
        contents = {
            'tour_item': ('종목', items),
            'tour_participation_type': ('참가구분', divisions),
            'tour_participation_requirement': ('참가자격', eligibility),
        }
        overview_sections = ''.join(
            f'<div class="tour_h4"><h4>{heading}</h4>'
            f'<div><iframe id="{field}" src="{OVERVIEW_PATH}?mode=overview&amp;submode=contents'
            f'&amp;tourcd={external_id}&amp;field={field}"></iframe></div></div>'
            for field, (heading, body) in contents.items() if body
        )
        overview = f'''
            <div><h4>기본정보</h4><table class="tbl_view"><tbody>
                <tr><th>대회명</th><td>{escaped_title}</td></tr>
                <tr><th>대회기간</th><td>{escape(event_date)}</td></tr>
                <tr><th>대회장소</th><td>{escape(location)}</td></tr>
                <tr><th>주최</th><td>대한철인3종협회</td></tr>
                <tr><th>접수기간</th><td>{escape(registration)}</td></tr>
            </tbody></table></div>
            {overview_sections}
        '''

        def respond(request: httpx.Request) -> httpx.Response:
            self.assertIn(request.url.host, {'triathlon.or.kr', 'www.triathlon.or.kr', 'forms.triathlon.or.kr'})
            if request.url.path == '/events/tour/':
                row = listing_row
                if hidden_by_year_filter and request.url.params.get('sYear') == '2027':
                    row = '<tr><td colspan="3">검색된 데이터가 없습니다.</td></tr>'
                listing = f'<table class="tbl_list"><tbody>{row}</tbody></table>'
                return httpx.Response(200, text=listing)
            self.assertEqual(request.url.path, OVERVIEW_PATH)
            self.assertEqual(request.url.params.get('tourcd'), external_id)
            if request.url.params.get('submode') == 'contents':
                field = request.url.params['field']
                self.assertIn(field, contents)
                return httpx.Response(200, text=contents[field][1])
            return httpx.Response(200, text=overview)

        client = httpx.Client(transport=httpx.MockTransport(respond))
        self.addCleanup(client.close)
        with patch('races.services.triathlon_source.httpx.Client', return_value=client):
            return collect_events(years or {2027}, max_pages=1)

    def test_admits_an_explicit_amateur_triathlon_across_listing_years(self) -> None:
        result = self.collect_fixture(hidden_by_year_filter=True)

        self.assertEqual(len(result.events), 1, result.issues)
        [event] = result.events
        self.assertEqual(event.external_id, '2134')
        self.assertEqual(event.title, '2027 고성 아이언맨 70.3 대회')
        self.assertEqual(event.discipline, 'triathlon')
        self.assertEqual(event.race_date, date(2027, 6, 11))
        self.assertEqual(event.race_end_date, date(2027, 6, 13))
        self.assertEqual(event.registration_start, date(2026, 11, 18))
        self.assertEqual(event.registration_end, date(2027, 3, 31))
        self.assertIn('생활체육', event.evidence)
        self.assertEqual(result.issues, [])

    def test_elite_general_division_does_not_imply_public_access(self) -> None:
        for name, course in (
            ('트라이애슬론', TRIATHLON_COURSE),
            ('듀애슬론', DUATHLON_COURSE),
            ('아쿠아슬론', AQUATHLON_COURSE),
        ):
            with self.subTest(discipline=name):
                result = self.collect_fixture(
                    title=f'전국 {name} 선수권 대회',
                    divisions='<table><tr><td>전문체육</td><td>일반부</td><td>엘리트</td></tr></table>',
                    items=f'<table><tr><td>일반부</td><td>{course}</td></tr></table>',
                )

                self.assertEqual(result.events, [])
                self.assertEqual([issue.kind for issue in result.issues], ['filtered'])

    def test_mixed_event_with_only_a_shared_date_is_held_for_review(self) -> None:
        result = self.collect_fixture(
            title='통영 월드 트라이애슬론 컵',
            divisions='''<table><tr><td>전문체육</td><td>엘리트</td></tr>
                <tr><td>생활체육</td><td>동호인 (AGE)</td></tr></table>''',
            items=f'''<table><tr><td>엘리트</td><td>수영 750m, 사이클 20km, 달리기 5km</td></tr>
                <tr><td>동호인 (AGE)</td><td>{TRIATHLON_COURSE}</td></tr></table>''',
        )

        self.assertEqual(result.events, [])
        self.assertEqual([issue.kind for issue in result.issues], ['uncertain'])

    def test_admits_an_amateur_duathlon_with_its_own_discipline(self) -> None:
        result = self.collect_fixture(
            external_id='2129',
            title='2026 경기도철인3종협회장배 전국듀애슬론(D100)대회',
            list_date='2026.11.07 ~ 08', event_date='2026-11-07 ~ 2026-11-08',
            location='경기도 여주시 대신면 일원', registration='접수마감', years={2026},
            items=f'<table><tr><td>듀애슬론 코스 (D100)</td><td>{DUATHLON_COURSE}</td></tr></table>',
            divisions='''<table><tr><td>듀애슬론 코스 (D100)</td><td>동호인 (AGE)</td>
                <td>남자 18-24, 남자 25-29</td><td>여자 18-24, 여자 25-29</td></tr></table>''',
        )

        self.assertEqual(len(result.events), 1, result.issues)
        [event] = result.events
        self.assertEqual(event.external_id, '2129')
        self.assertEqual(event.discipline, 'duathlon')
        self.assertEqual(event.race_date, date(2026, 11, 7))
        self.assertIn('field=tour_participation_type', event.evidence_url)
        self.assertEqual(result.issues, [])

    def test_admits_an_amateur_aquathlon_with_canonical_public_evidence(self) -> None:
        result = self.collect_fixture(
            external_id='2064',
            title='제5회 익산 챌린지 아쿠아슬론 챔피언십 시리즈대회 Ⅲ (9.20 일요일)',
            list_date='2026.09.20', event_date='2026-09-20',
            location='전북특별자치도 익산시 익산국제철인3종경기장 일원',
            registration='접수마감', years={2026},
            items=f'''<table><tr><td>동호인(AGE)표준거리</td><td>{AQUATHLON_COURSE}</td></tr>
                <tr><td>동호인(AGE)스프린트</td><td>수영 (swim) 750m, 달리기 (run) 5km</td></tr></table>''',
        )

        self.assertEqual(len(result.events), 1, result.issues)
        [event] = result.events
        canonical = 'https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2064'
        self.assertEqual(event.discipline, 'aquathlon')
        self.assertEqual(event.source_url, canonical)
        self.assertEqual(event.evidence_url, f'{canonical}&submode=contents&field=tour_item')
        self.assertIn('동호인', event.evidence)
        self.assertEqual(result.issues, [])

    def test_aquathlon_general_division_with_public_age_groups_is_eligible(self) -> None:
        result = self.collect_fixture(
            external_id='2043',
            title='2026 LOTTE AQUATHLON 롯데 아쿠아슬론 대회',
            list_date='2026.07.11 ~ 12', event_date='2026-07-11 ~ 2026-07-12',
            location='서울특별시 석촌호수 및 롯데월드타워', registration='접수마감', years={2026},
            items='''<table><tr><td>아쿠아슬론</td>
                <td>석촌호수 수영 (swim) 1.5km, 롯데월드타워 (run) 123층</td></tr></table>''',
            divisions='''<table><tr><td>아쿠아슬론</td><td>일반</td>
                <td>남자 (Men) 상위그룹, 남자 18 - 24세, 남자 25–29세</td>
                <td>여자 (Women) 상위그룹, 여자 18 - 24세, 여자 25–29세</td></tr></table>''',
        )

        self.assertEqual(len(result.events), 1, result.issues)
        [event] = result.events
        self.assertEqual(event.discipline, 'aquathlon')
        self.assertIn('field=tour_participation_type', event.evidence_url)

    def test_an_ordinary_division_without_distinct_age_groups_is_held_for_review(self) -> None:
        for age_groups in ('남자부, 여자부', '남자 18–24세, 여자 18–24세'):
            with self.subTest(age_groups=age_groups):
                result = self.collect_fixture(
                    title='전국 아쿠아슬론 대회',
                    items=f'<table><tr><td>아쿠아슬론</td><td>{AQUATHLON_COURSE}</td></tr></table>',
                    divisions=f'<table><tr><td>아쿠아슬론</td><td>일반</td><td>{age_groups}</td></tr></table>',
                )

                self.assertEqual(result.events, [])
                self.assertEqual([issue.kind for issue in result.issues], ['uncertain'])

    def test_general_age_groups_do_not_clear_mixed_elite_eligibility(self) -> None:
        result = self.collect_fixture(
            title='전국 아쿠아슬론 대회',
            items=f'<table><tr><td>아쿠아슬론</td><td>{AQUATHLON_COURSE}</td></tr></table>',
            divisions='''<table><tr><td>아쿠아슬론</td><td>일반</td><td>18–24세, 25–29세</td></tr>
                <tr><td>전문체육</td><td>엘리트</td><td>남자부, 여자부</td></tr></table>''',
        )

        self.assertEqual(result.events, [])
        self.assertEqual([issue.kind for issue in result.issues], ['uncertain'])

    def test_public_mixed_disciplines_without_separate_dates_are_held_for_review(self) -> None:
        result = self.collect_fixture(
            title='전국 철인3종·아쿠아슬론 페스타',
            items=f'''<table><tr><td>동호인 철인3종</td><td>{TRIATHLON_COURSE}</td></tr>
                <tr><td>동호인 아쿠아슬론</td><td>{AQUATHLON_COURSE}</td></tr></table>''',
        )

        self.assertEqual(result.events, [])
        self.assertEqual([issue.kind for issue in result.issues], ['uncertain'])

    def test_biathlon_stays_outside_supported_disciplines(self) -> None:
        result = self.collect_fixture(
            title='전국 생활체육 바이애슬론 대회',
            items='<table><tr><td>생활체육</td><td>크로스컨트리 스키 6km, 사격</td></tr></table>',
        )

        self.assertEqual(result.events, [])
        self.assertEqual([issue.kind for issue in result.issues], ['filtered'])

    def test_age_group_is_not_enough_when_public_entry_is_explicitly_denied(self) -> None:
        result = self.collect_fixture(
            title='전국생활체육대축전',
            eligibility='<p>시도협회에서 선발된 선수만 참가 가능합니다. 개인이 참가신청 불가능합니다.</p>',
        )

        self.assertEqual(result.events, [])

    def test_discipline_title_and_generic_eligibility_do_not_prove_an_amateur_division(self) -> None:
        for name in ('철인3종', '듀애슬론', '아쿠아슬론'):
            with self.subTest(discipline=name):
                result = self.collect_fixture(
                    title=f'전국 {name} 대회', divisions='', items='',
                    eligibility='<p>대회 규정을 준수하고 제한 시간 내 완주가 가능한 자</p>',
                )

                self.assertEqual(result.events, [])
                self.assertEqual([issue.kind for issue in result.issues], ['uncertain'])

    def test_december_to_january_date_range_preserves_both_calendar_years(self) -> None:
        result = self.collect_fixture(
            list_date='2026.12.31 ~ 01.02',
            event_date='2026-12-31 ~ 2027-01-02',
            years={2026, 2027},
        )

        self.assertEqual(len(result.events), 1, result.issues)
        [event] = result.events
        self.assertEqual(event.race_date, date(2026, 12, 31))
        self.assertEqual(event.race_end_date, date(2027, 1, 2))
