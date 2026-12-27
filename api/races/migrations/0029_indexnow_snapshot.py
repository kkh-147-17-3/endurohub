from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('races', '0028_race_period_race')]
    operations = [
        migrations.CreateModel(
            name='IndexNowSnapshot',
            fields=[
                ('host', models.CharField(max_length=255, primary_key=True, serialize=False)),
                ('fingerprints', models.JSONField(default=dict)),
            ],
        ),
    ]
