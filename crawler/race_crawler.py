"""오케스트레이션 — 분기(cold/hot) + 검증 + 복구 + 사람 게이트.

세부 로직은 책임별 모듈로 분리되어 있다:
  config / models / llm / tools / extract / validate / store / discovery
이 파일은 그것들을 엮는 슬림 진입점만 담는다.
"""
import logging
from datetime import datetime, timezone

from .models import ExtractionRecipe, ImageCache, RecipeBuildFailed, Row, SiteConfig
from .discovery import build_recipe
from .extract import execute_recipe
from .validate import validate
from .store import load_recipe, save_recipe, stage_for_review

logger = logging.getLogger("marathon_crawler")


def _notify_review(site: SiteConfig, rows: list[Row], errors: list[str]) -> None:
    from .celery_app import queue_review_report

    # 레시피가 요청하지 않은 필드나 원본 페이지 내용은 보고서에 포함하지 않는다.
    review = [{
        "title": row.get("name") or "대회명 미확인",
        "event_date": row.get("date"),
        "location": row.get("location"),
        "registration_start": row.get("reg_open"),
        "registration_end": row.get("reg_close"),
        "registration_url": row.get("register_url"),
        "source_url": site.list_url,
        "reason": f"참가비  {row['fee']}" if row.get("fee") else "",
    } for row in rows]
    queue_review_report({
        "source": "일반 대회 수집",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "notice": f"검토할 원본 파일은 staged/{site.id}.jsonl입니다." if rows else "",
        "review": review,
        "issues": [{"title": f"수집 사이트 #{site.id} 확인 필요", "source_url": site.list_url,
                    "message": message} for message in errors],
    })


def _new_recipe(site: SiteConfig) -> ExtractionRecipe:
    try:
        recipe = build_recipe(site.base_url, site.sample_url)
    except RecipeBuildFailed:
        _notify_review(site, [], ["대회 추출 규칙을 만들지 못했습니다. 페이지 구조를 확인하세요."])
        raise
    save_recipe(site.id, recipe)
    return recipe


def scrape_site(site: SiteConfig) -> None:
    logger.info("=== scrape_site: %s ===", site.base_url)
    cache: ImageCache = {}                               # 이미지 해시 -> vision 결과 (이번 실행 동안)
    recipe = load_recipe(site.id)                        # ← '라우터' = 스토어 조회 (LLM 아님)
    if recipe is None:                                   # 새 사이트 → cold path (드물게)
        logger.info("레시피 없음 → cold path (build)")
        recipe = _new_recipe(site)
    else:
        logger.info("레시피 있음 (v%d) → hot path", recipe.version)

    rows = execute_recipe(recipe, site.list_url, cache)  # hot path (매번)
    errors = validate(rows)                              # 싼 게이트

    if errors:                                           # 깨짐 → cold path로 복구
        logger.warning("검증 실패 → 복구 (레시피 재생성)")
        recipe = _new_recipe(site)
        rows = execute_recipe(recipe, site.list_url, cache)
        errors = validate(rows)                          # 복구 후에도 검증 — 조용히 깨진 데이터 stage 방지
        if errors:
            logger.error("복구 후에도 검증 실패 — 사람 확인 필요: %s", errors[:3])

    stage_for_review(site.id, rows)                      # diff + 사람 게이트 (파일 스테이징)
    _notify_review(site, rows, errors)
    logger.info("=== scrape_site 완료: %d rows staged ===", len(rows))


def crawl_all(sites: list[SiteConfig]) -> None:
    """바깥 루프: 스케줄러(Celery beat 등)가 사이트별로 주기 실행."""
    for site in sites:
        scrape_site(site)
