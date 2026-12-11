from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0009_alter_post_creation_date"),
    ]

    operations = [
        migrations.AddField(
            model_name="user",
            name="signup_ip",
            field=models.GenericIPAddressField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="user",
            name="last_login_ip",
            field=models.GenericIPAddressField(blank=True, null=True),
        ),
    ]
