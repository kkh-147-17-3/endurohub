from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('races', '0027_race_edition_alert')]

    operations = [
        migrations.AddField(
            model_name='race', name='period_race',
            field=models.JSONField(blank=True, editable=False, null=True),
        ),
    ]
