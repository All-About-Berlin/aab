from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0010_user_signup_ip_user_last_login_ip"),
    ]

    operations = [
        migrations.AddField(
            model_name="post",
            name="author_ip",
            field=models.GenericIPAddressField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="reply",
            name="author_ip",
            field=models.GenericIPAddressField(blank=True, null=True),
        ),
    ]
