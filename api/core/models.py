from django.contrib.auth import get_user_model
from django.db import models


class AnalyticsEvent(models.Model):
    event_type = models.CharField(max_length=50, db_index=True)
    properties = models.JSONField(default=dict, blank=True)
    ip_hash = models.CharField(max_length=64, blank=True, default='')
    user = models.ForeignKey(
        get_user_model(),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
    )
    item_id = models.CharField(max_length=64, blank=True, default='')
    item_type = models.CharField(max_length=30, blank=True, default='')
    session_id = models.CharField(max_length=64, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'analytics_events'
        indexes = [
            models.Index(fields=['event_type', 'created_at'], name='analytics_e_event_t_idx'),
            models.Index(fields=['created_at'], name='analytics_e_created_idx'),
            models.Index(fields=['user', 'event_type'], name='analytics_e_user_id_a1b2c3_idx'),
            models.Index(fields=['item_type', 'item_id'], name='analytics_e_item_ty_d4e5f6_idx'),
            models.Index(fields=['session_id'], name='analytics_e_session_g7h8i9_idx'),
        ]

    def __str__(self) -> str:
        label = self.event_type
        if self.item_type and self.item_id:
            label += f' {self.item_type}:{self.item_id}'
        return f'{label} @ {self.created_at:%Y-%m-%d %H:%M}'
