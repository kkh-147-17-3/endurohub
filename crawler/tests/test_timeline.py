import json
import unittest
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from crawler.timeline import Milestone, Schedule, main, proposals
from crawler.timeline_sources import official_root, public_link


class TimelineCliTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.races = root / 'races.json'
        self.races.write_text('[]', encoding='utf8')
        self.out = root / 'out'
        self.argv = ['timeline', str(self.races), str(self.out), '--year', '2027']

    @patch.dict('os.environ', {'LLM_API_KEY': 'fixture'}, clear=True)
    def test_llm_accepts_shared_key_only(self):
        with patch('sys.argv', [*self.argv, '--llm']):
            main()
        self.assertTrue((self.out / 'audit.jsonl').is_file())

    @patch.dict('os.environ', {'OPENAI_API_KEY': 'legacy'}, clear=True)
    def test_llm_rejects_legacy_key_before_creating_output(self):
        with patch('sys.argv', [*self.argv, '--llm']), patch('sys.stderr', new_callable=StringIO) as err:
            with self.assertRaises(SystemExit) as exit_error:
                main()
        self.assertEqual(exit_error.exception.code, 2)
        self.assertIn('LLM_API_KEY', err.getvalue())
        self.assertFalse(self.out.exists())

    @patch.dict('os.environ', {}, clear=True)
    @patch('crawler.timeline.collect')
    def test_html_parsing_needs_no_key(self, collect):
        url = 'https://rocknrun.kr/JTR'
        race = dict(id=10, title='한강 마라톤', raceDate='2027-03-07', officialUrl=url)
        self.races.write_text(json.dumps([race]), encoding='utf8')
        collect.return_value = [(url, '2027.03.07 환불 기한 2027.02.01', ())]
        with patch('sys.argv', self.argv):
            main()
        event = json.loads((self.out / 'events.jsonl').read_text(encoding='utf8'))
        self.assertEqual((event['kind'], event['day']), ('refund', '2027-02-01'))


class TimelineTests(unittest.TestCase):
    race = dict(id=10, title='한강 마라톤', raceDate='2027-03-07', registrationStart='2026-12-02')
    url = 'https://rocknrun.kr/JTR'

    def extract(self, text, llm=False):
        return list(proposals(self.race, [(self.url, text, ())], [], llm=llm))

    def test_sources(self):
        self.assertEqual(official_root('http://rocknrun.kr/JTR'), self.url)
        for url in ('http://127.0.0.1/', 'https://rocknrun.kr/delete', 'https://other.org/a.pdf',
                    'https://rocknrun.kr/login?a=b', 'https://user@rocknrun.kr/'):
            self.assertIsNone(public_link(url, {'rocknrun.kr'}))

    def test_periods(self):
        body = '2027년 3월 7일 추가 접수기간 2027.02.01 오후 2시 ~ 2027.02.03 18:00 선착순 500명'
        rows = self.extract(body)
        self.assertEqual([r['at'] for r in rows], ['14:00', '18:00'])
        self.assertEqual(rows[0]['detail'], '선착순 500명')
        self.assertEqual(rows[0]['phase'], '추가')
        self.assertEqual(self.extract(body.replace('3월 7일', '3월 8일')), [])
        self.assertEqual(self.extract(body.replace('02.03', '02.30')), [])

    def test_refund_is_not_registration(self):
        rows = self.extract('2027.03.07 환불/변경 신청기간 2027.01.10 ~ 2027.02.17 18:00')
        self.assertEqual([r['kind'] for r in rows], ['refund', 'change'])

    def test_course_times(self):
        rows = self.extract('한강 2026. 12. 2 (WED) OPEN 종목별 접수 오픈 시간 JTR 70 10:00 JTR 20 14:00')
        self.assertEqual([(r['course'], r['at']) for r in rows], [('JTR 70', '10:00'), ('JTR 20', '14:00')])

    @patch('crawler.timeline._get_llm')
    def test_unsubstantiated_extraction(self, model):
        model.return_value.with_structured_output.return_value.invoke.return_value = Schedule(
            race_date=self.race['raceDate'], events=[
                Milestone(kind='open', day='2027-01-10', evidence='없는 문장'),
                Milestone(kind='refund', day='2027-02-01', evidence='환불은 2월 1일까지'),
            ])
        self.assertEqual([e['kind'] for e in self.extract('환불은 2월 1일까지', True)], ['refund'])

    @patch('crawler.timeline._get_llm')
    def test_poster_is_sent_as_multimodal_input(self, model):
        invoke = model.return_value.with_structured_output.return_value.invoke
        invoke.return_value = Schedule(race_date='2027-03-07', events=[
            Milestone(kind='start', day='2027-03-07', at='09:00', evidence='한강 오전 9시 출발')])
        issues = []
        result = list(proposals(self.race, [(self.url, '', (b'image',))], issues, llm=True))
        self.assertEqual(issues, [])
        self.assertEqual(result[0]['at'], '09:00')
        self.assertEqual(invoke.call_args.args[0][-1].content[1]['type'], 'image_url')
