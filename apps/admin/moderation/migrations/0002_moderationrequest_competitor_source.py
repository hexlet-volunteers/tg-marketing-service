import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("moderation", "0001_initial"),
        ("parser", "0013_competitorset_source_channel"),
    ]

    operations = [
        migrations.AddField(
            model_name="moderationrequest",
            name="competitor_source",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="competitor_requests",
                to="parser.telegramchannel",
                verbose_name="Канал автора для добавления конкурента",
            ),
        ),
    ]
