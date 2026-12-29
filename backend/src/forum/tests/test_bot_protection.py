import time
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from allauth.account.models import EmailAddress

from forum.forms import ResetPasswordKeyForm
from forum.models import Post, Reply, ReportedPost, ReportedReply


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class AuthorIpTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="alice", password="pw")

    def test_creating_a_post_saves_author_ip(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip, "1.2.3.4")

    def test_creating_a_reply_saves_author_ip(self):
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="Hello there", body="This is the body of the post")
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "This is a reply to the post"},
            HTTP_X_REAL_IP="5.6.7.8",
        )

        reply = Reply.objects.get(post=post, author=self.user)
        self.assertEqual(reply.author_ip, "5.6.7.8")


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class IpLocationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(username="alice", password="pw")

    def test_creating_a_post_saves_cloudflare_country_as_author_ip_location(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="DE",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip_location, "DE")

    def test_creating_a_post_with_invalid_cloudflare_country_leaves_author_ip_location_blank(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="XX",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip_location, "")

    def test_creating_a_post_without_cloudflare_country_leaves_author_ip_location_blank(self):
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip_location, "")

    def test_creating_a_reply_saves_cloudflare_country_as_author_ip_location(self):
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="Hello there", body="This is the body of the post")
        self.client.force_login(self.user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "This is a reply to the post"},
            HTTP_X_REAL_IP="5.6.7.8",
            HTTP_CF_IPCOUNTRY="GB",
        )

        reply = Reply.objects.get(post=post, author=self.user)
        self.assertEqual(reply.author_ip_location, "GB")

    def test_signup_saves_cloudflare_country_as_signup_ip_location(self):
        self.client.post(
            reverse("account_signup"),
            {
                "email": "newcomer@example.com",
                "username": "newcomer",
                "password1": "abc123",
                "password2": "abc123",
            },
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="TR",
        )

        user = get_user_model().objects.get(username="newcomer")
        self.assertEqual(user.signup_ip_location, "TR")

    def test_login_saves_cloudflare_country_as_last_login_ip_location(self):
        user = get_user_model().objects.create_user(
            username="loginuser", email="loginuser@example.com", password="abc123"
        )
        EmailAddress.objects.create(user=user, email="loginuser@example.com", verified=True, primary=True)

        self.client.post(
            reverse("account_login"),
            {"login": "loginuser", "password": "abc123"},
            HTTP_X_REAL_IP="2.3.4.5",
            HTTP_CF_IPCOUNTRY="IN",
        )

        user.refresh_from_db()
        self.assertEqual(user.last_login_ip_location, "IN")


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class SignupAndLoginIpTests(TestCase):
    def test_signup_saves_signup_ip(self):
        self.client.post(
            reverse("account_signup"),
            {
                "email": "alice@example.com",
                "username": "alice",
                "password1": "abc123",
                "password2": "abc123",
            },
            HTTP_X_REAL_IP="1.2.3.4",
        )

        user = get_user_model().objects.get(username="alice")
        self.assertEqual(user.signup_ip, "1.2.3.4")

    def test_each_login_updates_last_login_ip_without_changing_signup_ip(self):
        user = get_user_model().objects.create_user(username="alice", email="alice@example.com", password="abc123")
        user.signup_ip = "1.2.3.4"
        user.save(update_fields=["signup_ip"])
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)

        self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "abc123"},
            HTTP_X_REAL_IP="2.3.4.5",
        )
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "2.3.4.5")
        self.assertEqual(user.signup_ip, "1.2.3.4")

        self.client.post(reverse("account_logout"))
        self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "abc123"},
            HTTP_X_REAL_IP="9.9.9.9",
        )
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "9.9.9.9")
        self.assertEqual(user.signup_ip, "1.2.3.4")

    @override_settings(MINIMUM_FORM_SUBMISSION_TIME=timedelta(milliseconds=300))
    def test_fast_submissions_rejected(self):
        user = get_user_model().objects.create_user(username="alice", email="alice@example.com", password="abc123")
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)

        response = self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "abc123", "form_rendered_at": signing.dumps(time.time())},
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class BannedUserLoginTests(TestCase):
    def test_banned_user_login_shows_error_on_login_page(self):
        user = get_user_model().objects.create_user(username="alice", email="alice@example.com", password="abc123")
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)
        user.ban(remove_posts_and_comments=False)

        response = self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "abc123"},
            follow=True,
        )
        self.assertRedirects(response, reverse("account_login"))
        self.assertContains(response, "This account has been banned.")


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class SignupRateLimitTests(TestCase):
    test_users = [
        {"username": "alice", "email": "alice@example.com", "password": "abc123"},
        {"username": "bob", "email": "bob@example.com", "password": "abc123"},
        {"username": "charlie", "email": "charlie@example.com", "password": "abc123"},
        {"username": "dave", "email": "dave@example.com", "password": "abc123"},
        {"username": "eve", "email": "eve@example.com", "password": "abc123"},
        {"username": "frank", "email": "frank@example.com", "password": "abc123"},
    ]

    def submit_signup_form(self, user: dict, ip: str):
        return self.client.post(
            reverse("account_signup"),
            {
                "email": user["email"],
                "username": user["username"],
                "password1": user["password"],
                "password2": user["password"],
            },
            HTTP_X_REAL_IP=ip,
        )

    @override_settings(FORUM_SIGNUPS_PER_IP_PER_HOUR=1)
    def test_second_signup_from_same_ip_within_an_hour_is_blocked(self):
        get_user_model().objects.create_user(**self.test_users[0], signup_ip="1.2.3.4")

        response = self.submit_signup_form(self.test_users[1], "1.2.3.4")

        self.assertEqual(response.status_code, 429)
        self.assertContains(
            response,
            "Wait a bit. You are creating too many accounts.",
            status_code=429,
        )
        self.assertFalse(get_user_model().objects.filter(username=self.test_users[1]["username"]).exists())

    @override_settings(FORUM_SIGNUPS_PER_IP_PER_HOUR=1)
    def test_signup_from_ip_used_for_recent_login_is_blocked(self):
        user = get_user_model().objects.create_user(
            **self.test_users[0],
            signup_ip="9.9.9.9",
            date_joined=timezone.now() - timedelta(days=30),
        )
        user.last_login_ip = "1.2.3.4"
        user.last_login = timezone.now()
        user.save(update_fields=["last_login_ip", "last_login"])

        response = self.submit_signup_form(self.test_users[1], "1.2.3.4")

        self.assertEqual(response.status_code, 429)
        self.assertContains(
            response,
            "Wait a bit. You are creating too many accounts.",
            status_code=429,
        )
        self.assertFalse(get_user_model().objects.filter(username=self.test_users[1]["username"]).exists())

    def test_signup_from_different_ip_succeeds(self):
        get_user_model().objects.create_user(**self.test_users[0], signup_ip="1.2.3.4")

        self.submit_signup_form(self.test_users[1], "5.6.7.8")

        self.assertTrue(get_user_model().objects.filter(username=self.test_users[1]["username"]).exists())

    def test_signup_exceeding_daily_ip_limit_is_blocked(self):
        two_hours_ago = timezone.now() - timedelta(hours=2)
        for user in self.test_users[:5]:
            get_user_model().objects.create_user(
                **user,
                signup_ip="1.2.3.4",
                date_joined=two_hours_ago,
            )

        response = self.submit_signup_form(self.test_users[5], "1.2.3.4")

        self.assertEqual(response.status_code, 429)
        self.assertContains(
            response,
            "Wait a bit. You are creating too many accounts.",
            status_code=429,
        )
        self.assertFalse(get_user_model().objects.filter(username=self.test_users[5]["username"]).exists())

    @override_settings(FORUM_SIGNUPS_PER_IP_PER_HOUR=1)
    def test_banned_users_count_against_rate_limit(self):
        banned_user = get_user_model().objects.create_user(**self.test_users[0], signup_ip="1.2.3.4")
        banned_user.ban(remove_posts_and_comments=False)

        response = self.submit_signup_form(self.test_users[1], "1.2.3.4")

        self.assertEqual(response.status_code, 429)
        self.assertContains(
            response,
            "Wait a bit. You are creating too many accounts.",
            status_code=429,
        )
        self.assertFalse(get_user_model().objects.filter(username=self.test_users[1]["username"]).exists())

    def test_failed_signup_submissions_do_not_count_against_rate_limit(self):
        for _ in range(3):
            self.client.post(
                reverse("account_signup"),
                {
                    "email": self.test_users[0]["email"],
                    "username": self.test_users[0]["username"],
                    "password1": self.test_users[0]["password"],
                    "password2": "xyz987",
                },
                HTTP_X_REAL_IP="1.2.3.4",
            )

        self.assertFalse(get_user_model().objects.filter(username=self.test_users[0]["username"]).exists())

        self.submit_signup_form(self.test_users[0], "1.2.3.4")

        self.assertTrue(get_user_model().objects.filter(username=self.test_users[0]["username"]).exists())

    @override_settings(MINIMUM_FORM_SUBMISSION_TIME=timedelta(milliseconds=300))
    def test_fast_submissions_rejected(self):
        response = self.client.post(
            reverse("account_signup"),
            {
                "email": "alice@example.com",
                "username": "alice",
                "password1": "abc123",
                "password2": "abc123",
                "form_rendered_at": signing.dumps(time.time()),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(get_user_model().objects.filter(username="alice").exists())


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class DisposableEmailSignupTests(TestCase):
    def test_signup_with_disposable_email_fails(self):
        response = self.client.post(
            reverse("account_signup"),
            {
                "email": "test@mailinator.com",
                "username": "alice",
                "password1": "abc123",
                "password2": "abc123",
            },
        )
        self.assertContains(response, "Do not use a temporary or disposable email addresses.")
        self.assertFalse(get_user_model().objects.filter(username="alice").exists())

    def test_signup_with_real_email_succeeds(self):
        self.client.post(
            reverse("account_signup"),
            {
                "email": "alice@gmail.com",
                "username": "alice",
                "password1": "abc123",
                "password2": "abc123",
            },
        )
        self.assertTrue(get_user_model().objects.filter(username="alice").exists())


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=None)
class RateLimitTests(TestCase):
    def test_user_cannot_exceed_daily_post_limit(self):
        limit = settings.FORUM_POSTS_PER_USER_PER_DAY
        user = get_user_model().objects.create_user(
            username="alice",
            password="pw",
            date_joined=timezone.now() - timedelta(days=15),  # Prevents new user rate limit
        )
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(minutes=5))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertContains(response, f"You can post {limit} times per day.", status_code=429)
        self.assertEqual(Post.objects.filter(author=user).count(), limit)

    def test_user_daily_post_limit_resets_after_24_hours(self):
        limit = settings.FORUM_POSTS_PER_USER_PER_DAY
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=25))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(Post.objects.filter(author=user).count(), limit + 1)

    def test_new_user_cannot_exceed_hourly_post_limit(self):
        limit = settings.FORUM_POSTS_PER_NEW_USER_PER_HOUR
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(minutes=5))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertContains(response, "New users can post once per hour.", status_code=429)
        self.assertEqual(Post.objects.filter(author=user).count(), limit)

    def test_new_user_hourly_post_limit_resets_after_1_hour(self):
        limit = settings.FORUM_POSTS_PER_NEW_USER_PER_HOUR
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=2))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(Post.objects.filter(author=user).count(), limit + 1)

    def test_new_user_cannot_exceed_daily_post_limit(self):
        limit = settings.FORUM_POSTS_PER_NEW_USER_PER_DAY
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=2))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertContains(response, f"New users can post {limit} times a day.", status_code=429)
        self.assertEqual(Post.objects.filter(author=user).count(), limit)

    def test_new_user_daily_post_limit_resets_after_24_hours(self):
        limit = settings.FORUM_POSTS_PER_NEW_USER_PER_DAY
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=25))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(Post.objects.filter(author=user).count(), limit + 1)

    def test_user_cannot_exceed_daily_reply_limit(self):
        daily_limit = settings.FORUM_REPLIES_PER_USER_PER_DAY
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(
            username="alice",
            password="pw",
            date_joined=timezone.now() - timedelta(days=15),  # Prevents new user rate limit
        )
        for _ in range(daily_limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(minutes=5))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertContains(response, f"You can reply {daily_limit} times per day.", status_code=429)
        self.assertEqual(Reply.objects.filter(author=user).count(), daily_limit)

    def test_user_daily_reply_limit_resets_after_24_hours(self):
        daily_limit = settings.FORUM_REPLIES_PER_USER_PER_DAY
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(
            username="alice",
            password="pw",
            date_joined=timezone.now() - timedelta(days=15),  # Prevents new user rate limit
        )
        for _ in range(daily_limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=25))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertEqual(Reply.objects.filter(author=user).count(), daily_limit + 1)

    def test_new_user_cannot_exceed_hourly_reply_limit(self):
        hourly_limit = settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(hourly_limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(minutes=5))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertContains(response, f"New users can reply {hourly_limit} times per hour.", status_code=429)
        self.assertEqual(Reply.objects.filter(author=user).count(), hourly_limit)

    def test_new_user_hourly_reply_limit_resets_after_1_hour(self):
        hourly_limit = settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(hourly_limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=2))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertEqual(Reply.objects.filter(author=user).count(), hourly_limit + 1)

    def test_user_cannot_exceed_daily_post_limit_per_ip(self):
        daily_limit = settings.FORUM_POSTS_PER_IP_PER_DAY
        first_user = get_user_model().objects.create_user(
            username="alice",
            date_joined=timezone.now() - timedelta(days=15),
        )
        for _ in range(daily_limit):
            Post.objects.create(
                author=first_user, title="An earlier post", body="This is the body of the post", author_ip="1.2.3.4"
            )
        Post.objects.filter(author=first_user).update(creation_date=timezone.now() - timedelta(minutes=5))
        other_user = get_user_model().objects.create_user(
            username="bob",
            password="pw",
            date_joined=timezone.now() - timedelta(days=15),
        )
        self.client.force_login(other_user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
        )

        self.assertContains(
            response,
            "Wait before posting. There is too much activity from this IP address.",
            status_code=429,
        )
        self.assertFalse(Post.objects.filter(author=other_user).exists())

    def test_user_cannot_exceed_daily_reply_limit_per_ip(self):
        daily_limit = settings.FORUM_REPLIES_PER_IP_PER_DAY
        author = get_user_model().objects.create_user(username="carol")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        first_user = get_user_model().objects.create_user(
            username="alice",
            date_joined=timezone.now() - timedelta(days=15),
        )
        for _ in range(daily_limit):
            Reply.objects.create(author=first_user, post=post, body="An earlier reply", author_ip="1.2.3.4")
        Reply.objects.filter(author=first_user).update(creation_date=timezone.now() - timedelta(minutes=5))
        other_user = get_user_model().objects.create_user(
            username="bob",
            password="pw",
            date_joined=timezone.now() - timedelta(days=15),
        )
        self.client.force_login(other_user)

        response = self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from bob"},
            HTTP_X_REAL_IP="1.2.3.4",
        )

        self.assertContains(
            response,
            "Wait before replying. There is too much activity from this IP address.",
            status_code=429,
        )
        self.assertFalse(Reply.objects.filter(author=other_user).exists())

    def test_user_cannot_exceed_daily_report_limit(self):
        daily_limit = settings.FORUM_REPORTS_PER_USER_PER_DAY
        author = get_user_model().objects.create_user(username="bob")
        reporter = get_user_model().objects.create_user(username="alice", password="pw")
        for index in range(daily_limit // 2):
            reported_post = Post.objects.create(
                author=author, title=f"Earlier post {index}", body="This is the body of the post"
            )
            ReportedPost.objects.create(reported_by=reporter, post=reported_post)
        shared_post = Post.objects.create(author=author, title="A post", body="This is the body of the post")

        for index in range(daily_limit - daily_limit // 2):
            reported_reply = Reply.objects.create(author=author, post=shared_post, body=f"Earlier reply {index}")
            ReportedReply.objects.create(reported_by=reporter, reply=reported_reply)

        post_to_report = Post.objects.create(author=author, title="Target post", body="This is the body of the post")

        self.client.force_login(reporter)

        response = self.client.post(reverse("forum_report_post", args=[post_to_report.pk]), follow=True)

        self.assertContains(response, "You have reached the reporting limit for today.")
        self.assertFalse(ReportedPost.objects.filter(reported_by=reporter, post=post_to_report).exists())

    def test_daily_report_limit_resets_after_24_hours(self):
        daily_limit = settings.FORUM_REPORTS_PER_USER_PER_DAY
        author = get_user_model().objects.create_user(username="bob")
        reporter = get_user_model().objects.create_user(username="alice", password="pw")

        for index in range(daily_limit):
            reported = Post.objects.create(
                author=author, title=f"Earlier post {index}", body="This is the body of the post"
            )
            ReportedPost.objects.create(reported_by=reporter, post=reported)

        ReportedPost.objects.filter(reported_by=reporter).update(report_date=timezone.now() - timedelta(hours=25))

        post_to_report = Post.objects.create(author=author, title="Target post", body="This is the body of the post")
        self.client.force_login(reporter)

        self.client.post(reverse("forum_report_post", args=[post_to_report.pk]))

        self.assertTrue(ReportedPost.objects.filter(reported_by=reporter, post=post_to_report).exists())

    @override_settings(MINIMUM_FORM_SUBMISSION_TIME=timedelta(milliseconds=300))
    def test_fast_submissions_rejected(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_new_post"),
            {
                "title": "Hello there",
                "category": "other",
                "body": "This is the body of the post",
                "form_rendered_at": signing.dumps(time.time()),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Post.objects.filter(title="Hello there").exists())


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=timedelta(milliseconds=300))
class ResetPasswordSubmissionTimeTests(TestCase):
    def test_fast_submissions_rejected(self):
        user = get_user_model().objects.create_user(username="alice", email="alice@example.com", password="abc123")
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)

        response = self.client.post(
            reverse("account_reset_password"),
            {"email": "alice@example.com", "form_rendered_at": signing.dumps(time.time())},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "An error occured")


@override_settings(MINIMUM_FORM_SUBMISSION_TIME=timedelta(milliseconds=300))
class ResetPasswordKeySubmissionTimeTests(TestCase):
    def test_fast_submissions_rejected(self):
        user = get_user_model().objects.create_user(username="alice", password="old-password-123")

        form = ResetPasswordKeyForm(
            user=user,
            data={
                "password1": "new-password-456",
                "password2": "new-password-456",
                "form_rendered_at": signing.dumps(time.time()),
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("An error occured", form.errors["__all__"][0])
