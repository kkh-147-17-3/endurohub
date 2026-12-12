from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("races", "0016_race_schedule_under_review"),
    ]

    operations = [
        migrations.AlterField(
            model_name="raceparticipation",
            name="status",
            field=models.CharField(
                choices=[
                    ("archived", "관심 해제"),
                    ("maybe", "관심"),
                    ("confirmed_going", "참가 예정"),
                ],
                default="maybe",
                max_length=20,
            ),
        ),
    ]
