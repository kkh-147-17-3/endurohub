from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('races', '0019_instagram_race_review')]
    operations = [
        migrations.AddField(
            model_name='race', name='official_evidence',
            field=models.JSONField(editable=False, null=True),
        ),
        migrations.AddField(
            model_name='race', name='course_audit_token',
            field=models.CharField(max_length=64, editable=False, null=True),
        ),
    ]
