from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import pre_delete


def anonymize_member_reviews(instance: Any, using: str, **kwargs: Any) -> None:
    # Review.user becomes NULL on account deletion. Clear snapshots before
    # those rows would otherwise be rendered as pre-membership legacy reviews.
    from .models import Review
    Review.objects.using(using).filter(user_id=instance.pk).update(nickname=None, completion_time=None)


class RacesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'races'

    def ready(self) -> None:
        pre_delete.connect(anonymize_member_reviews, sender=settings.AUTH_USER_MODEL)
