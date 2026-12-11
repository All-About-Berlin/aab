from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0011_post_author_ip_reply_author_ip"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="post",
            options={"verbose_name_plural": "posts"},
        ),
        migrations.AlterModelOptions(
            name="reply",
            options={"ordering": ["creation_date"], "verbose_name_plural": "replies"},
        ),
    ]
