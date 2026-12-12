from datetime import date

from django.db import migrations, models


def flag_conflicting_schedule(apps, schema_editor):
    # Only hold the observed, still-unverified record. The URL alone does
    # not establish which event, date or venue is correct.
    Race = apps.get_model('races', 'Race')
    Race.objects.using(schema_editor.connection.alias).filter(
        slug='제2회-한양도성길-트레일런',
        title='광주 무등산트레일',
        location='금정산성공원',
        race_date=date(2026, 12, 13),
        verified_at__isnull=True,
    ).exclude(status='cancelled').update(schedule_under_review=True)


class Migration(migrations.Migration):
    dependencies = [('races', '0015_merge_provenance')]

    operations = [
        migrations.AddField(
            model_name='race',
            name='schedule_under_review',
            field=models.BooleanField(
                '일정 확인 중', default=False, db_default=False,
                help_text='일정을 확인할 때까지 접수 중·마감 임박 목록에서 제외합니다. 검증 완료 시 해제됩니다.',
            ),
        ),
        # Reversing AddField removes the flag without changing any other data.
        migrations.RunPython(flag_conflicting_schedule, migrations.RunPython.noop),
    ]
