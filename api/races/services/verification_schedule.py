from calendar import monthrange
from datetime import date, datetime, time, timedelta

from celery import current_app
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from races.models import Race
from races.publication import public_races
from races.services.marathon_crawler import MarathonCrawlerService
from races.status import cancellation_query


def deadline(race: Race) -> datetime:
    if not race.schedule_under_review:
        return timezone.make_aware(datetime.combine(race.race_date, time.min)) - timedelta(microseconds=1)
    created = race.created_at
    if timezone.is_naive(created):
        created = timezone.make_aware(created, timezone.get_default_timezone())
    first = timezone.localtime(created)
    years, month = divmod(first.month - 1 + 5, 12)
    year = first.year + years
    return first.replace(year=year, month=month + 1, day=min(first.day, monthrange(year, month + 1)[1]))


def dispatch(year: int | None = None, *, preview: bool = False, llm: bool = False,
             retry_on: date | None = None, recheck_retry: bool = False) -> int:
    if recheck_retry and retry_on is None:
        raise ValueError('재검증할 최초 실패일이 필요합니다.')
    today = timezone.localdate()
    tonight = timezone.make_aware(datetime.combine(today, time.max))
    years = MarathonCrawlerService.target_years(year)
    candidates = public_races().exclude(cancellation_query()).filter(
        Q(race_date__year__in=years, race_date__gt=today) | Q(schedule_under_review=True),
    )
    count = 0
    if year is not None:
        candidates = candidates.filter(race_date__year=year)
    if retry_on is not None:
        candidates = candidates.filter(verifications__scheduled_on=retry_on, verifications__pages=0,
                                       verifications__completed=True)
    for pk in candidates.order_by('pk').values_list('pk', flat=True):
        with transaction.atomic():
            race = candidates.select_for_update().filter(pk=pk).first()
            if not race or timezone.now() > deadline(race):
                continue
            if retry_on is not None:
                history = race.verifications.order_by('-pk')
                latest = history.first()
                if recheck_retry:
                    # One explicit follow-up after the original retry, even if it recovered.
                    if not latest or latest.scheduled_on is not None or not latest.completed:
                        continue
                    latest = history[1:2].first()
                if not latest or latest.scheduled_on != retry_on or latest.pages or not latest.completed:
                    continue
            elif race.verifications.filter(scheduled_on=today).exists():
                continue
            count += 1
            if preview:
                continue
            run = race.verifications.create(pages=0, scheduled_on=None if retry_on else today,
                                            checked_at=timezone.now())
            snapshot = dict(id=pk, title=race.title, raceDate=race.race_date.isoformat(),
                            scheduleUnderReview=race.schedule_under_review, years=list(years),
                            deadline=min(deadline(race), tonight).isoformat(), llm=llm,
                            raceEndDate=str(race.race_end_date or ''), officialUrl=race.official_url,
                            registrationStart=str(race.registration_start or ''), run=run.pk)
        try:
            current_app.send_task('crawler.verify_race', args=[snapshot], queue='crawler', ignore_result=True)
        except Exception as exc:
            race.verifications.filter(pk=run.pk, completed=False).update(
                scheduled_on=None, completed=True, issues=[{'message': f'큐 전송 실패 ({type(exc).__name__})'}],
            )
            raise
    return count
