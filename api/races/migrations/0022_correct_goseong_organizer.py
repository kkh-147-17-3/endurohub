from datetime import date

from django.db import migrations
from django.utils import timezone


def correct_organizer(apps, schema_editor):
    # The organizer and sanctioning body occupy different rows in the official table.
    alias = schema_editor.connection.alias
    races = apps.get_model('races', 'Race').objects.using(alias)
    observations = apps.get_model('races', 'RaceObservation').objects.using(alias)
    url = 'https://triathlon.or.kr/events/tour/overview/?mode=overview&tourcd=2134'
    wrong = '대한철인3종협회 승인 WTC'
    correct = '대한철인3종협회'
    race = races.select_for_update().filter(
        slug='2027-고성-아이언맨-703-대회', title='2027 고성 아이언맨 70.3 대회',
        race_date=date(2027, 6, 11), official_url=url, organizer=wrong,
        verified_at__isnull=True, auto_update_enabled=True, schedule_under_review=False,
    ).exclude(status='cancelled').first()
    if not race or 'organizer' in (race.locked_fields or []):
        return
    fills = observations.filter(
        run__race_id=race.pk, run__scheduled_on=date(2026, 12, 24), run__completed=True,
        field='organizer', previous__isnull=True, value=wrong, change__isnull=True,
        verified_at__isnull=False,
    )
    if not fills.exists():
        return
    now = timezone.now()
    for obs in fills:
        run = obs.run
        run.issues = [*run.issues, {'message': '주최와 승인 기관을 분리해 정정', 'original': wrong,
                                   'evidence': obs.evidence}]
        run.save(using=alias, update_fields=['issues'])
        observations.filter(pk=obs.pk).update(value=correct, evidence='주최 ' + correct, verified_at=now)
    races.filter(pk=race.pk).update(organizer=correct, updated_at=now)


class Migration(migrations.Migration):
    dependencies = [('races', '0021_official_verification')]
    operations = [migrations.RunPython(correct_organizer, migrations.RunPython.noop)]
