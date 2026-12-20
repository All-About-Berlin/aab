from django.db import migrations


def forwards(apps, schema_editor):
    ForumAdminSettings = apps.get_model("forum", "ForumAdminSettings")
    settings, _ = ForumAdminSettings.objects.get_or_create(pk=1)
    settings.launch_mode = True
    settings.save()


def backwards(apps, schema_editor):
    ForumAdminSettings = apps.get_model("forum", "ForumAdminSettings")
    ForumAdminSettings.objects.filter(pk=1).update(launch_mode=False)


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0016_forumadminsettings_launch_mode_user_is_beta_tester"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
