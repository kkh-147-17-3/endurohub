"""Explicit opt-in for billable model requests in the official page replay."""
import pytest


def pytest_addoption(parser):
    parser.addoption("--live-ai", action="store_true", help="Use the configured LLM API on local race snapshots")


def pytest_configure(config):
    if config.getoption("--live-ai"):
        from crawler.config import require_llm_key

        try:
            require_llm_key()
        except RuntimeError as exc:
            raise pytest.UsageError(str(exc)) from None
