"""Retire pending organizer proposals that changed only a generic fee label."""
from typing import Any

from django.core.management.base import BaseCommand, CommandParser
from django.db import transaction

from races.listing_cache import batch_listing_changes
from races.models import Race, RacePendingChange
from races.services.enrichment import alias_confirmation, retire_alias_review
from races.services.field_sources import remember


class Command(BaseCommand):
    help = '공식 참가비 검토안 중 단일 일반 요금의 표기만 바뀐 건을 점검합니다. 기본값은 미리보기입니다.'

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument('--id', type=int, action='append', help='대회 ID. 여러 번 지정할 수 있습니다.')
        parser.add_argument('--apply', action='store_true', help='적격 검토안만 이력으로 남기고 확인 종목을 복원합니다.')

    def handle(self, *args: Any, **options: Any) -> None:
        candidates = RacePendingChange.objects.filter(
            field_name='distances', status='pending', source='organizer',
        )
        if options['id']:
            candidates = candidates.filter(race_id__in=options['id'])
        ids = list(candidates.order_by('race_id').values_list('race_id', flat=True).distinct())
        matched = 0
        apply = options['apply']
        with batch_listing_changes():
            for pk in ids:
                with transaction.atomic():
                    races = Race.objects.filter(pk=pk)
                    race = (races.select_for_update() if apply else races).first()
                    if not race:
                        continue
                    reviews = race.pending_changes.filter(status='pending', field_name='distances')
                    active = list((reviews.select_for_update() if apply else reviews)[:2])
                    if len(active) != 1 or not (proof := alias_confirmation(race, active[0])):
                        continue
                    change = active[0]
                    if apply:
                        retire_alias_review(race, change, proof)
                        remember(race, ['distances'], 'official', proof['url'])
                    matched += 1
                    self.stdout.write(f'race={pk} review={change.pk}')
        self.stdout.write(f'{"applied" if apply else "dry-run"} eligible={matched} skipped={len(ids) - matched}')
