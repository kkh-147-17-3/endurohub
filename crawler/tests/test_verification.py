import unittest
from unittest.mock import patch

from crawler import verification


class VerificationTests(unittest.TestCase):
    url = 'https://rocknrun.kr/JTR'
    race = dict(id=10, title='한강 마라톤', raceDate='2027-03-07', officialUrl=url)
    body = ('대회명 한강 마라톤 대회일 2027.03.07 장소 여의도공원 주소 서울 영등포구 여의공원로 68 '
            '주최 서울시 출발시간 08:30 종목 10km 40,000원 하프 50,000원 '
            '접수기간 2026.12.02 오전 8시 ~ 2027.02.12 추가 접수기간 2027.02.15 ~ 2027.02.16')

    @patch('crawler.verification.collect')
    def test_calendar_fees_must_belong_to_the_named_race_on_its_day(self, collect):
        race = dict(self.race, title='2027 대관령 시리즈 겨울편', raceDate='2027-01-30', llm=True)
        body = ('2027.01.30 (토) 다른 대회 참가비 7K 30,000원 '
                '2027.01.30 (토) 2027 대관령 시리즈 겨울편 참가비 11K 80,000원 · 5K 50,000원 '
                '지난 대회 2025.08.24 (일) 제2회 GO대관령 트레일런 참가비 44K 100,000원 '
                '2024.08.25 (일) 제1회 GO대관령 트레일런 참가비 42K 100,000원')
        collect.return_value = [(self.url, body, ())]
        notice = verification.OfficialNotice(title=race['title'], race_date=race['raceDate'], events=[], fields=[
            dict(field='distances', value=[dict(name='44K', fee=100000)], evidence='참가비 44K 100,000원')])
        with patch('crawler.verification.read_notice', return_value=notice):
            rows = [r for r in verification.verify(race)['fields'] if r['field'] == 'distances']
        self.assertEqual([r['value'] for r in rows], [[dict(name='11K', fee=80000), dict(name='5K', fee=50000)]])
        self.assertNotIn('지난 대회', rows[0]['evidence'])

    @patch('crawler.verification.collect')
    def test_only_other_card_has_fees_and_registration_dates_are_not_cards(self, collect):
        for body, expected in [
            ('2027.03.07 (일) 한강 마라톤 접수 중 2027.03.07 (일) 금강 마라톤 참가비 10K 50,000원', []),
            ('2027.03.07 (일) 한강 마라톤 접수 중 2026.03.08 (일) 한강 마라톤 참가비 10K 50,000원', []),
            ('대회명 한강 마라톤 대회일 2027.03.07 종목 10K 참가비 10K 40,000원 '
             '접수기간 2026.12.02 ~ 2027.02.12', [[dict(name='10K', fee=40000)]]),
        ]:
            collect.return_value = [(self.url, body, ())]
            fields = verification.verify(self.race)['fields']
            self.assertEqual([r['value'] for r in fields if r['field'] == 'distances'], expected)

    @patch('crawler.verification.collect')
    def test_official_fields_and_separate_phases(self, collect):
        collect.return_value = [(self.url, self.body, ())]
        report = verification.verify(self.race)
        self.assertEqual(report['pages'], 1)
        self.assertEqual(report['issues'], [])
        self.assertEqual({r['field']: r['value'] for r in report['fields']}, {
            'title': '한강 마라톤', 'race_date': '2027-03-07', 'location': '여의도공원',
            'address': '서울 영등포구 여의공원로 68', 'organizer': '서울시', 'start_time': '08:30',
            'distances': [{'name': '10km', 'fee': 40000}, {'name': '하프', 'fee': 50000}],
            'registration_start': '2026-12-02', 'registration_end': '2027-02-12',
        })
        for row in report['fields']:
            self.assertEqual(row['source'], self.url)
            self.assertIn(row['evidence'], self.body)
        self.assertEqual([e['phase'] for e in report['events']], ['', '', '추가', '추가'])

    @patch('crawler.verification.collect')
    def test_unrelated_documents_never_supply_fields_or_events(self, collect):
        for body in (self.body.replace('한강', '금강'), self.body.replace('2027.03.07', '2026.03.07')):
            collect.return_value = [(self.url, body, ())]
            report = verification.verify(self.race)
            self.assertEqual((report['fields'], report['events']), ([], []))
            self.assertTrue(report['issues'])

    @patch('crawler.verification.collect')
    def test_failure_report_can_be_persisted_and_retried(self, collect):
        collect.side_effect = TimeoutError('timeout')
        report = verification.verify(self.race)
        self.assertEqual(report['pages'], 0)
        self.assertEqual(report['issues'], [{'source_url': self.url, 'message': 'TimeoutError'}])
        self.assertFalse(report['fields'] or report['events'])

    @patch('crawler.verification.collect')
    def test_uncertain_and_changed_dates_only_propose_explicit_race_day(self, collect):
        for pending in (True, False):
            collect.return_value = [(self.url, self.body.replace('2027.03.07', '2027.03.14'), ())]
            result = verification.verify(dict(self.race, scheduleUnderReview=pending))
            self.assertEqual([(r['field'], r['value']) for r in result['fields']], [('race_date', '2027-03-14')])
            self.assertEqual(result['events'], [])

    @patch('crawler.verification.collect')
    def test_worker_returns_failure_and_skips_expired_items(self, collect):
        from crawler import celery_app
        collect.side_effect = TimeoutError()
        with patch.object(celery_app.app, 'send_task') as send:
            celery_app.verify_race(dict(self.race, deadline='2020-01-01T00:00:00+09:00'))
            collect.assert_not_called()
            celery_app.verify_race(dict(self.race, deadline='2099-01-01T00:00:00+09:00'))
            self.assertEqual(send.call_args.args[0], 'races.tasks.receive_verification')
            self.assertEqual(send.call_args.kwargs['args'][1]['issues'][0]['message'], 'TimeoutError')
            self.assertEqual(send.call_args.kwargs['queue'], 'celery')

    @patch('crawler.verification.collect')
    def test_opt_in_media_extraction_uses_evidence_and_only_proposes_review(self, collect):
        collect.return_value = [(self.url, '', (b'image',))]
        with patch('crawler.extraction_api._extract', side_effect=RuntimeError):
            result = verification.verify(dict(self.race, llm=True))
        collect.assert_called_once_with(self.url, result['issues'], media=True)

    @patch('crawler.verification.collect')
    @patch('crawler.extraction_api._extract')
    def test_poster_facts_require_review_and_reuse_extraction_config(self, extract, collect):
        def read(prompt, model, images):
            return model(title='한강 마라톤', race_date='2027-03-07', events=[], fields=[
                dict(field='organizer', value='서울시', evidence='주최 서울시'),
            ])
        extract.side_effect = read
        collect.return_value = [(self.url, '', (b'image',))]
        report = verification.verify(dict(self.race, llm=True))
        self.assertEqual(report['fields'], [dict(field='organizer', value='서울시', source=self.url,
                                                  evidence='주최 서울시', review_only=True)])
        extract.assert_called_once()

    @patch('crawler.verification.collect')
    def test_dated_context_alone_is_not_proof_for_automatic_registration(self, collect):
        body = ('한강 마라톤 환불 기한 2027.03.07 접수기간 2027.01.11 ~ 2027.02.04 '
                '주최 서울시')
        collect.return_value = [(self.url, body, ())]
        report = verification.verify(self.race)
        self.assertFalse([r for r in report['fields'] if not r.get('review_only')])

    @patch('crawler.verification.collect')
    def test_course_period_cannot_fill_general_registration(self, collect):
        body = '대회명 한강 마라톤 대회일 2027.03.07 10km 접수기간 2027.01.11 ~ 2027.02.04'
        collect.return_value = [(self.url, body, ())]
        report = verification.verify(self.race)
        self.assertFalse([r for r in report['fields'] if r['field'].startswith('registration_')])
        self.assertEqual([e['course'] for e in report['events']], ['10km', '10km'])

    @patch('crawler.verification.collect')
    def test_other_race_title_in_navigation_cannot_validate_an_unrelated_notice(self, collect):
        collect.return_value = [(self.url, '한강 마라톤 목록 ' + self.body.replace('한강', '금강'), ())]
        report = verification.verify(self.race)
        self.assertFalse(report['events'] or report['fields'])

    @patch('crawler.verification.collect')
    def test_organizer_ends_before_separate_sanctioning_body(self, collect):
        race = dict(self.race, title='2027 고성 아이언맨 70.3 대회', raceDate='2027-06-11')
        body = ('대회명 2027 고성 아이언맨 70.3 대회 대회기간 2027-06-11 ~ 2027-06-13 '
                '대회장소 고성군 당항포 엑스포 공원 주최 대한철인3종협회 승인 WTC 주관 대한철인3종협회')
        collect.return_value = [(self.url, body, ())]
        facts = verification.verify(race)['fields']
        self.assertEqual([(r['value'], r['evidence']) for r in facts if r['field'] == 'organizer'],
                         [('대한철인3종협회', '주최 대한철인3종협회')])
