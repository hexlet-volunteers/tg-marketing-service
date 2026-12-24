import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("parser", "0012_competitorset_competitorentry"),
    ]

    operations = [
        migrations.AddField(
            model_name="competitorset",
            name="source_channel",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="source_competitor_sets",
                to="parser.telegramchannel",
                verbose_name="Канал автора",
            ),
        ),
        migrations.AddConstraint(
            model_name="competitorset",
            constraint=models.UniqueConstraint(
                fields=("owner", "source_channel"),
                name="unique_owner_source_competitor_set",
            ),
        ),
    ]
