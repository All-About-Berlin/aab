from django.db import migrations, models


RENAMES = {
    "deleted_by_moderator": "removed_by_moderator",
    "deleted_by_user": "removed_by_user",
}


def forwards(apps, schema_editor):
    for model_name in ("Post", "Reply"):
        model = apps.get_model("forum", model_name)
        for old_value, new_value in RENAMES.items():
            model.objects.filter(removal_reason=old_value).update(removal_reason=new_value)


def backwards(apps, schema_editor):
    for model_name in ("Post", "Reply"):
        model = apps.get_model("forum", model_name)
        for old_value, new_value in RENAMES.items():
            model.objects.filter(removal_reason=new_value).update(removal_reason=old_value)


CHOICES = [
    ("user_banned", "User banned"),
    ("removed_by_moderator", "Removed by moderator"),
    ("removed_by_user", "Removed by user"),
    ("other", "Other"),
]


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0013_user_flair_user_description"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
        migrations.AlterField(
            model_name="post",
            name="removal_reason",
            field=models.CharField(blank=True, choices=CHOICES, max_length=32),
        ),
        migrations.AlterField(
            model_name="reply",
            name="removal_reason",
            field=models.CharField(blank=True, choices=CHOICES, max_length=32),
        ),
    ]
