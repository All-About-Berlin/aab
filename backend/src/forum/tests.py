import html
import re
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from allauth.account.models import EmailAddress

from api.jinja2 import safe_markdown
from forum.management.commands.send_forum_email_digests import get_digest_email_subject
from forum.models import Post, Reply, FollowedPost
from forum.views import IndexView, get_follow_unfollow_token


@override_settings(ALLOWED_HOSTS=["allaboutberlin.com", "services.allaboutberlin.com"])
class SafeMarkdownTests(SimpleTestCase):
    def test_empty(self):
        self.assertEqual(safe_markdown("", frozenset()), "")

    def test_paragraph(self):
        self.assertEqual(
            safe_markdown("Paragraph one.\n\nParagraph two.", frozenset()),
            "<p>Paragraph one.</p>\n<p>Paragraph two.</p>",
        )

    def test_bold_italic_inline_code(self):
        self.assertEqual(
            safe_markdown("**bold**, *italic*, `code`", frozenset()),
            "<p><strong>bold</strong>, <em>italic</em>, <code>code</code></p>",
        )

    def test_unordered_list(self):
        self.assertEqual(
            safe_markdown("- one\n- two", frozenset()),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_ordered_list(self):
        self.assertEqual(
            safe_markdown("1. first\n2. second", frozenset()),
            "<ol>\n<li>first</li>\n<li>second</li>\n</ol>",
        )

    def test_blockquote(self):
        self.assertEqual(
            safe_markdown("> quoted line", frozenset()),
            "<blockquote>\n<p>quoted line</p>\n</blockquote>",
        )

    def test_fenced_code_block(self):
        self.assertEqual(
            safe_markdown("```\nline one\nline two\n```", frozenset()),
            "<pre><code>line one\nline two\n</code></pre>",
        )

    def test_image_stripped(self):
        self.assertEqual(
            safe_markdown("![caption](/images/foo.png)", frozenset()),
            "<p></p>",
        )

    def test_external_link_gets_rel(self):
        self.assertEqual(
            safe_markdown("[external](https://example.com/page)", frozenset()),
            '<p><a href="https://example.com/page" rel="nofollow ugc noopener">external</a></p>',
        )

    def test_relative_link_has_no_rel(self):
        self.assertEqual(
            safe_markdown("[guide](/guides/foo)", frozenset()),
            '<p><a href="/guides/foo">guide</a></p>',
        )

    def test_same_domain_link_has_no_rel(self):
        self.assertEqual(
            safe_markdown("[home](https://allaboutberlin.com/guides/foo)", frozenset()),
            '<p><a href="https://allaboutberlin.com/guides/foo">home</a></p>',
        )

    def test_services_subdomain_has_no_rel(self):
        self.assertEqual(
            safe_markdown("[services](https://services.allaboutberlin.com/x)", frozenset()),
            '<p><a href="https://services.allaboutberlin.com/x">services</a></p>',
        )

    def test_script_tag_stripped(self):
        self.assertEqual(
            safe_markdown("hello <script>alert(1)</script> world", frozenset()),
            "<p>hello  world</p>",
        )

    def test_event_handler_stripped(self):
        self.assertEqual(
            safe_markdown('<a href="https://example.com" onclick="steal()">x</a>', frozenset()),
            '<p><a href="https://example.com" rel="nofollow ugc noopener">x</a></p>',
        )

    def test_iframe_stripped(self):
        self.assertEqual(safe_markdown('<iframe src="https://evil.example.com"></iframe>', frozenset()), "")

    def test_javascript_href_stripped(self):
        self.assertEqual(
            safe_markdown("[click](javascript:alert(1))", frozenset()),
            "<p><a>click</a></p>",
        )


class MentionHighlightingTests(SimpleTestCase):
    def test_rendered_body(self):
        usernames = frozenset({"alice", "bob"})
        cases = [
            ("hi @alice", '<p>hi <a href="/forum/users/alice">@alice</a></p>'),
            ("hi @nobody", "<p>hi @nobody</p>"),
            ("hi @banned", "<p>hi @banned</p>"),
            (
                "hey @alice and @bob",
                '<p>hey <a href="/forum/users/alice">@alice</a> and <a href="/forum/users/bob">@bob</a></p>',
            ),
            ("![caption @alice](/img.png)", "<p></p>"),
            ("`@alice`", "<p><code>@alice</code></p>"),
            ("```\n@alice\n```", "<pre><code>@alice\n</code></pre>"),
            ("contact me at bob@example.com", "<p>contact me at bob@example.com</p>"),
            ("**@alice**", '<p><strong><a href="/forum/users/alice">@alice</a></strong></p>'),
            ("*@alice*", '<p><em><a href="/forum/users/alice">@alice</a></em></p>'),
            ("_@alice_", '<p><em><a href="/forum/users/alice">@alice</a></em></p>'),
            ("***@alice***", '<p><strong><em><a href="/forum/users/alice">@alice</a></em></strong></p>'),
            ("[@alice](/foo)", '<p><a href="/foo">@alice</a></p>'),
            ("[test](/foo/@alice)", '<p><a href="/foo/@alice">test</a></p>'),
            ("[hi @alice](/foo)", '<p><a href="/foo">hi @alice</a></p>'),
            ("look at /users/@alice here", '<p>look at /users/<a href="/forum/users/alice">@alice</a> here</p>'),
        ]
        for body, expected in cases:
            with self.subTest(body=body):
                self.assertEqual(safe_markdown(body, usernames), expected)


class UserMentionsTests(SimpleTestCase):
    def test_post_user_mentions(self):
        cases = [
            ("@alice hello", {"alice"}),
            ("hey @alice and @bob", {"alice", "bob"}),
            ("@alice and @alice again", {"alice"}),
            ("@Alice and @alice", {"Alice", "alice"}),
            ("@alice.b and @bob-c and @dev_1", {"alice.b", "bob-c", "dev_1"}),
            ("hi (@alice)", {"alice"}),
            ("line one\n@alice", {"alice"}),
            ("email bob@gmail.com for help", set()),
            ("see https://user@host/path", set()),
            ("@ab is too short", set()),
            ("@abcdefghijklmnopqrstuvwxyz is too long", set()),
            ("hi @abc", {"abc"}),
            ("hi @abcdefghijklmnopqrst done", {"abcdefghijklmnopqrst"}),
        ]
        for body, expected in cases:
            with self.subTest(body=body):
                self.assertEqual(Post(body=body).user_mentions, expected)

    def test_reply_user_mentions(self):
        self.assertEqual(Reply(body="thanks @alice").user_mentions, {"alice"})


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-cache-tests"}}
)
class ForumCacheTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="alice")
        self.post = Post.objects.create(author=self.user, title="Original title", body="Original body")
        self.url = reverse("forum_post", args=[self.post.pk])

    def test_anonymous_response_is_cached(self):
        first = self.client.get(self.url)
        self.assertEqual(first["X-Cache"], "MISS")
        self.assertContains(first, "Original body")

        Post.objects.filter(pk=self.post.pk).update(body="Silent edit")

        second = self.client.get(self.url)
        self.assertEqual(second["X-Cache"], "HIT")
        self.assertContains(second, "Original body")
        self.assertNotContains(second, "Silent edit")

    def test_authenticated_response_is_not_cached(self):
        self.client.get(self.url)
        Post.objects.filter(pk=self.post.pk).update(body="Silent edit")

        self.client.force_login(self.user)
        response = self.client.get(self.url)
        self.assertFalse(response.has_header("X-Cache"))
        self.assertContains(response, "Silent edit")

    def test_reply_invalidates_cache(self):
        primed = self.client.get(self.url)
        self.assertEqual(primed["X-Cache"], "MISS")
        self.assertNotContains(primed, "First reply")

        Reply.objects.create(author=self.user, post=self.post, body="First reply")

        response = self.client.get(self.url)
        self.assertEqual(response["X-Cache"], "MISS")
        self.assertContains(response, "First reply")

    def test_post_edit_invalidates_cache(self):
        primed = self.client.get(self.url)
        self.assertEqual(primed["X-Cache"], "MISS")
        self.assertContains(primed, "Original title")

        self.post.title = "Edited title"
        self.post.save()

        response = self.client.get(self.url)
        self.assertEqual(response["X-Cache"], "MISS")
        self.assertContains(response, "Edited title")
        self.assertNotContains(response, "Original title")


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-links-tests"}},
    RESULTS_PER_PAGE=2,
)
@patch.object(IndexView, "paginate_by", 2)
class ForumPaginationMetadataTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user(username="alice")

    def test_forum_index_prev_next_head_links(self):
        for i in range(5):
            Post.objects.create(author=self.user, title=f"Post {i}", body="body")
        response = self.client.get(reverse("forum_index_page", args=[2]))
        self.assertContains(response, '<link rel="prev" href="https://localhost/forum">')
        self.assertContains(response, '<link rel="next" href="https://localhost/forum/page-3">')

    def test_forum_index_prev_link_preserves_query_string(self):
        for i in range(3):
            Post.objects.create(author=self.user, title=f"Post {i}", body="body", category="work")
        response = self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")
        self.assertContains(response, '<link rel="prev" href="https://localhost/forum?category=work">')

    def test_forum_post_prev_next_head_links(self):
        post = Post.objects.create(author=self.user, title="Post", body="body")
        for i in range(3):
            Reply.objects.create(author=self.user, post=post, body=f"reply {i}")
        response = self.client.get(reverse("forum_post_page", args=[post.pk, 2]))
        self.assertContains(response, f'<link rel="prev" href="https://localhost/forum/{post.pk}">')


class DigestEmailSubjectTests(SimpleTestCase):
    def test_all_three_counts_plural(self):
        self.assertEqual(
            get_digest_email_subject(2, 3, 4),
            "Recently on the All About Berlin forum: 2 mentions, 3 replies, 4 posts",
        )

    def test_singular(self):
        self.assertEqual(
            get_digest_email_subject(1, 1, 1),
            "Recently on the All About Berlin forum: 1 mention, 1 reply, 1 post",
        )

    def test_zero_counts_are_omitted(self):
        self.assertEqual(
            get_digest_email_subject(0, 2, 0),
            "Recently on the All About Berlin forum: 2 replies",
        )

    def test_only_posts(self):
        self.assertEqual(
            get_digest_email_subject(0, 0, 5),
            "Recently on the All About Berlin forum: 5 posts",
        )


@patch("forms.utils.send_email")
class SendForumDigestCommandTests(TestCase):
    def setUp(self):
        self.alice = get_user_model().objects.create_user(username="alice", email="alice@example.com")
        self.bob = get_user_model().objects.create_user(username="bob", email="bob@example.com")

    def test_reply_to_followed_topic_triggers_daily_email(self, send_email):
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])

    def test_mention_triggers_daily_email(self, send_email):
        Post.objects.create(author=self.bob, title="Hey", body="hey @alice")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])

    def test_mention_of_own_username_does_not_trigger_email(self, send_email):
        Post.objects.create(author=self.alice, title="Hey", body="hey @alice")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_reply_to_own_post_does_not_trigger_email(self, send_email):
        post = Post.objects.create(author=self.alice, title="Hi", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.alice, post=post, body="my own reply")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_removed_posts_or_replies_do_not_trigger_email(self, send_email):
        followed = Post.objects.create(author=self.alice, title="Hi", body="body")
        FollowedPost.objects.create(user=self.alice, post=followed)
        Reply.objects.create(author=self.bob, post=followed, body="reply", removal_date=timezone.now())
        Post.objects.create(author=self.bob, title="Mention", body="hey @alice", removal_date=timezone.now())

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_only_new_posts_skips_user(self, send_email):
        Post.objects.create(author=self.bob, title="Unrelated", body="no mentions")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_email_sent_if_notifications_disabled(self, send_email):
        self.alice.email_notifications = False
        self.alice.save()
        post = Post.objects.create(author=self.alice, title="Hi", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_email_sent_to_banned_user(self, send_email):
        self.alice.is_active = False
        self.alice.save()
        Post.objects.create(author=self.bob, title="Hey", body="hey @alice")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_user_without_notifications_gets_weekly_digest(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.alice.save()
        Post.objects.create(author=self.bob, title="Fresh thread", body="unrelated to alice")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        recipients, _, body = send_email.call_args.args
        self.assertEqual(recipients, ["alice@example.com"])
        self.assertIn("Fresh thread", body)

    def test_no_weekly_digest_if_no_new_posts_in_a_week(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.alice.save()
        stale = Post.objects.create(author=self.bob, title="Old thread", body="old")

        Post.objects.filter(pk=stale.pk).update(creation_date=timezone.now() - timedelta(days=10))

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_no_weekly_digest_if_already_sent_2_days_ago(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=2)
        self.alice.save()
        Post.objects.create(author=self.bob, title="Fresh thread", body="unrelated to alice")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_only_include_mentions_since_last_digest(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=3)
        self.alice.save()
        mention = Post.objects.create(author=self.bob, title="Older mention", body="hey @alice")
        Post.objects.filter(pk=mention.pk).update(creation_date=timezone.now() - timedelta(days=5))

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_body_contains_all_three_sections(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.alice.save()
        followed = Post.objects.create(author=self.alice, title="My thread", body="body")
        FollowedPost.objects.create(user=self.alice, post=followed)
        Reply.objects.create(author=self.bob, post=followed, body="a reply")
        Post.objects.create(author=self.bob, title="You there?", body="hey @alice")
        Post.objects.create(author=self.bob, title="Fresh thread", body="unrelated")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        subject, body = send_email.call_args.args[1], send_email.call_args.args[2]
        self.assertEqual(subject, "Recently on the All About Berlin forum: 1 mention, 1 reply, 3 posts")
        self.assertIn("<h2>Mentions</h2>", body)
        self.assertIn("<h2>Replies to posts you follow</h2>", body)
        self.assertIn("<h2>New posts</h2>", body)
        self.assertIn("You there?", body)
        self.assertIn("My thread", body)
        self.assertIn("Fresh thread", body)

    def test_last_email_digest_date_is_updated(self, send_email):
        Post.objects.create(author=self.bob, title="Hey", body="hey @alice")
        before = timezone.now()

        call_command("send_forum_email_digests")

        self.alice.refresh_from_db()
        self.assertIsNotNone(self.alice.last_email_digest_date)
        self.assertGreaterEqual(self.alice.last_email_digest_date, before)

    def test_notifications_off_url_in_email_disables_notifications(self, send_email):
        Post.objects.create(author=self.bob, title="Hey", body="hey @alice")

        call_command("send_forum_email_digests")

        body = send_email.call_args.args[2]
        match = re.search(r'href="([^"]+/forum/notifications/off[^"]+)"', body)
        self.assertIsNotNone(match)
        parsed = urlparse(html.unescape(match.group(1)))
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        response = self.client.post(parsed.path, params)

        self.assertEqual(response.status_code, 200)
        self.alice.refresh_from_db()
        self.assertFalse(self.alice.email_notifications)


class TurnOffNotificationsViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alice", email_notifications=True)
        self.token = get_follow_unfollow_token(self.user)
        self.url = reverse("forum_turn_off_notifications")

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


class UnfollowPostViewTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alice")
        self.author = get_user_model().objects.create_user(username="bob")
        self.post = Post.objects.create(author=self.author, title="Hello", body="body")
        FollowedPost.objects.create(user=self.user, post=self.post)
        self.token = get_follow_unfollow_token(self.user, self.post.pk)
        self.url = reverse("forum_unfollow_post", args=[self.post.pk])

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


class NewPostAutoFollowTests(TestCase):
    def test_creating_a_post_auto_follows_for_the_author(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post", "follow_post": "on"},
        )

        post = Post.objects.get(title="Hello there")
        self.assertTrue(FollowedPost.objects.filter(user=user, post=post).exists())

    def test_creating_a_post_without_follow_does_not_create_a_follow(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
        )

        post = Post.objects.get(title="Hello there")
        self.assertFalse(FollowedPost.objects.filter(user=user, post=post).exists())


class AuthorIpTests(TestCase):
    def test_creating_a_post_saves_author_ip(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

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
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "This is a reply to the post"},
            HTTP_X_REAL_IP="5.6.7.8",
        )

        reply = Reply.objects.get(post=post, author=user)
        self.assertEqual(reply.author_ip, "5.6.7.8")


class SignupAndLoginIpTests(TestCase):
    def test_signup_saves_signup_ip(self):
        self.client.post(
            reverse("account_signup"),
            {
                "email": "alice@example.com",
                "username": "alice",
                "password1": "correct-horse-battery-staple",
                "password2": "correct-horse-battery-staple",
            },
            HTTP_X_REAL_IP="1.2.3.4",
        )

        user = get_user_model().objects.get(username="alice")
        self.assertEqual(user.signup_ip, "1.2.3.4")

    def test_each_login_updates_last_login_ip_without_changing_signup_ip(self):
        user = get_user_model().objects.create_user(
            username="alice", email="alice@example.com", password="correct-horse-battery-staple"
        )
        user.signup_ip = "1.2.3.4"
        user.save(update_fields=["signup_ip"])
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)

        self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "correct-horse-battery-staple"},
            HTTP_X_REAL_IP="2.3.4.5",
        )
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "2.3.4.5")
        self.assertEqual(user.signup_ip, "1.2.3.4")

        self.client.post(reverse("account_logout"))
        self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "correct-horse-battery-staple"},
            HTTP_X_REAL_IP="9.9.9.9",
        )
        user.refresh_from_db()
        self.assertEqual(user.last_login_ip, "9.9.9.9")
        self.assertEqual(user.signup_ip, "1.2.3.4")


class DisposableEmailSignupTests(TestCase):
    def test_signup_with_disposable_email_fails(self):
        response = self.client.post(
            reverse("account_signup"),
            {
                "email": "test@mailinator.com",
                "username": "alice",
                "password1": "correct-horse-battery-staple",
                "password2": "correct-horse-battery-staple",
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
                "password1": "correct-horse-battery-staple",
                "password2": "correct-horse-battery-staple",
            },
        )
        self.assertTrue(get_user_model().objects.filter(username="alice").exists())


class RateLimitTests(TestCase):
    def test_user_cannot_exceed_daily_post_limit(self):
        limit = settings.FORUM_POSTS_PER_USER_PER_DAY
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertContains(response, f"You can post {limit} times per day.")
        self.assertEqual(Post.objects.filter(author=user).count(), limit)

    def test_daily_post_limit_resets_after_24_hours(self):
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

        self.assertContains(response, "New users can post once per hour.")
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

        self.assertContains(response, f"New users can post {limit} times a day.")
        self.assertEqual(Post.objects.filter(author=user).count(), limit)

    def test_new_user_daily_post_limit_resets_after_24_hours(self):
        limit = settings.FORUM_POSTS_PER_NEW_USER_PER_DAY
        user = get_user_model().objects.create_user(username="alice", password="pw")
        user.date_joined = timezone.now() - timedelta(hours=25)
        user.save(update_fields=["date_joined"])
        for _ in range(limit):
            Post.objects.create(author=user, title="An earlier post", body="This is the body of the post")
        Post.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=25))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "One more post", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(Post.objects.filter(author=user).count(), limit + 1)

    def test_new_user_cannot_exceed_hourly_reply_limit(self):
        limit = settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(minutes=5))
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertContains(response, f"New users can reply {limit} times per hour.")
        self.assertEqual(Reply.objects.filter(author=user).count(), limit)

    def test_new_user_hourly_reply_limit_resets_after_1_hour(self):
        limit = settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR
        author = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="A post", body="This is the body of the post")
        user = get_user_model().objects.create_user(username="alice", password="pw")
        for _ in range(limit):
            Reply.objects.create(author=user, post=post, body="An earlier reply")
        Reply.objects.filter(author=user).update(creation_date=timezone.now() - timedelta(hours=2))
        self.client.force_login(user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "One more reply from alice"},
        )

        self.assertEqual(Reply.objects.filter(author=user).count(), limit + 1)
