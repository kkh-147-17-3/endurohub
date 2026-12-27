from datetime import date
from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from races.models import Race
from races.services.ai_recap import generate_race_recaps, generate_recap
from races.tasks import generate_ai_recap_task

URL = 'https://example.org/reviews/2026'
TEXT = '반환점까지 완만한 오르막이었음.\n급수대는 다리 뒤에 있었음.\n출발 전에 짐을 맡겨야 함.'


def response(text: str = TEXT, citation: str = '', source: str = URL) -> dict[str, Any]:
    return {'output': [
        {'type': 'web_search_call', 'status': 'completed', 'action': {
            'type': 'search', 'sources': [{'type': 'url', 'url': source}],
        }},
        {'type': 'message', 'content': [{
            'type': 'output_text', 'text': text,
            'annotations': [{'type': 'url_citation', 'url': citation}] if citation else [],
        }]},
    ]}


@override_settings(LLM_PROVIDER='openai', LLM_API_KEY='fixture')
class RecapSearchTests(SimpleTestCase):
    def setUp(self) -> None:
        self.race = Race(title='강변 달리기', race_date=date(2026, 11, 15))
        self.post = self.enterContext(patch('httpx.post'))

    def test_original_page_url_can_replace_a_missing_annotation(self) -> None:
        for suffix in (f' ([후기]({URL}))', f'\n{URL}'):
            with self.subTest(suffix=suffix):
                self.post.reset_mock()
                self.post.return_value.json.return_value = response(TEXT + suffix)
                self.assertEqual(generate_recap(self.race), (TEXT, 'ok'))
                self.post.assert_called_once()

    def test_citation_after_each_sentence_preserves_all_three_lines(self) -> None:
        cited = '\n'.join(f'{line} {URL}' for line in TEXT.splitlines())
        self.post.return_value.json.return_value = response(cited)
        self.assertEqual(generate_recap(self.race), (TEXT, 'ok'))

    def test_missing_citation_gets_one_explicit_retry(self) -> None:
        self.post.return_value.json.side_effect = [response(), response(citation=URL)]
        self.assertEqual(generate_recap(self.race), (TEXT, 'ok'))
        first, second = [call.kwargs['json'] for call in self.post.call_args_list]
        self.assertIn('web_search_call.action.sources', first['include'])
        self.assertIn('web_search_call.action.sources', second['include'])
        self.assertIn('강변 달리기', second['input'])
        self.assertIn('출처', second['input'])
        self.assertNotEqual(first['input'], second['input'])

    def test_unverified_urls_are_rejected_after_exactly_two_attempts(self) -> None:
        own = 'https://www.endurohub.kr/races/self'
        for bad in (
            response(citation=URL + '/unrelated'),
            response(TEXT + ' ' + URL + '?id=9'),
            response(TEXT + ' ' + URL, source=''),
            response(TEXT + ' ' + own, source=own),
            response(citation=URL, source=''),
            response(TEXT + ' ' + URL + ' ' + URL + '/extra'),
            response(),
        ):
            with self.subTest(bad=bad):
                self.post.reset_mock()
                self.post.return_value.json.return_value = bad
                self.assertEqual(generate_recap(self.race), (None, 'rejected_no_citation'))
                self.assertEqual(self.post.call_count, 2)

    def test_absent_search_or_material_does_not_trigger_a_second_call(self) -> None:
        no_search = response(citation=URL)
        no_search['output'].pop(0)
        failed = response(citation=URL)
        failed['output'][0]['status'] = 'failed'
        for data, reason in [(no_search, 'rejected_no_search'), (failed, 'rejected_no_search'),
                             (response('NONE'), 'no_material')]:
            with self.subTest(reason=reason):
                self.post.reset_mock()
                self.post.return_value.json.return_value = data
                self.assertEqual(generate_recap(self.race), (None, reason))
                self.post.assert_called_once()


class RecapBatchTests(TestCase):
    def setUp(self) -> None:
        self.race = Race.objects.create(
            slug='recap-race', title='강변 달리기', race_date=date(2020, 11, 15),
            sport='running', location='서울', region='서울',
        )
        self.key = f'ai_recap:tried:{self.race.slug}'
        self.addCleanup(cache.delete, self.key)

    def test_only_weekly_task_reports_totals_once(self) -> None:
        counts = dict(total=12, generated=5, no_material=4, rejected=2, errors=1,
                      skipped_tried=8, skipped_existing=0)
        with patch('core.notifications.send_telegram') as send:
            with patch('races.services.ai_recap.generate_recap', return_value=(None, 'no_material')):
                generate_race_recaps(slug=self.race.slug)
            send.assert_not_called()
            with patch('races.services.ai_recap.generate_race_recaps', return_value=counts):
                generate_ai_recap_task()
            send.assert_called_once()
            message = send.call_args.args[0]
            for part in ('대상 12건', '생성 5건', '실패 7건', '후기 부족 4건', '근거 기각 2건', '오류 1건'):
                self.assertIn(part, message)

    def test_manual_retry_preserves_an_edit_made_during_search(self) -> None:
        def during_search(race: Race) -> tuple[str, str]:
            Race.objects.filter(pk=race.pk).update(ai_summary='운영자 입력')
            return '검색으로 생성한 요약', 'ok'

        with patch('races.services.ai_recap.generate_recap', side_effect=during_search):
            result = generate_race_recaps(slug=self.race.slug)
        self.race.refresh_from_db()
        self.assertEqual(self.race.ai_summary, '운영자 입력')
        self.assertEqual(result['skipped_existing'], 1)
        self.assertEqual(result['generated'], 0)

    def test_citation_and_material_wait_seven_and_thirty_days(self) -> None:
        for reason, days in [('rejected_no_citation', 7), ('no_material', 30)]:
            with self.subTest(reason=reason), patch(
                'races.services.ai_recap.generate_recap', return_value=(None, reason),
            ), patch('time.time', return_value=1800000000) as clock:
                cache.delete(self.key)
                generate_race_recaps()
                self.assertEqual(cache.get(self.key), reason)
                clock.return_value += days * 86400 - 1
                self.assertEqual(generate_race_recaps()['skipped_tried'], 1)
                clock.return_value += 1
                self.assertEqual(generate_race_recaps()['total'], 1)
