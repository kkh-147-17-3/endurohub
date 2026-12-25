from collections.abc import Collection
from typing import Any

from django.apps import AppConfig
from django.conf import settings
from django.db.models.signals import post_delete, post_save, pre_delete

from .listing_cache import listings_changed


def race_changed(using: str, update_fields: Collection[str] | None = None, **kwargs: Any) -> None:
    listings_changed(using, update_fields)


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
        post_save.connect(race_changed, sender='races.Race')
        post_delete.connect(race_changed, sender='races.Race')
