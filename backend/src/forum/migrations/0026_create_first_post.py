import secrets

from django.contrib.auth.hashers import make_password
from django.db import migrations


POST_TITLE = "Forum feedback"
GITHUB_URL = "https://github.com/All-About-Berlin/aab"
POST_BODY = (
    "Hi all,\n\n"
    "This forum software is custom-made for All About Berlin. "
    "You are its first users, so it's still a little rough around the edges.\n\n"
    "Use this thread to share feedback and bug reports about the forum itself.\n\n"
    f"The forum is open source, so you can [contribute directly]({GITHUB_URL})."
)


def forwards(apps, schema_editor):
    User = apps.get_model("forum", "User")
    EmailAddress = apps.get_model("account", "EmailAddress")
    Post = apps.get_model("forum", "Post")

    user, _ = User.objects.get_or_create(
        username="nick",
        defaults={
            "email": "contact@nicolasbouliane.com",
            "is_staff": True,
            "is_superuser": True,
            "is_active": True,
            "password": make_password(secrets.token_urlsafe(64)),
        },
    )
    EmailAddress.objects.update_or_create(
        user=user,
        email="contact@nicolasbouliane.com",
        defaults={"verified": True, "primary": True},
    )
    Post.objects.create(author=user, title=POST_TITLE, body=POST_BODY)


def backwards(apps, schema_editor):
    User = apps.get_model("forum", "User")
    Post = apps.get_model("forum", "Post")
    Post.objects.filter(title=POST_TITLE, author__username="nick").delete()
    User.objects.filter(username="nick").delete()


class Migration(migrations.Migration):
    dependencies = [
        ("forum", "0025_post_author_ip_location_reply_author_ip_location_and_more"),
        ("account", "0009_emailaddress_unique_primary_email"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
