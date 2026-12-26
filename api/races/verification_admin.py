from typing import Any

from django.contrib import admin
from django.http import HttpRequest
from django.urls import reverse
from django.utils.html import format_html
from unfold.admin import ModelAdmin

from .models import RaceObservation, RacePendingChange, RaceVerification


class ReadOnlyAdmin(ModelAdmin):
    def has_add_permission(self, request: HttpRequest) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Any = None) -> bool:
        return False


@admin.register(RaceVerification)
class VerificationAdmin(ReadOnlyAdmin):
    list_display = ('race', 'checked_at', 'completed', 'pages', 'issues', 'results')
    list_select_related = ('race',)
    list_filter = ('completed', 'checked_at')
    search_fields = ('race__title', 'issues')
    ordering = ('-checked_at',)

    @admin.display(description='검증 결과')
    def results(self, obj: RaceVerification) -> str:
        return format_html('<a href="{}?run__id__exact={}">항목 보기</a>',
                           reverse('admin:races_raceobservation_changelist'), obj.pk)


@admin.register(RaceObservation)
class ObservationAdmin(ReadOnlyAdmin):
    list_display = ('race_title', 'label', 'previous', 'value', 'verified_at', 'decision')
    list_select_related = ('run__race', 'change')
    list_filter = ('field', 'change__status', 'verified_at')
    search_fields = ('run__race__title', 'evidence')
    ordering = ('-run__checked_at',)

    @admin.display(description='대회명')
    def race_title(self, obj: RaceObservation) -> str:
        return obj.run.race.title

    @admin.display(description='항목')
    def label(self, obj: RaceObservation) -> str:
        return RacePendingChange.FIELD_LABELS.get(obj.field, obj.field)

    @admin.display(description='변경 검토')
    def decision(self, obj: RaceObservation) -> str:
        if obj.change:
            url = reverse('admin:races_racependingchange_change', args=[obj.change.pk])
            return format_html('<a href="{}">{}</a>', url, obj.change.status_display)
        return '일치' if obj.previous == obj.value else '자동 보완'
