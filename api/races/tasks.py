from io import StringIO
import logging
from typing import Any

from celery import shared_task
from django.conf import settings
from django.core.management import call_command
from django.db import OperationalError
from django.urls import reverse
from django.utils import timezone

from races.emails import send_crawl_report_email
from races.models import RacePendingChange
from races.review_mail import ReviewMailError, send_review_report
from races.services import MarathonCrawlerService
from races.services.instagram_review_intake import link_instagram_reviews, pending_instagram_cards

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def sync_indexnow() -> None:
    from races.services.indexnow import HOST, KEY, race_pages, sync_pages

    if settings.INDEXNOW_ENABLED:
        sync_pages(HOST, KEY, race_pages)


@shared_task(ignore_result=True)
def sync_blog_indexnow() -> None:
    from races.services.indexnow import BLOG, BLOG_KEY, blog_pages, sync_pages

    if settings.INDEXNOW_BLOG_ENABLED:
        sync_pages(BLOG, BLOG_KEY, blog_pages)


@shared_task(ignore_result=True, autoretry_for=(OperationalError, OSError), retry_backoff=60, retry_kwargs={'max_retries': 4})
def schedule_verifications() -> None:
    from races.services.verification_schedule import dispatch

    dispatch()


@shared_task(ignore_result=True, autoretry_for=(OperationalError,), retry_backoff=60, retry_kwargs={'max_retries': 4})
def receive_verification(snapshot: dict[str, Any], report: dict[str, Any]) -> None:
    from races.services.verification import record

    record(snapshot, report)


def _pending_review_report() -> dict[str, Any]:
    changes = RacePendingChange.objects.filter(status='pending').select_related('race')
    pending = []
    for change in changes:
        race = change.race
        path = reverse('admin:races_racependingchange_change', args=[change.pk])
        source_url = race.source_url or race.official_url
        if change.source in {'organizer', 'reg_status'}:
            source_url = (change.organizer_data or {}).get('url') or race.official_url or race.source_url
        pending.append({
            'pending_id': change.pk,
            'title': race.title,
            'discipline': race.sport,
            'event_date': race.race_date.isoformat(),
            'event_end_date': race.race_end_date.isoformat() if race.race_end_date else None,
            'source_url': source_url,
            'admin_url': settings.APP_URL.rstrip('/') + path,
            'changes': {change.field_name: {'old': change.old_value, 'new': change.new_value}},
            'reason': f'{change.field_label} 변경을 승인하거나 거부해 주세요.',
        })
    return {'source': 'race_pending_changes', 'checked_at': timezone.now().isoformat(), 'pending': pending}


@shared_task(
    ignore_result=True,
    autoretry_for=(ReviewMailError, OperationalError),
    retry_backoff=60,
    retry_kwargs={'max_retries': 4},
)
def notify_race_review(report: dict[str, Any] | None = None) -> bool:
    """A scheduled run rechecks all open requests, including image uploads and pending-only crawls."""
    if report is None:
        report = {**_pending_review_report(), 'instagram_review': pending_instagram_cards()}
    else:
        report = link_instagram_reviews(report)
    return send_review_report(report)


@shared_task(ignore_result=True, autoretry_for=(OperationalError,), retry_backoff=60, retry_kwargs={'max_retries': 4})
def process_official_races(report: dict[str, Any]) -> None:
    """Only the scheduled organizer job can request imports. Mail delivery stays read-only."""
    from races.services.official_import import import_scheduled

    remaining = import_scheduled(report) if settings.RACE_AUTO_IMPORT_ENABLED else report
    notify_race_review.delay(remaining)


@shared_task(ignore_result=True)
def preview_triathlon_task() -> None:
    try:
        call_command('preview_triathlon', notify_admin=True, auto_import=settings.RACE_AUTO_IMPORT_ENABLED,
                     stdout=StringIO())
    except Exception:
        message = '대한철인3종협회 미리보기 작업에 실패했습니다.'
        notify_race_review.delay({
            'source': 'triathlon_federation', 'status': 'failed', 'checked_at': timezone.now().isoformat(),
            'issues': [{'message': message}],
        })
        raise RuntimeError(message) from None


@shared_task(ignore_result=True)
def crawl_marathon_task(year: int | None = None, month: int | None = None, with_details: bool = True) -> None:
    service = MarathonCrawlerService()
    crawl_func = service.crawl_with_details if with_details else service.crawl
    years = service.target_years(year)
    # 한쪽 연도의 수집이 실패해도 다른 연도는 저장하고, 성공한 결과는 한 통으로 보고한다.
    results: dict[int, dict[str, Any]] = {}
    errors = []
    for target_year in years:
        try:
            results[target_year] = crawl_func(year=target_year, month=month, dry_run=False)
        except Exception as exc:
            logger.exception('Marathon crawl failed for %d', target_year)
            errors.append(exc)

    if not results:
        raise errors[0]

    result: dict[str, Any] = {
        key: sum(batch[key] for batch in results.values())
        for key in ('total', 'created', 'updated', 'skipped')
    }
    result['success'] = not errors
    for key in ('createdRaces', 'updatedRaces'):
        result[key] = [item for batch in results.values() for item in batch[key]]
    review = [entry for batch in results.values() for entry in batch.get('review', [])]
    if review:
        notify_race_review.delay({
            'source': 'marathon_crawler', 'checked_at': timezone.now().isoformat(), 'review': review,
        })
    email_sent = send_crawl_report_email(
        result,
        crawl_type='detailed' if with_details else 'basic',
    )
    logger.info(
        'Crawl marathon task completed' if not errors else 'Crawl marathon task partially completed',
        extra={
            'year': year,
            'years': list(results),
            'month': month,
            'with_details': with_details,
            'created_count': result.get('created', 0),
            'updated_count': result.get('updated', 0),
            'skipped_count': result.get('skipped', 0),
            'email_sent': email_sent,
        },
    )
    if errors:
        raise errors[0]


@shared_task(ignore_result=True)
def fetch_weather_task(days: int = 16) -> None:
    call_command('fetch_weather', days=days)
    logger.info('Fetch weather task completed', extra={'days': days})


@shared_task(ignore_result=True)
def update_registration_status_task() -> None:
    from races.services.reg_status import update_registration_status

    summary = update_registration_status()
    logger.info('Update registration status task completed', extra=summary)


@shared_task(ignore_result=True)
def generate_ai_recap_task(limit: int = 20) -> None:
    from core.notifications import send_telegram
    from races.services.ai_recap import generate_race_recaps

    summary = generate_race_recaps(limit=limit, sleep=1.0)
    logger.info('Generate AI recap task completed', extra=summary)
    failed = summary['no_material'] + summary['rejected'] + summary['errors']
    send_telegram(
        f"<b>AI 3줄 대회 요약</b> · {timezone.localdate():%Y-%m-%d}\n"
        f"대상 {summary['total']}건 · 생성 {summary['generated']}건 · 실패 {failed}건\n"
        f"후기 부족 {summary['no_material']}건 · 근거 기각 {summary['rejected']}건 · 오류 {summary['errors']}건\n"
        f"재시도 대기 {summary['skipped_tried']}건 · 기존 요약 보존 {summary['skipped_existing']}건"
    )
