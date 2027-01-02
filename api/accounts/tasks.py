import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def send_welcome_email_task(user_id: int) -> None:
    """Send welcome email to a newly registered user."""
    from accounts.emails import send_welcome_email
    from accounts.models import UserProfile

    try:
        profile = UserProfile.objects.select_related('user').get(user_id=user_id)
    except UserProfile.DoesNotExist:
        logger.warning('UserProfile not found for user_id=%s', user_id)
        return

    send_welcome_email(profile)


@shared_task(ignore_result=True)
def send_weekly_digest_task() -> None:
    """Send weekly digest email to all opted-in users."""
    from accounts.emails import send_weekly_digest_email
    from accounts.models import UserProfile

    sent = 0
    failed = 0
    for profile in UserProfile.email_recipients():
        success = send_weekly_digest_email(profile)
        if success:
            sent += 1
        else:
            failed += 1

    logger.info(
        'Weekly digest completed: sent=%d, failed=%d, total=%d',
        sent, failed, sent + failed,
    )


@shared_task(ignore_result=True)
def send_new_races_alert_task() -> None:
    """Check for races added in the last hour and notify opted-in users."""
    from datetime import timedelta

    from django.utils import timezone

    from accounts.emails import send_new_races_alert
    from races.models import Race

    one_hour_ago = timezone.now() - timedelta(hours=1)
    new_races = Race.objects.upcoming().filter(created_at__gte=one_hour_ago)

    count = new_races.count()
    if count == 0:
        logger.info('No new races in the last hour, skipping alert')
        return

    sent = send_new_races_alert(new_races)
    logger.info(
        'New races alert completed: new_races=%d, emails_sent=%d',
        count, sent,
    )


@shared_task(ignore_result=True)
def cleanup_expired_auth_task() -> None:
    """Destroy expired or used codes and abandoned sign-ups, as /privacy promises."""
    from django.db.models import Q
    from django.utils import timezone

    from accounts.models import EmailVerification, PendingSocialLogin
    from accounts.views import EMAIL_RESEND_WAIT, PENDING_SOCIAL_LOGIN_TTL

    now = timezone.now()
    codes, _ = EmailVerification.objects.filter(
        Q(is_used=True) | Q(expires_at__lt=now),
        created_at__lt=now - EMAIL_RESEND_WAIT,  # newer rows still hold the resend wait
    ).delete()
    pending, _ = PendingSocialLogin.objects.filter(
        created_at__lt=now - PENDING_SOCIAL_LOGIN_TTL,
    ).delete()
    logger.info('Auth cleanup completed: codes=%d, pending_logins=%d', codes, pending)


@shared_task(ignore_result=True)
def send_scheduled_notifications_task() -> None:
    from accounts.notification_dispatch import send_scheduled_notifications

    send_scheduled_notifications()


@shared_task(ignore_result=True)
def send_change_notifications_task() -> None:
    from accounts.notification_dispatch import send_change_notifications

    send_change_notifications()
