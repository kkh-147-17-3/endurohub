from datetime import date
from runpy import run_path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from config import settings
from races import nl_search
from races.models import Race
from races.services import ai_summary, reg_status


@override_settings(LLM_PROVIDER='openai', LLM_API_KEY='fixture', LLM_MODEL='')
class LLMModelTests(SimpleTestCase):
    def setUp(self) -> None:
        self.post = self.enterContext(patch('httpx.post'))
        self.post.return_value.json.return_value = {'choices': [{'message': {'content': '{}'}}]}
        self.race = Race(title='서울 마라톤', race_date=date(2027, 3, 7),
                         description='달리기 구간마다 급수대와 의료 지원 인력이 배치됩니다. ' * 3)

    def request_search_status_and_summary(self) -> None:
        nl_search.interpret_query('서울 마라톤', date(2027, 1, 1))
        reg_status._judge(self.race, '참가 신청이 마감되었습니다.')
        ai_summary.generate_summary(self.race)

    def test_openai_defaults_to_terra_unless_a_model_is_set(self) -> None:
        for model, expected in (('', 'gpt-6.1-terra'), ('custom-model', 'custom-model')):
            with self.subTest(model=model), self.settings(LLM_MODEL=model):
                self.post.reset_mock()
                self.request_search_status_and_summary()
                self.assertEqual([call.kwargs['json']['model'] for call in self.post.call_args_list],
                                 [expected] * 3)

    @override_settings(LLM_PROVIDER='anthropic')
    def test_anthropic_keeps_its_own_models(self) -> None:
        with patch('anthropic.Anthropic') as client:
            create = client.return_value.with_options.return_value.messages.create
            self.request_search_status_and_summary()
            self.assertEqual([call.kwargs['model'] for call in create.call_args_list],
                             ['claude-opus-4-8', 'claude-opus-4-8', 'claude-opus-5'])
            self.post.assert_not_called()

    def test_recap_model_uses_explicit_then_shared_then_default_model(self) -> None:
        for shared, recap, expected in (
            ('search-model', 'recap-model', 'recap-model'),
            ('search-model', '', 'search-model'),
            (' ', ' ', 'gpt-6.1-terra'),
        ):
            with self.subTest(shared=shared, recap=recap):
                with patch.dict('os.environ', {'LLM_MODEL': shared, 'AI_RECAP_MODEL': recap}, clear=True):
                    self.assertEqual(run_path(settings.__file__)['AI_RECAP_MODEL'], expected)
