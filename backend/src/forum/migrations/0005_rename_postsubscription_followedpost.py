import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0004_alter_post_title"),
    ]

    operations = [
        migrations.RenameModel(old_name="PostSubscription", new_name="FollowedPost"),
        migrations.AlterField(
            model_name="followedpost",
            name="user",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.CASCADE,
                related_name="follows",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AlterField(
            model_name="followedpost",
            name="post",
            field=models.ForeignKey(
                db_index=True,
                on_delete=django.db.models.deletion.CASCADE,
                related_name="followed_posts",
                to="forum.post",
            ),
        ),
    ]
