"""Select opted-in members at delivery time. No recipient or message is stored in Celery."""
import logging
from datetime import date, datetime, timedelta
from itertools import groupby

from django.db.models import Count, Q, QuerySet
from django.utils import timezone

from accounts.models import EmailDelivery, RaceEmailChange, RaceRecord, UserProfile
from accounts.notification_content import build_notification
from accounts.race_changes import current_changes
from races.models import Race, RaceEditionAlert, RaceFavorite, RaceParticipation
from races.services.race_editions import edition_alert_eligible, next_edition
from races.services.recommendations import eligible_races

logger = logging.getLogger(__name__)


def _subscribers(kind: str) -> QuerySet[UserProfile]:
    return UserProfile.email_recipients().filter(**{f'email_{kind}': True})


def _audience(kind: str, race: Race, *, as_of: datetime | None = None) -> QuerySet[UserProfile]:
    profiles = _subscribers(kind)
    bookmarks = RaceFavorite.objects.filter(race=race)
    # An old tentative plan may outlive an unsaved bookmark. Only an explicit
    # bookmark or a confirmed entry establishes a current subscription.
    plans = RaceParticipation.objects.filter(race=race, status=RaceParticipation.STATUS_GOING)
    if as_of:
        bookmarks = bookmarks.filter(created_at__lte=as_of)
        plans = plans.filter(created_at__lte=as_of)
        profiles = profiles.filter(
            Q(email_changes_since__isnull=True) | Q(email_changes_since__lte=as_of),
        )
    going = plans.values('user_id')
    if kind in ('race_eve', 'record_reminder'):
        profiles = profiles.filter(user_id__in=going)
    else:
        profiles = profiles.filter(
            Q(user_id__in=bookmarks.values('user_id')) | Q(user_id__in=going),
        )
        if kind in ('registration_open', 'registration_closing'):
            profiles = profiles.exclude(user_id__in=going)
    return profiles.exclude(user_id__in=RaceRecord.objects.filter(race=race).values('user_id'))


def _deliver(
    profile: UserProfile, kind: str, key: str, today: date, race: Race | None = None, *,
    changes: list[dict[str, str]] | None = None, count: int = 0, personal_bests: int = 0,
) -> bool:
    # Reserve before contacting SMTP. A second worker or a repeated tick cannot
    # claim this event. Never retry an unknown outcome after a worker crash.
    claim, created = EmailDelivery.objects.get_or_create(profile=profile, event_key=key)
    if not created:
        return claim.sent_at is not None
    try:
        planned_codes = None
        if kind == 'race_eve' and race:
            planned_codes = RaceParticipation.objects.filter(
                user_id=profile.user_id, race=race, status=RaceParticipation.STATUS_GOING,
            ).values_list('planned_codes', flat=True).first()
        message = build_notification(
            kind, profile, race, today=today, changes=changes, year=today.year,
            count=count, personal_bests=personal_bests, planned_codes=planned_codes,
        )
        if message.send(fail_silently=False) != 1:
            raise RuntimeError('Email backend did not accept the message')
    except Exception:
        claim.delete()
        logger.exception('Notification failed: profile=%s event=%s', profile.pk, key)
        return False
    claim.sent_at = timezone.now()
    claim.save(update_fields=['sent_at'])
    return True


def _due(race: Race, kind: str, today: date) -> date | None:
    """Return the date identifying this event, shared by the D-1 and D-day checks."""
    status = race.computed_status
    if race.event_review or status == 'cancelled':
        return None
    end = race.race_end_date or race.race_date
    tomorrow = today + timedelta(days=1)
    if kind == 'record_reminder':
        return end if end == today - timedelta(days=1) else None
    if end < today or status == 'finished':
        return None
    if kind == 'race_eve':
        return race.race_date if race.race_date == tomorrow else None
    if race.registration_review:
        return None
    start, close = race.registration_start, race.registration_end
    if status == 'registration_closed' or (close and close < today):
        return None
    if kind == 'registration_open' and start and start <= race.race_date:
        if close and close < start:
            return None
        if start == tomorrow and status != 'registration_open':
            return start
        if start == today and status == 'registration_open':
            return start
    if kind == 'registration_closing' and close == today + timedelta(days=3):
        if status == 'registration_open' and (not start or start <= today):
            return close
    return None


def _send_for_race(kind: str, race: Race, today: date) -> None:
    due = _due(race, kind, today)
    if due is None:
        return
    key = f'{kind}:{race.pk}:{due}'
    audience = _audience(kind, race).exclude(emaildelivery__event_key=key)
    if kind == 'registration_closing' and race.registration_start == today:
        # The opening message already includes the deadline for this short window.
        audience = audience.exclude(email_registration_open=True)
    recent = []
    if kind == 'race_eve':
        recent = _combine_changes(list(RaceEmailChange.objects.filter(
            race=race, created_at__gte=timezone.now() - timedelta(days=7),
        ).order_by('pk')))
    for pk in audience.values_list('pk', flat=True).iterator(chunk_size=250):
        # A schedule, a cancellation, an opt-out or a new result may arrive
        # while a large race is being delivered. Recheck before sending.
        current = Race.objects.filter(pk=race.pk).first()
        if not current or _due(current, kind, today) != due:
            return
        profile = audience.filter(pk=pk).first()
        if profile is not None:
            _deliver(profile, kind, key, today, current, changes=current_changes(current, recent) if recent else None)


def _send_recaps(today: date) -> None:
    key = f'season_recap:{today.year}'
    records = RaceRecord.objects.filter(
        race__race_date__year=today.year, merge_source_race_id__isnull=True,
    )
    profiles = _subscribers('season_recap').filter(user_id__in=records.values('user_id')).exclude(
        emaildelivery__event_key=key,
    )
    for pk in profiles.values_list('pk', flat=True).iterator(chunk_size=250):
        profile = profiles.filter(pk=pk).first()
        if profile is None:
            continue
        stats = records.filter(user_id=profile.user_id).aggregate(
            total=Count('pk'), bests=Count('pk', filter=Q(is_personal_best=True)),
        )
        if stats['total']:
            _deliver(profile, 'season_recap', key, today, count=stats['total'], personal_bests=stats['bests'])


def _send_edition_alerts(today: date) -> None:
    pending = RaceEditionAlert.objects.filter(sent_at__isnull=True)
    for race in Race.objects.filter(pk__in=pending.values('race_id')).iterator():
        if not edition_alert_eligible(race) or not (edition := next_edition(race)):
            continue
        alerts = pending.filter(race=race)
        for pk in alerts.values_list('pk', flat=True).iterator(chunk_size=250):
            # Check both races again without rescanning every candidate for every recipient.
            source = Race.objects.filter(pk=race.pk, updated_at=race.updated_at).first()
            if not source or not edition_alert_eligible(source) or not eligible_races(include_closed=True).filter(
                pk=edition.pk, updated_at=edition.updated_at,
            ).exists():
                break
            profile = UserProfile.email_recipients().filter(
                user_id__in=alerts.filter(pk=pk).values('user_id'),
            ).first()
            if profile and _deliver(profile, 'next_edition', f'next_edition:{pk}', today, edition):
                pending.filter(pk=pk).update(sent_at=timezone.now())


def send_scheduled_notifications() -> None:
    now = timezone.localtime()
    today = now.date()
    tomorrow = today + timedelta(days=1)
    if now.hour == 9:
        if now.minute == 0:
            _send_edition_alerts(today)
        yesterday = today - timedelta(days=1)
        groups = {
            'registration_open': Q(registration_start__in=[today, tomorrow]),
            'registration_closing': Q(registration_end=today + timedelta(days=3)),
            'record_reminder': Q(race_end_date=yesterday) | Q(race_end_date__isnull=True, race_date=yesterday),
        }
        for kind, condition in groups.items():
            for race in Race.objects.filter(condition, schedule_under_review=False).iterator():
                _send_for_race(kind, race, today)
    elif now.hour == 18:
        for race in Race.objects.filter(race_date=tomorrow, schedule_under_review=False).iterator():
            _send_for_race('race_eve', race, today)
        if (today.month, today.day) == (12, 31):
            _send_recaps(today)


def _combine_changes(edits: list[RaceEmailChange]) -> list[dict[str, str]]:
    # Multiple approvals of the same field in one batch should only show
    # the original and final values. Suppress edits that were reverted.
    result: dict[str, dict[str, str]] = {}
    for edit in edits:
        for change in edit.changes:
            result.setdefault(change['field_label'], dict(change))['new_value'] = change['new_value']
    return [c for c in result.values() if c['new_value'] != c['old_value']]


def _notify_changes(race: Race, edits: list[RaceEmailChange], today: date) -> bool:
    """A failed recipient must not cause earlier recipients to miss corrections."""
    keys = {f'race_changes:{race.pk}:{edit.pk}': edit.pk for edit in edits}
    latest = edits[-1]
    key = f'race_changes:{race.pk}:{latest.pk}'
    profiles = _audience('race_changes', race, as_of=latest.created_at)
    complete = True
    for pk in profiles.values_list('pk', flat=True).iterator(chunk_size=250):
        profile = profiles.filter(pk=pk).first()
        if profile is None:
            continue
        claims = dict(EmailDelivery.objects.filter(
            profile=profile, event_key__in=keys,
        ).values_list('event_key', 'sent_at'))
        if None in claims.values():
            # Another worker is mid-send. Let it complete or release the claim.
            complete = False
            continue
        if key in claims:
            continue
        unseen = edits
        if len(edits) > 1:
            # A member may join or opt in between edits in the same batch.
            joined = [
                item for item in (
                    RaceFavorite.objects.filter(race=race, user_id=profile.user_id).values_list('created_at', flat=True).first(),
                    RaceParticipation.objects.filter(
                        race=race, user_id=profile.user_id, status=RaceParticipation.STATUS_GOING,
                    ).values_list('created_at', flat=True).first(),
                ) if item
            ]
            if not joined:
                continue
            since = max(min(joined), profile.email_changes_since or min(joined))
            last_sent = max((keys[k] for k in claims), default=0)
            unseen = [edit for edit in edits if edit.pk > last_sent and edit.created_at >= since]
        # A reviewer can flag the date or replace an approved value during
        # delivery. Never reuse the first recipient's schedule for the batch.
        current = Race.objects.filter(pk=race.pk, schedule_under_review=False).first()
        if not current or (current.race_end_date or current.race_date) < today:
            break
        if current.computed_status == 'cancelled' and race.computed_status != 'cancelled':
            break
        changes = current_changes(current, _combine_changes(unseen))
        if changes and not _deliver(profile, 'race_changes', key, today, current, changes=changes):
            complete = False
    return complete


def send_change_notifications() -> None:
    now = timezone.now()
    today = timezone.localdate(now)
    pending = RaceEmailChange.objects.filter(processed_at__isnull=True)
    # Do not deliver stale changes after an extended outage.
    pending.filter(created_at__lt=now - timedelta(days=1)).update(processed_at=now)
    rows = pending.filter(created_at__lte=now).order_by('race_id', 'pk')
    for race_id, batch in groupby(rows, key=lambda item: item.race_id):
        edits = list(batch)
        race = Race.objects.filter(pk=race_id).first()
        if race and not race.schedule_under_review and (race.race_end_date or race.race_date) >= today:
            if not _notify_changes(race, edits, today):
                continue
        pending.filter(pk__in=[row.pk for row in edits]).update(processed_at=now)
