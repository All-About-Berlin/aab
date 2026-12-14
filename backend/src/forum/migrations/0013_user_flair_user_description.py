from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0012_alter_post_options_alter_reply_options"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="flair",
            field=models.CharField(blank=True, max_length=25),
        ),
        migrations.AddField(
            model_name="user",
            name="description",
            field=models.TextField(blank=True),
        ),
    ]
