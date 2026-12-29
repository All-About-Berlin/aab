import json
import random
from datetime import timedelta
from pathlib import Path

from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from forum.models import Post, PostReaction, Reply, ReplyReaction, ReportedPost, ReportedReply


FIXTURE_PATH = Path(__file__).resolve().parent.parent.parent / "fixtures" / "test_data.json"


class Command(BaseCommand):
    help = "Deletes all posts, replies, and non-staff users, then loads forum test data from the committed fixture."

    def handle(self, *args, **options) -> None:
        confirm = input("This will delete all posts, all replies, and all users. Type 'yes' to continue: ")
        if confirm != "yes":
            self.stdout.write("Aborted.")
            return

        data = json.loads(FIXTURE_PATH.read_text())
        rng = random.Random(0)
        now = timezone.now()

        with transaction.atomic():
            Reply.objects.all().delete()
            Post.objects.all().delete()
            get_user_model().objects.all().delete()

            users = {}
            for index, user_spec in enumerate(data["users"]):
                username = user_spec["username"]
                email = f"{username}@example.com"
                country = user_spec.get("country", "DE")
                ip = f"203.0.113.{index + 1}"
                user = get_user_model()(
                    username=username,
                    email=email,
                    is_superuser=username == "superchief",
                    is_staff=username in {"aylin_t", "superchief"},
                    is_active=not user_spec.get("banned", False),
                    flair=user_spec.get("flair", ""),
                    flair_url=user_spec.get("flair_url", ""),
                    description=user_spec.get("description", ""),
                    signup_ip=ip,
                    signup_ip_location=country,
                    last_login_ip=ip,
                    last_login_ip_location=country,
                )
                user.set_password(username)
                user.save()
                EmailAddress.objects.create(
                    user=user,
                    email=email,
                    verified=True,
                    primary=True,
                )
                users[username] = user

            post_reports = []
            post_reactions = []
            reply_reports = []
            reply_reactions = []
            replies_by_id = {}

            post_specs = data["posts"]
            year_seconds = 365 * 24 * 60 * 60
            for post_index, post_spec in enumerate(post_specs):
                author = users[post_spec["author"]]
                base_offset = post_index * year_seconds // max(len(post_specs) - 1, 1)
                post_date = now - timedelta(seconds=base_offset + rng.randint(0, 12 * 3600))
                post_removal_date = post_date + timedelta(hours=1) if post_spec.get("removed") else None

                post = Post.objects.create(
                    author=author,
                    body=post_spec["body"],
                    title=post_spec["title"],
                    category=post_spec.get("category", ""),
                    removal_reason=post_spec.get("removal_reason", ""),
                    author_ip=author.signup_ip,
                    author_ip_location=author.signup_ip_location,
                )

                post_reports.extend(
                    ReportedPost(post=post, reported_by=users[reporter_username])
                    for reporter_username in post_spec.get("reports", [])
                )
                post_reactions.extend(
                    PostReaction(post=post, user=users[reacting_username], reaction=reaction)
                    for reaction, reacting_usernames in post_spec.get("reactions", {}).items()
                    for reacting_username in reacting_usernames
                )

                reply_specs = post_spec.get("replies", [])
                reply_offsets = sorted(rng.randint(60, 5 * 24 * 60 * 60) for _ in reply_specs)

                last_reply_date = post_date
                for reply_spec, offset in zip(reply_specs, reply_offsets):
                    reply_author = users[reply_spec["author"]]
                    reply_date = min(post_date + timedelta(seconds=offset), now)
                    reply_removal_date = reply_date + timedelta(hours=1) if reply_spec.get("removed") else None

                    reply = Reply.objects.create(
                        post=post,
                        author=reply_author,
                        body=reply_spec["body"],
                        removal_reason=reply_spec.get("removal_reason", ""),
                        parent_reply=replies_by_id[reply_spec["quotes"]] if reply_spec.get("quotes") else None,
                        author_ip=reply_author.signup_ip,
                        author_ip_location=reply_author.signup_ip_location,
                    )
                    Reply.objects.filter(pk=reply.pk).update(
                        creation_date=reply_date,
                        removal_date=reply_removal_date,
                    )
                    if reply_spec.get("id"):
                        replies_by_id[reply_spec["id"]] = reply

                    reply_reports.extend(
                        ReportedReply(reply=reply, reported_by=users[reporter_username])
                        for reporter_username in reply_spec.get("reports", [])
                    )
                    reply_reactions.extend(
                        ReplyReaction(reply=reply, user=users[reacting_username], reaction=reaction)
                        for reaction, reacting_usernames in reply_spec.get("reactions", {}).items()
                        for reacting_username in reacting_usernames
                    )
                    last_reply_date = max(last_reply_date, reply_date)

                post_locked_date = last_reply_date + timedelta(minutes=5) if post_spec.get("locked") else None
                Post.objects.filter(pk=post.pk).update(
                    creation_date=post_date,
                    removal_date=post_removal_date,
                    locked_date=post_locked_date,
                )

            ReportedPost.objects.bulk_create(post_reports)
            PostReaction.objects.bulk_create(post_reactions)
            ReportedReply.objects.bulk_create(reply_reports)
            ReplyReaction.objects.bulk_create(reply_reactions)

        self.stdout.write(self.style.SUCCESS(f"Loaded {len(data['posts'])} posts."))
