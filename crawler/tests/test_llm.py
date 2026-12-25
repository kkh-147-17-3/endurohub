import runpy
import unittest
from unittest.mock import patch

from crawler import llm


class LlmCredentialsTests(unittest.TestCase):
    @patch.dict("os.environ", {}, clear=True)
    def test_default_models_and_explicit_override(self):
        with patch("dotenv.load_dotenv"):
            defaults = runpy.run_path(llm.config.__file__)
            self.assertEqual(defaults["MODEL"], "gpt-6.1-terra")
            self.assertEqual(defaults["EXTRACTION_MODEL"], "gpt-6.1-terra")
            with patch.dict("os.environ", CRAWLER_MODEL="custom"):
                self.assertEqual(runpy.run_path(llm.config.__file__)["MODEL"], "custom")

    @patch.dict("os.environ", LLM_API_KEY="shared", OPENAI_API_KEY="old", LLM_PROVIDER="openai",
                LLM_BASE_URL="https://llm.example/v1/")
    @patch("crawler.llm.ChatOpenAI")
    def test_uses_shared_key(self, chat):
        llm._get_llm("low", 100)
        self.assertEqual(chat.call_args.kwargs.get("api_key"), "shared")
        self.assertEqual(chat.call_args.kwargs.get("base_url"), "https://llm.example/v1")

    @patch.dict("os.environ", LLM_PROVIDER="anthropic", LLM_API_KEY="other-provider")
    @patch("crawler.llm.ChatOpenAI")
    def test_does_not_send_another_providers_key_to_openai(self, chat):
        with self.assertRaisesRegex(RuntimeError, "LLM_PROVIDER"):
            llm._get_llm("low", 100)
        chat.assert_not_called()

    @patch.dict("os.environ", LLM_API_KEY="  ", OPENAI_API_KEY="old", LLM_PROVIDER="openai")
    @patch("crawler.llm.ChatOpenAI")
    def test_does_not_allow_sdk_to_fall_back_to_legacy_key(self, chat):
        with self.assertRaisesRegex(RuntimeError, "LLM_API_KEY"):
            llm._get_llm("low", 100)
        chat.assert_not_called()
