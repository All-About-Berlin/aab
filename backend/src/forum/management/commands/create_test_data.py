import json
import random
from datetime import timedelta
from pathlib import Path

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from forum.models import Post, PostReaction, Reply, ReplyReaction, ReportedPost, ReportedReply


FIXTURE_PATH = Path(__file__).resolve().parent.parent.parent / "fixtures" / "test_data.json"


class Command(BaseCommand):
    help = "Deletes all posts, replies, and non-staff users, then loads forum test data from the committed fixture."

    def handle(self, *args, **options):
        confirm = input("This will delete all posts, all replies, and all non-staff users. Type 'yes' to continue: ")
        if confirm != "yes":
            self.stdout.write("Aborted.")
            return

        Reply.objects.all().delete()
        Post.objects.all().delete()
        get_user_model().objects.filter(is_staff=False).delete()

        data = json.loads(FIXTURE_PATH.read_text())
        rng = random.Random(0)
        now = timezone.now()

        users = {}
        ips_by_username = {u["username"]: f"203.0.113.{index + 1}" for index, u in enumerate(data["users"])}
        for u in data["users"]:
            user, _ = get_user_model().objects.get_or_create(
                username=u["username"],
                defaults={"email": u["email"]},
            )
            user.set_password(u["username"])
            user.is_superuser = u["username"] == "superchief"
            user.is_staff = u["username"] in {"aylin_t", "superchief"}
            user.is_active = not u.get("banned", False)
            user.flair = u.get("flair", "")
            user.flair_url = u.get("flair_url", "")
            user.description = u.get("description", "")
            user.signup_ip = ips_by_username[u["username"]]
            user.signup_ip_location = u["country"]
            user.last_login_ip = ips_by_username[u["username"]]
            user.last_login_ip_location = u["country"]
            user.save()
            EmailAddress.objects.update_or_create(
                user=user,
                email=u["email"],
                defaults={"verified": True, "primary": True},
            )
            users[u["username"]] = user

        countries_by_username = {u["username"]: u["country"] for u in data["users"]}
        created_posts = 0
        replies_by_id = {}
        for t in data["posts"]:
            post, created = Post.objects.get_or_create(
                title=t["title"],
                defaults={
                    "author": users[t["author"]],
                    "body": t["body"],
                    "category": t.get("category", ""),
                    "removal_reason": t.get("removal_reason", ""),
                    "author_ip": ips_by_username[t["author"]],
                    "author_ip_location": countries_by_username[t["author"]],
                },
            )
            if not created:
                continue

            post_date = now - timedelta(seconds=rng.randint(0, 365 * 24 * 60 * 60))
            post_removal_date = post_date + timedelta(hours=1) if t.get("removed") else None
            for reporter_username in t.get("reports", []):
                ReportedPost.objects.create(post=post, reported_by=users[reporter_username])
            for reaction, reacting_usernames in t.get("reactions", {}).items():
                for reacting_username in reacting_usernames:
                    PostReaction.objects.create(post=post, user=users[reacting_username], reaction=reaction)

            replies = []
            for r in t.get("replies", []):
                reply = Reply.objects.create(
                    post=post,
                    author=users[r["author"]],
                    body=r["body"],
                    removal_reason=r.get("removal_reason", ""),
                    parent_reply=replies_by_id[r["quotes"]] if r.get("quotes") else None,
                    author_ip=ips_by_username[r["author"]],
                    author_ip_location=countries_by_username[r["author"]],
                )
                if r.get("id"):
                    replies_by_id[r["id"]] = reply
                replies.append(reply)
            last_reply_date = post_date
            for reply, r in zip(replies, t.get("replies", [])):
                reply_date = min(post_date + timedelta(seconds=rng.randint(60, 5 * 24 * 60 * 60)), now)
                reply_removal_date = reply_date + timedelta(hours=1) if r.get("removed") else None
                Reply.objects.filter(pk=reply.pk).update(
                    creation_date=reply_date,
                    removal_date=reply_removal_date,
                )
                for reporter_username in r.get("reports", []):
                    ReportedReply.objects.create(reply=reply, reported_by=users[reporter_username])
                for reaction, reacting_usernames in r.get("reactions", {}).items():
                    for reacting_username in reacting_usernames:
                        ReplyReaction.objects.create(reply=reply, user=users[reacting_username], reaction=reaction)
                last_reply_date = max(last_reply_date, reply_date)

            post_locked_date = last_reply_date + timedelta(minutes=5) if t.get("locked") else None
            Post.objects.filter(pk=post.pk).update(
                creation_date=post_date,
                removal_date=post_removal_date,
                locked_date=post_locked_date,
            )
            created_posts += 1

        self.stdout.write(self.style.SUCCESS(f"Loaded {len(data['posts'])} posts ({created_posts} newly created)."))
