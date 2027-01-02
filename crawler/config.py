"""설정 — .env 로드 + 상수. Django 비의존."""
import logging
import os
from pathlib import Path
import traceback


def _load_env() -> None:
    """레포 루트의 .env / api/.env 를 best-effort 로드 (이미 설정된 값은 override 안 함)."""
    try:
        from dotenv import load_dotenv
        root = Path(__file__).resolve().parent.parent
        load_dotenv(root / ".env")
        load_dotenv(root / "api" / ".env")
    except Exception:
        pass


_load_env()


def require_llm_key() -> str:
    key = os.environ.get("LLM_API_KEY", "").strip()
    if not key:
        raise RuntimeError("LLM_API_KEY가 필요합니다")
    if os.environ.get("LLM_PROVIDER", "openai").strip().lower() != "openai":
        raise RuntimeError("크롤러 판독에는 LLM_PROVIDER=openai가 필요합니다")
    return key


def log_failure(logger: logging.Logger, label: str, exc: Exception) -> None:
    """Log where an isolated failure happened. Exception text can hold tokens or signed URLs."""
    frames = "".join(traceback.format_tb(exc.__traceback__))
    logger.error("%s (%s)\nTraceback (most recent call last):\n%s", label, type(exc).__name__, frames.rstrip())


def llm_base_url() -> str:
    return os.environ.get("LLM_BASE_URL", "").strip().rstrip("/") or "https://api.openai.com/v1"


DEFAULT_MODEL = "gpt-6.1-terra"
MODEL: str = os.environ.get("CRAWLER_MODEL", "").strip() or DEFAULT_MODEL
EFFORT_FAST: str = "low"               # vision(비도구 호출)용 reasoning_effort
EXTRACTION_MODEL: str = os.environ.get("CRAWLER_EXTRACTION_MODEL", "").strip() or DEFAULT_MODEL
EXTRACTION_EFFORT: str = os.environ.get("CRAWLER_EXTRACTION_REASONING_EFFORT", "").strip() or "high"
TARGET_FIELDS: list[str] = ["name", "date", "location", "reg_open", "reg_close", "register_url", "fee"]
STORE_DIR: Path = Path(os.environ.get("CRAWLER_STORE", Path(__file__).resolve().parent / "store"))

# 보강(enrich) 잡 — Django admin API 연동 (크롤러는 ORM 대신 HTTP로만 통신)
API_BASE: str = os.environ.get("CRAWLER_API_BASE", "http://localhost:8000")
ADMIN_SECRET: str = os.environ.get("ADMIN_SECRET", "")
