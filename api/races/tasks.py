import logging
from typing import Any

from celery import shared_task
from django.core.management import call_command

from races.emails import send_crawl_report_email
from races.services import MarathonCrawlerService

logger = logging.getLogger(__name__)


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
    from races.services.ai_recap import generate_race_recaps

    summary = generate_race_recaps(limit=limit, sleep=1.0)
    logger.info('Generate AI recap task completed', extra=summary)
