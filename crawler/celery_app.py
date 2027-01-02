"""크롤러 전용 Celery 워커 — api 의 beat 가 이름('crawler.enrich')으로 발행한 태스크를 받는다.

api 컨테이너와 브로커(redis)만 공유하고 코드는 공유하지 않는다:
  - beat 쪽: settings.CELERY_BEAT_SCHEDULE 에서 task='crawler.enrich', queue='crawler' 로 발행
  - 이 워커: celery -A crawler.celery_app worker -Q crawler
DB 접근은 admin API(HTTP)로만 한다 — Django 비의존 원칙 유지.
"""
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path

from celery import Celery

from . import config  # .env 로드 부수효과 포함


def _broker_url() -> str:
    url = os.environ.get("CELERY_BROKER_URL")
    if url:
        return url
    host = os.environ.get("REDIS_HOST", "localhost")
    port = os.environ.get("REDIS_PORT", "6379")
    password = os.environ.get("REDIS_PASSWORD", "")
    auth = f":{password}@" if password else ""
    return f"redis://{auth}{host}:{port}/0"


app = Celery("crawler", broker=_broker_url())
app.conf.update(
    task_default_queue="crawler",
    timezone="Asia/Seoul",
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    worker_concurrency=1,          # Playwright 브라우저를 띄우므로 동시 실행 1개로 제한
)


def queue_review_report(report: dict, *, scheduled: bool = False) -> bool:
    """Send only actionable rows to Django. The recipient is configured on the API worker."""
    payload = {key: report[key] for key in ("source", "checked_at", "status", "notice") if key in report}
    groups = ("pending", "review", "duplicates", "changes", "new", "issues")
    for key in groups:
        items = [item for item in report.get(key, []) if item.get("kind") != "filtered"]
        if items:
            payload[key] = items
    if not payload.keys() & set(groups) and payload.get("status") not in ("failed", "blocked"):
        return False
    task = "races.tasks.notify_race_review"
    if (scheduled and report.get("source") == "official_organizers" and report.get("db_write") is False
            and report.get("status") in ("ok", "partial") and (payload.get("new") or payload.get("changes"))):
        task = "races.tasks.process_official_races"
        payload["db_write"] = False
        payload.setdefault("new", [])
        payload.setdefault("changes", [])
        if report.get("calendar_new"):
            from .official_comparison import scheduled_proposals
            payload["new"] = scheduled_proposals(report)
    app.send_task(task, args=[payload], queue="celery",
                  ignore_result=True, argsrepr="(race review report,)")
    return True


@app.task(name='crawler.verify_race')
def verify_race(snapshot):
    from .verification import verify

    report = dict(pages=0, fields=[], events=[], issues=[])
    if datetime.now(timezone.utc) > datetime.fromisoformat(snapshot['deadline']):
        report['issues'].append({'message': '수집 기간 만료'})
    else:
        try:
            report = verify(snapshot)
        except Exception as exc:
            config.log_failure(logging.getLogger(__name__), '공식 안내 확인 실패', exc)
            report['issues'].append({'message': type(exc).__name__})
    app.send_task('races.tasks.receive_verification', args=[snapshot, report], queue='celery',
                  ignore_result=True, argsrepr='(official verification,)')


@app.task(name="crawler.enrich")
def enrich_task(limit=None, dry_run=False, race_ids=None):
    from .enrich import run

    return run(limit=limit, dry_run=dry_run, race_ids=race_ids)


def _log_discovery(report: dict) -> None:
    logger = logging.getLogger(__name__)
    discovery = report.get("discovery", {})
    counts = report.get("discipline_counts", {})
    for sport in sorted(discovery.keys() | counts.keys()):
        found = discovery.get(sport, {})
        totals = counts.get(sport, {})
        logger.info("race_crawl source=official sport=%s found=%d active=%d new=%d changes=%d review=%d errors=%d",
                    sport, found.get("found", 0), found.get("in_period", 0), totals.get("new", 0),
                    totals.get("changes", 0), totals.get("review", 0) + totals.get("duplicates", 0),
                    sum(issue.get("discipline") == sport for issue in report.get("issues", [])))
    accounts = report.get("instagram_accounts", [])
    logger.info("race_crawl source=instagram accounts=%d posts=%d coverage_warnings=%d unassigned_issues=%d",
                len(accounts), sum(a.get("posts", 0) for a in accounts),
                sum(i.get("kind") == "coverage" for i in report.get("issues", [])),
                sum(not i.get("discipline") for i in report.get("issues", [])))


def _check_post_coverage(report: dict, latest: Path, limit: int) -> None:
    if not limit or not report.get("instagram_accounts"):
        return
    try:
        previous = json.loads(latest.read_text(encoding="utf-8"))
        checked = datetime.fromisoformat(previous["checked_at"])
        known = {row["username"] for row in previous.get("instagram_accounts", []) if not row.get("error")}
    except (OSError, ValueError, KeyError, TypeError):
        known = set()
    for row in report["instagram_accounts"]:
        if row["posts"] < limit:
            continue
        if row["username"] in known and datetime.fromisoformat(row["oldest"]) <= checked:
            continue
        report["issues"].append({"username": row["username"], "kind": "coverage",
                                 "message": f"최근 {limit}건 조회 한도 도달. 이전 게시물 누락 가능"})
        if report["status"] == "ok":
            report["status"] = "partial"


@app.task(name="crawler.official_preview")
def official_preview_task():
    """Persist the preview before sending eligible proposals to Django for revalidation."""
    from .official_preview import run, write_report

    directory = Path(os.getenv("OFFICIAL_RACE_REPORT_DIR") or config.STORE_DIR / "official")
    try:
        posts = min(5, int(os.environ.get("OFFICIAL_RACE_INSTAGRAM_POSTS", "5")))
        report = run(cache=directory / "cache", instagram_posts=posts)
        _check_post_coverage(report, directory / "latest.json", posts)
        _log_discovery(report)
        name = "failed.json" if report["status"] == "failed" else "latest.json"
        write_report(directory / name, report)
    except Exception as exc:
        queue_review_report({
            "source": "official_organizers", "checked_at": datetime.now(timezone.utc).isoformat(),
            "status": "failed", "issues": [{"message": f"공식 대회 수집·대조 또는 보고서 저장 실패 ({type(exc).__name__})"}],
        })
        raise
    queue_review_report(report, scheduled=True)
    if report["status"] == "failed":
        raise RuntimeError("주최사 대회 수집 실패. failed.json을 확인하세요.")
    return {"status": report["status"], "counts": report["counts"],
            "review": len(report["review"]), "issues": len(report["issues"])}
