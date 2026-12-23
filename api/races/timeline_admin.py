from typing import Any

from django.contrib import admin, messages
from django.core.exceptions import ValidationError
from django.db.models import QuerySet
from django.http import HttpRequest
from unfold.admin import ModelAdmin

from .models import RaceTimelineEvent as Event
from .services.timeline import LABELS, decide


@admin.register(Event)
class TimelineAdmin(ModelAdmin):
    list_display = ('race', 'event_label', 'previous', 'day', 'at', 'detail', 'state', 'checked_at')
    list_filter = ('state', 'kind')
    list_select_related = ('race',)
    search_fields = ('race__title', 'evidence', 'course')
    ordering = ('-checked_at',)
    actions = ('approve', 'reject')
    readonly_fields = ('race', 'event_label', 'previous', 'day', 'at', 'detail', 'source', 'evidence',
                       'state', 'checked_at', 'reviewed_at', 'reviewer')
    fields = readonly_fields

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        # No ModelForm saves. Only the audited actions can change state.
        return obj is None and bool(super().has_change_permission(request, obj))

    @admin.display(description='일정')
    def event_label(self, obj: Event) -> str:
        return ' '.join(filter(None, [obj.course, obj.phase, LABELS[obj.kind]]))

    @admin.display(description='기존 일정')
    def previous(self, obj: Event) -> str:
        return ' '.join(filter(None, [obj.baseline.get(k) for k in ('day', 'at', 'detail')])) or '—'

    def apply_selection(self, request: HttpRequest, queryset: QuerySet[Event], approve: bool) -> None:
        count = 0
        for pk in queryset.filter(state='pending').values_list('pk', flat=True):
            try:
                decide(pk, request.user.get_username(), approve)
                count += 1
            except (ValidationError, Event.DoesNotExist) as exc:
                self.message_user(request, f'#{pk} {exc}', messages.WARNING)
        self.message_user(request, f'일정 {count}건 처리 완료')

    @admin.action(permissions=['change'], description='선택한 대기 일정 승인 및 공개')
    def approve(self, request: HttpRequest, queryset: QuerySet[Event]) -> None:
        self.apply_selection(request, queryset, True)

    @admin.action(permissions=['change'], description='선택한 대기 일정 제외')
    def reject(self, request: HttpRequest, queryset: QuerySet[Event]) -> None:
        self.apply_selection(request, queryset, False)
