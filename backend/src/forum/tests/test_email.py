import html
import re
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from forum.models import FollowedPost, ForumAdminSettings, Post, Reply
from forum.views import get_follow_unfollow_token


@patch("forms.utils.send_email")
class SendForumDigestCommandTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Post.objects.all().delete()  # Post created by one of the migrations
        cls.user_1 = get_user_model().objects.create_user(username="alice", email="alice@example.com")
        cls.user_2 = get_user_model().objects.create_user(username="bob", email="bob@example.com")

    def setUp(self):
        cache.clear()

    def test_reply_to_followed_topic_triggers_daily_email(self, send_email):
        post = Post.objects.create(author=self.user_1, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])

    def test_reply_to_own_post_does_not_trigger_email(self, send_email):
        post = Post.objects.create(author=self.user_1, title="Hi", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_1, post=post, body="my own reply")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_removed_posts_or_replies_do_not_trigger_email(self, send_email):
        followed = Post.objects.create(author=self.user_1, title="Hi", body="body")
        FollowedPost.objects.create(user=self.user_1, post=followed)
        Reply.objects.create(author=self.user_2, post=followed, body="reply", removal_date=timezone.now())

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_only_new_posts_skips_user(self, send_email):
        Post.objects.create(author=self.user_2, title="Unrelated", body="body")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_email_sent_if_notifications_disabled(self, send_email):
        self.user_1.email_notifications = False
        self.user_1.save()
        post = Post.objects.create(author=self.user_1, title="Hi", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_email_sent_to_banned_user(self, send_email):
        self.user_1.is_active = False
        self.user_1.save()
        post = Post.objects.create(author=self.user_1, title="Hi", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_user_without_notifications_gets_weekly_digest(self, send_email):
        self.user_1.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.user_1.save()
        Post.objects.create(author=self.user_2, title="Fresh thread", body="unrelated to alice")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        recipients, _, body = send_email.call_args.args
        self.assertEqual(recipients, ["alice@example.com"])
        self.assertIn("Fresh thread", body)

    def test_no_weekly_digest_if_no_new_posts_in_a_week(self, send_email):
        self.user_1.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.user_1.save()
        stale = Post.objects.create(author=self.user_2, title="Old thread", body="old")

        Post.objects.filter(pk=stale.pk).update(creation_date=timezone.now() - timedelta(days=10))

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_weekly_digest_if_already_sent_2_days_ago(self, send_email):
        self.user_1.last_email_digest_date = timezone.now() - timedelta(days=2)
        self.user_1.save()
        Post.objects.create(author=self.user_2, title="Fresh thread", body="unrelated to alice")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_body_contains_replies_and_posts_sections(self, send_email):
        self.user_1.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.user_1.save()
        followed = Post.objects.create(author=self.user_1, title="My thread", body="body")
        FollowedPost.objects.create(user=self.user_1, post=followed)
        Reply.objects.create(author=self.user_2, post=followed, body="a reply")
        Post.objects.create(author=self.user_2, title="Fresh thread", body="unrelated")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        subject, body = send_email.call_args.args[1], send_email.call_args.args[2]
        self.assertEqual(subject, "Recently on the All About Berlin forum: 1 reply, 2 posts")
        self.assertIn("<h2>Replies to posts you follow</h2>", body)
        self.assertIn("<h2>New posts</h2>", body)
        self.assertIn("My thread", body)
        self.assertIn("Fresh thread", body)

    def test_last_email_digest_date_is_updated(self, send_email):
        post = Post.objects.create(author=self.user_1, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply!")
        before = timezone.now()

        call_command("send_forum_email_digests")

        self.user_1.refresh_from_db()
        self.assertIsNotNone(self.user_1.last_email_digest_date)
        self.assertGreaterEqual(self.user_1.last_email_digest_date, before)

    def test_notifications_off_url_in_email_disables_notifications(self, send_email):
        post = Post.objects.create(author=self.user_1, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply!")

        call_command("send_forum_email_digests")

        body = send_email.call_args.args[2]
        match = re.search(r'href="([^"]+/forum/notifications/off[^"]+)"', body)
        self.assertIsNotNone(match)
        parsed = urlparse(html.unescape(match.group(1)))
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        response = self.client.post(parsed.path, params)

        self.assertEqual(response.status_code, 200)
        self.user_1.refresh_from_db()
        self.assertFalse(self.user_1.email_notifications)

    def test_disable_email_digests_skips_non_staff(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            ForumAdminSettings(disable_email_digests=True).save()
        post = Post.objects.create(author=self.user_1, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_disable_email_digests_still_sends_to_staff(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            ForumAdminSettings(disable_email_digests=True).save()
        self.user_1.is_staff = True
        self.user_1.save()
        post = Post.objects.create(author=self.user_1, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user_1, post=post)
        Reply.objects.create(author=self.user_2, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])


class UserTurnOffNotificationsViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="alice", email_notifications=True)
        cls.token = get_follow_unfollow_token(cls.user)
        cls.url = reverse("forum_turn_off_notifications")

    def test_get_renders_confirmation(self):
        response = self.client.get(self.url, {"user": "alice", "token": self.token})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "alice")

    def test_post_with_valid_token_disables_notifications(self):
        response = self.client.post(self.url, {"user": "alice", "token": self.token})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_notifications)

    def test_post_with_tampered_token_rejected(self):
        response = self.client.post(self.url, {"user": "alice", "token": "wrong"})
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_notifications)

    def test_gmail_one_click_post_disables_notifications(self):
        url = f"{self.url}?user=alice&token={self.token}"
        response = self.client.post(url, {"List-Unsubscribe": "One-Click"})
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertFalse(self.user.email_notifications)

    def test_gmail_one_click_post_with_tampered_token_rejected(self):
        url = f"{self.url}?user=alice&token=wrong"
        response = self.client.post(url, {"List-Unsubscribe": "One-Click"})
        self.assertEqual(response.status_code, 400)
        self.user.refresh_from_db()
        self.assertTrue(self.user.email_notifications)


class PostUnfollowViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="alice")
        cls.author = get_user_model().objects.create_user(username="bob")
        cls.post = Post.objects.create(author=cls.author, title="Hello", body="body")
        FollowedPost.objects.create(user=cls.user, post=cls.post)
        cls.token = get_follow_unfollow_token(cls.user, cls.post.pk)
        cls.url = reverse("forum_unfollow_post", args=[cls.post.pk])

    def test_post_with_valid_token_deletes_follow(self):
        response = self.client.post(self.url, {"user": "alice", "token": self.token})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(FollowedPost.objects.filter(user=self.user, post=self.post).exists())

    def test_post_with_tampered_token_rejected(self):
        response = self.client.post(self.url, {"user": "alice", "token": "wrong"})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(FollowedPost.objects.filter(user=self.user, post=self.post).exists())

    def test_all_scope_token_rejected_on_post_url(self):
        all_token = get_follow_unfollow_token(self.user)
        response = self.client.post(self.url, {"user": "alice", "token": all_token})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(FollowedPost.objects.filter(user=self.user, post=self.post).exists())

    def test_unfollow_url_in_email_deletes_follow(self):
        with patch("forms.utils.send_email") as send_email:
            Reply.objects.create(author=self.author, post=self.post, body="reply")
            call_command("send_forum_email_digests")

        body = send_email.call_args.args[2]
        match = re.search(r'href="([^"]+/forum/\d+/unfollow[^"]+)"', body)
        self.assertIsNotNone(match)
        parsed = urlparse(html.unescape(match.group(1)))
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        response = self.client.post(parsed.path, params)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(FollowedPost.objects.filter(user=self.user, post=self.post).exists())


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class NewPostAutoFollowTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="alice", password="pw")

    def test_creating_a_post_auto_follows_for_the_author(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post", "follow_post": "on"},
        )

        post = Post.objects.get(title="Hello there")
        self.assertTrue(FollowedPost.objects.filter(user=self.user, post=post).exists())

    def test_creating_a_post_without_follow_does_not_create_a_follow(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
        )

        post = Post.objects.get(title="Hello there")
        self.assertFalse(FollowedPost.objects.filter(user=self.user, post=post).exists())
