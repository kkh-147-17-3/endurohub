from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('races', '0022_correct_goseong_organizer')]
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
