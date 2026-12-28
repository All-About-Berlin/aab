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
from forum.models import (
    FollowedPost,
    ForumAdminSettings,
    Post,
    PostReaction,
    RemovalReason,
    Reply,
    ReplyReaction,
    ReportedPost,
    ReportedReply,
)
from forum.views import IndexView, get_follow_unfollow_token


@override_settings(
    ALLOWED_HOSTS=["allaboutberlin.com", "services.allaboutberlin.com"],
    BASE_URL="https://allaboutberlin.com",
)
class SafeMarkdownTests(SimpleTestCase):
    def test_empty(self):
        self.assertEqual(safe_markdown(""), "")

    def test_paragraph(self):
        self.assertEqual(
            safe_markdown("Paragraph one.\n\nParagraph two."),
            "<p>Paragraph one.</p>\n<p>Paragraph two.</p>",
        )

    def test_bold_italic_inline_code(self):
        self.assertEqual(
            safe_markdown("**bold**, *italic*, `code`"),
            "<p><strong>bold</strong>, <em>italic</em>, <code>code</code></p>",
        )

    def test_unordered_list(self):
        self.assertEqual(
            safe_markdown("- one\n- two"),
            "<ul>\n<li>one</li>\n<li>two</li>\n</ul>",
        )

    def test_ordered_list(self):
        self.assertEqual(
            safe_markdown("1. first\n2. second"),
            "<ol>\n<li>first</li>\n<li>second</li>\n</ol>",
        )

    def test_blockquote(self):
        self.assertEqual(
            safe_markdown("> quoted line"),
            "<blockquote>\n<p>quoted line</p>\n</blockquote>",
        )

    def test_fenced_code_block(self):
        self.assertEqual(
            safe_markdown("```\nline one\nline two\n```"),
            "<pre><code>line one\nline two\n</code></pre>",
        )

    def test_image_stripped(self):
        self.assertEqual(
            safe_markdown("![caption](/images/foo.png)"),
            "<p></p>",
        )

    def test_external_link_gets_rel(self):
        self.assertEqual(
            safe_markdown("[external](https://example.com/page)"),
            '<p><a href="https://example.com/page" rel="nofollow ugc noopener">external</a></p>',
        )

    def test_path_becomes_absolute_url(self):
        self.assertEqual(
            safe_markdown("[guide](/guides/foo)"),
            '<p><a href="https://allaboutberlin.com/guides/foo">guide</a></p>',
        )

    def test_same_domain_link_has_no_rel(self):
        self.assertEqual(
            safe_markdown("[home](https://allaboutberlin.com/guides/foo)"),
            '<p><a href="https://allaboutberlin.com/guides/foo">home</a></p>',
        )

    def test_services_subdomain_has_no_rel(self):
        self.assertEqual(
            safe_markdown("[services](https://services.allaboutberlin.com/x)"),
            '<p><a href="https://services.allaboutberlin.com/x">services</a></p>',
        )

    def test_script_tag_stripped(self):
        self.assertEqual(
            safe_markdown("hello <script>alert(1)</script> world"),
            "<p>hello  world</p>",
        )

    def test_event_handler_stripped(self):
        self.assertEqual(
            safe_markdown('<a href="https://example.com" onclick="steal()">x</a>'),
            '<p><a href="https://example.com">x</a></p>',
        )

    def test_iframe_stripped(self):
        self.assertEqual(safe_markdown('<iframe src="https://evil.example.com"></iframe>'), "")

    def test_javascript_href_stripped(self):
        self.assertEqual(
            safe_markdown("[click](javascript:alert(1))"),
            "<p><a>click</a></p>",
        )


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-cache-tests"}},
    RESULTS_PER_PAGE=2,
)
@patch.object(IndexView, "paginate_by", 2)
class ForumCacheTests(TestCase):
    def setUp(self):
        ForumAdminSettings.objects.filter(pk=1).update(launch_mode=False)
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

    def test_filter_and_page_cache_separately(self):
        for i in range(3):
            Post.objects.create(author=self.user, title=f"Work post {i}", body="work body text", category="work")
        Post.objects.create(author=self.user, title="Housing post", body="housing body text", category="housing")

        self.assertEqual(self.client.get(reverse("forum_index") + "?category=work")["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index") + "?category=housing")["X-Cache"], "MISS")

        self.assertEqual(self.client.get(reverse("forum_index") + "?category=work")["X-Cache"], "HIT")
        self.assertEqual(self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")["X-Cache"], "HIT")
        self.assertEqual(self.client.get(reverse("forum_index") + "?category=housing")["X-Cache"], "HIT")

    def test_unknown_querystring_params_ignored(self):
        self.assertEqual(self.client.get(reverse("forum_index"))["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index") + "?utm_source=newsletter&ref=foo")["X-Cache"], "HIT")

    def test_querystring_param_order_ignored(self):
        Post.objects.create(author=self.user, title="Work post one", body="work body text", category="work")

        self.assertEqual(self.client.get(reverse("forum_index") + "?category=work&utm=x")["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index") + "?utm=x&category=work")["X-Cache"], "HIT")

    def test_post_edit_invalidates_filter_and_pagination_caches(self):
        work_posts = [
            Post.objects.create(author=self.user, title=f"Work post {i}", body="work body text", category="work")
            for i in range(3)
        ]
        self.client.get(reverse("forum_index") + "?category=work")
        self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")

        work_posts[0].title = "Edited work post"
        work_posts[0].save()

        self.assertEqual(self.client.get(reverse("forum_index") + "?category=work")["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")["X-Cache"], "MISS")

    def test_reply_invalidates_filter_and_pagination_caches(self):
        work_posts = [
            Post.objects.create(author=self.user, title=f"Work post {i}", body="work body text", category="work")
            for i in range(3)
        ]
        self.client.get(reverse("forum_index") + "?category=work")
        self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")

        Reply.objects.create(author=self.user, post=work_posts[0], body="A new reply text")

        self.assertEqual(self.client.get(reverse("forum_index") + "?category=work")["X-Cache"], "MISS")
        self.assertEqual(self.client.get(reverse("forum_index_page", args=[2]) + "?category=work")["X-Cache"], "MISS")

    def test_ban_with_mass_removal_invalidates_caches(self):
        banned_user = get_user_model().objects.create_user(username="spammer")
        banned_post = Post.objects.create(author=banned_user, title="Spam title line", body="A spam post body text")

        index_primed = self.client.get(reverse("forum_index"))
        self.assertEqual(index_primed["X-Cache"], "MISS")
        self.assertContains(index_primed, "Spam title line")

        banned_post_url = reverse("forum_post", args=[banned_post.pk])
        self.assertEqual(self.client.get(banned_post_url)["X-Cache"], "MISS")

        banned_user.ban(remove_posts_and_comments=True)

        index_after = self.client.get(reverse("forum_index"))
        self.assertEqual(index_after["X-Cache"], "MISS")
        self.assertNotContains(index_after, "Spam title line")

        self.assertEqual(self.client.get(banned_post_url).status_code, 410)

    def test_ban_invalidates_cache_of_posts_with_banned_users_replies(self):
        banned_user = get_user_model().objects.create_user(username="spammer")
        Reply.objects.create(author=banned_user, post=self.post, body="A spam reply body text")

        primed = self.client.get(self.url)
        self.assertEqual(primed["X-Cache"], "MISS")
        self.assertContains(primed, "A spam reply body text")

        banned_user.ban(remove_posts_and_comments=True)

        after = self.client.get(self.url)
        self.assertEqual(after["X-Cache"], "MISS")
        self.assertNotContains(after, "A spam reply body text")

    def test_rss_response_is_cached(self):
        rss_url = reverse("forum_feed")
        first = self.client.get(rss_url)
        self.assertEqual(first["X-Cache"], "MISS")
        self.assertContains(first, "Original title")

        Post.objects.filter(pk=self.post.pk).update(body="Silent RSS edit")

        second = self.client.get(rss_url)
        self.assertEqual(second["X-Cache"], "HIT")
        self.assertNotContains(second, "Silent RSS edit")

    def test_rss_authenticated_response_is_not_cached(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("forum_feed"))
        self.assertFalse(response.has_header("X-Cache"))

    def test_reply_invalidates_rss_cache(self):
        rss_url = reverse("forum_feed")
        primed = self.client.get(rss_url)
        self.assertEqual(primed["X-Cache"], "MISS")
        self.assertNotContains(primed, "A fresh reply body")

        Reply.objects.create(author=self.user, post=self.post, body="A fresh reply body")

        response = self.client.get(rss_url)
        self.assertEqual(response["X-Cache"], "MISS")


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-links-tests"}},
    RESULTS_PER_PAGE=2,
)
@patch.object(IndexView, "paginate_by", 2)
class ForumPaginationMetadataTests(TestCase):
    def setUp(self):
        ForumAdminSettings.objects.filter(pk=1).update(launch_mode=False)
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
    def test_both_counts_plural(self):
        self.assertEqual(
            get_digest_email_subject(3, 4),
            "Recently on the All About Berlin forum: 3 replies, 4 posts",
        )

    def test_singular(self):
        self.assertEqual(
            get_digest_email_subject(1, 1),
            "Recently on the All About Berlin forum: 1 reply, 1 post",
        )

    def test_zero_counts_are_omitted(self):
        self.assertEqual(
            get_digest_email_subject(2, 0),
            "Recently on the All About Berlin forum: 2 replies",
        )

    def test_only_posts(self):
        self.assertEqual(
            get_digest_email_subject(0, 5),
            "Recently on the All About Berlin forum: 5 posts",
        )


@patch("forms.utils.send_email")
class SendForumDigestCommandTests(TestCase):
    def setUp(self):
        cache.clear()
        self.alice = get_user_model().objects.create_user(username="alice", email="alice@example.com")
        self.bob = get_user_model().objects.create_user(username="bob", email="bob@example.com")

    def test_reply_to_followed_topic_triggers_daily_email(self, send_email):
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])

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

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_only_new_posts_skips_user(self, send_email):
        Post.objects.create(author=self.bob, title="Unrelated", body="body")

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
        post = Post.objects.create(author=self.alice, title="Hi", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply")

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

    def test_body_contains_replies_and_posts_sections(self, send_email):
        self.alice.last_email_digest_date = timezone.now() - timedelta(days=8)
        self.alice.save()
        followed = Post.objects.create(author=self.alice, title="My thread", body="body")
        FollowedPost.objects.create(user=self.alice, post=followed)
        Reply.objects.create(author=self.bob, post=followed, body="a reply")
        Post.objects.create(author=self.bob, title="Fresh thread", body="unrelated")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        subject, body = send_email.call_args.args[1], send_email.call_args.args[2]
        self.assertEqual(subject, "Recently on the All About Berlin forum: 1 reply, 2 posts")
        self.assertIn("<h2>Replies to posts you follow</h2>", body)
        self.assertIn("<h2>New posts</h2>", body)
        self.assertIn("My thread", body)
        self.assertIn("Fresh thread", body)

    def test_last_email_digest_date_is_updated(self, send_email):
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")
        before = timezone.now()

        call_command("send_forum_email_digests")

        self.alice.refresh_from_db()
        self.assertIsNotNone(self.alice.last_email_digest_date)
        self.assertGreaterEqual(self.alice.last_email_digest_date, before)

    def test_notifications_off_url_in_email_disables_notifications(self, send_email):
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")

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

    def test_disable_email_digests_skips_non_staff(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            ForumAdminSettings(disable_email_digests=True).save()
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_not_called()

    def test_disable_email_digests_still_sends_to_staff(self, send_email):
        with self.captureOnCommitCallbacks(execute=True):
            ForumAdminSettings(disable_email_digests=True).save()
        self.alice.is_staff = True
        self.alice.save()
        post = Post.objects.create(author=self.alice, title="Hello", body="body")
        FollowedPost.objects.create(user=self.alice, post=post)
        Reply.objects.create(author=self.bob, post=post, body="reply!")

        call_command("send_forum_email_digests")

        send_email.assert_called_once()
        self.assertEqual(send_email.call_args.args[0], ["alice@example.com"])


class UserTurnOffNotificationsViewTests(TestCase):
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


class IpLocationTests(TestCase):
    def test_creating_a_post_saves_cloudflare_country_as_author_ip_location(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="DE",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip_location, "DE")

    def test_creating_a_post_with_invalid_cloudflare_country_leaves_author_ip_location_blank(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "Hello there", "category": "other", "body": "This is the body of the post"},
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="XX",
        )

        post = Post.objects.get(title="Hello there")
        self.assertEqual(post.author_ip_location, "")

    def test_creating_a_post_without_cloudflare_country_leaves_author_ip_location_blank(self):
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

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
        user = get_user_model().objects.create_user(username="alice", password="pw")
        self.client.force_login(user)

        self.client.post(
            reverse("forum_post", args=[post.pk]),
            {"body": "This is a reply to the post"},
            HTTP_X_REAL_IP="5.6.7.8",
            HTTP_CF_IPCOUNTRY="GB",
        )

        reply = Reply.objects.get(post=post, author=user)
        self.assertEqual(reply.author_ip_location, "GB")

    def test_signup_saves_cloudflare_country_as_signup_ip_location(self):
        self.client.post(
            reverse("account_signup"),
            {
                "email": "alice@example.com",
                "username": "alice",
                "password1": "abc123",
                "password2": "abc123",
            },
            HTTP_X_REAL_IP="1.2.3.4",
            HTTP_CF_IPCOUNTRY="TR",
        )

        user = get_user_model().objects.get(username="alice")
        self.assertEqual(user.signup_ip_location, "TR")

    def test_login_saves_cloudflare_country_as_last_login_ip_location(self):
        user = get_user_model().objects.create_user(username="alice", email="alice@example.com", password="abc123")
        EmailAddress.objects.create(user=user, email="alice@example.com", verified=True, primary=True)

        self.client.post(
            reverse("account_login"),
            {"login": "alice", "password": "abc123"},
            HTTP_X_REAL_IP="2.3.4.5",
            HTTP_CF_IPCOUNTRY="IN",
        )

        user.refresh_from_db()
        self.assertEqual(user.last_login_ip_location, "IN")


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

        self.assertContains(response, f"You can post {limit} times per day.")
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

        self.assertContains(response, f"You can reply {daily_limit} times per day.")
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

        self.assertContains(response, f"New users can reply {hourly_limit} times per hour.")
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


class SelfReportTests(TestCase):
    def test_reporting_own_post_returns_400(self):
        user = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=user, title="My own post", body="This is the body of the post")
        self.client.force_login(user)

        response = self.client.post(reverse("forum_report_post", args=[post.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReportedPost.objects.filter(reported_by=user, post=post).exists())

    def test_reporting_own_reply_returns_400(self):
        user = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=user, title="My own post", body="This is the body of the post")
        reply = Reply.objects.create(author=user, post=post, body="My own reply body")
        self.client.force_login(user)

        response = self.client.post(reverse("forum_report_reply", args=[reply.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReportedReply.objects.filter(reported_by=user, reply=reply).exists())

    def test_can_be_reported_by_returns_false_for_own_content(self):
        user = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=user, title="My own post", body="This is the body of the post")
        reply = Reply.objects.create(author=user, post=post, body="My own reply body")

        self.assertFalse(post.can_be_reported_by(user))
        self.assertFalse(reply.can_be_reported_by(user))

    def test_can_be_reported_by_returns_true_for_someone_elses_content(self):
        author = get_user_model().objects.create_user(username="alice")
        other = get_user_model().objects.create_user(username="bob")
        post = Post.objects.create(author=author, title="Alice's post", body="This is the body of the post")
        reply = Reply.objects.create(author=author, post=post, body="Alice's reply body")

        self.assertTrue(post.can_be_reported_by(other))
        self.assertTrue(reply.can_be_reported_by(other))


class BanPermissionTests(TestCase):
    def setUp(self):
        self.regular = get_user_model().objects.create_user(username="regular")
        self.moderator = get_user_model().objects.create_user(username="moderator", is_staff=True)
        self.other_moderator = get_user_model().objects.create_user(username="other_mod", is_staff=True)
        self.admin = get_user_model().objects.create_user(username="admin", is_staff=True, is_superuser=True)

    def test_moderator_cannot_ban_other_moderator(self):
        self.assertFalse(self.other_moderator.can_be_banned_by(self.moderator))

        self.client.force_login(self.moderator)
        response = self.client.post(reverse("forum_ban_user", args=[self.other_moderator.username]))

        self.assertEqual(response.status_code, 400)
        self.other_moderator.refresh_from_db()
        self.assertTrue(self.other_moderator.is_active)

    def test_moderator_cannot_ban_self(self):
        self.assertFalse(self.moderator.can_be_banned_by(self.moderator))

        self.client.force_login(self.moderator)
        response = self.client.post(reverse("forum_ban_user", args=[self.moderator.username]))

        self.assertEqual(response.status_code, 400)
        self.moderator.refresh_from_db()
        self.assertTrue(self.moderator.is_active)

    def test_moderator_cannot_ban_admin(self):
        self.assertFalse(self.admin.can_be_banned_by(self.moderator))

        self.client.force_login(self.moderator)
        response = self.client.post(reverse("forum_ban_user", args=[self.admin.username]))

        self.assertEqual(response.status_code, 400)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)

    def test_moderator_can_ban_regular_user(self):
        self.assertTrue(self.regular.can_be_banned_by(self.moderator))

        self.client.force_login(self.moderator)
        response = self.client.post(reverse("forum_ban_user", args=[self.regular.username]))

        self.assertEqual(response.status_code, 302)
        self.regular.refresh_from_db()
        self.assertFalse(self.regular.is_active)

    def test_admin_can_ban_moderator(self):
        self.assertTrue(self.moderator.can_be_banned_by(self.admin))

        self.client.force_login(self.admin)
        response = self.client.post(reverse("forum_ban_user", args=[self.moderator.username]))

        self.assertEqual(response.status_code, 302)
        self.moderator.refresh_from_db()
        self.assertFalse(self.moderator.is_active)

    def test_regular_user_cannot_ban(self):
        target = get_user_model().objects.create_user(username="target")
        self.assertFalse(target.can_be_banned_by(self.regular))

        self.client.force_login(self.regular)
        response = self.client.post(reverse("forum_ban_user", args=[target.username]))

        self.assertEqual(response.status_code, 403)
        target.refresh_from_db()
        self.assertTrue(target.is_active)

    def test_anonymous_user_cannot_ban(self):
        target = get_user_model().objects.create_user(username="target")

        response = self.client.post(reverse("forum_ban_user", args=[target.username]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response["Location"])
        target.refresh_from_db()
        self.assertTrue(target.is_active)


class PromoteDemoteTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create_user(username="admin", is_staff=True, is_superuser=True)
        self.moderator = get_user_model().objects.create_user(username="moderator", is_staff=True)
        self.regular = get_user_model().objects.create_user(username="regular")

    def test_promote_outcomes(self):
        cases = [
            # name, actor, target_kwargs, expected_status, expected_is_staff_after
            ("admin promotes regular user", self.admin, {"username": "r1"}, 302, True),
            ("admin cannot promote moderator", self.admin, {"username": "r2", "is_staff": True}, 400, True),
            ("admin cannot promote banned user", self.admin, {"username": "r3", "is_active": False}, 400, False),
            ("moderator cannot promote regular user", self.moderator, {"username": "r4"}, 403, False),
            ("regular user cannot promote regular user", self.regular, {"username": "r5"}, 403, False),
        ]
        for name, actor, target_kwargs, expected_status, expected_is_staff in cases:
            with self.subTest(name):
                target = get_user_model().objects.create_user(**target_kwargs)
                self.client.force_login(actor)

                response = self.client.post(reverse("forum_promote_user", args=[target.username]))

                self.assertEqual(response.status_code, expected_status)
                target.refresh_from_db()
                self.assertEqual(target.is_staff, expected_is_staff)
                self.client.logout()

    def test_demote_outcomes(self):
        cases = [
            # name, actor, target_kwargs, expected_status, expected_is_staff_after
            ("admin demotes moderator", self.admin, {"username": "t1", "is_staff": True}, 302, False),
            (
                "admin cannot demote admin",
                self.admin,
                {"username": "t2", "is_staff": True, "is_superuser": True},
                400,
                True,
            ),
            ("admin cannot demote regular user", self.admin, {"username": "t3"}, 400, False),
            ("moderator cannot demote moderator", self.moderator, {"username": "t4", "is_staff": True}, 403, True),
            ("regular user cannot demote moderator", self.regular, {"username": "t5", "is_staff": True}, 403, True),
        ]
        for name, actor, target_kwargs, expected_status, expected_is_staff in cases:
            with self.subTest(name):
                target = get_user_model().objects.create_user(**target_kwargs)
                self.client.force_login(actor)

                response = self.client.post(reverse("forum_demote_user", args=[target.username]))

                self.assertEqual(response.status_code, expected_status)
                target.refresh_from_db()
                self.assertEqual(target.is_staff, expected_is_staff)
                self.client.logout()

    def test_anonymous_user_cannot_promote(self):
        response = self.client.post(reverse("forum_promote_user", args=[self.regular.username]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response["Location"])
        self.regular.refresh_from_db()
        self.assertFalse(self.regular.is_staff)

    def test_anonymous_user_cannot_demote(self):
        response = self.client.post(reverse("forum_demote_user", args=[self.moderator.username]))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("account_login"), response["Location"])
        self.moderator.refresh_from_db()
        self.assertTrue(self.moderator.is_staff)

    def test_promote_missing_user_returns_404(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("forum_promote_user", args=["does_not_exist"]))

        self.assertEqual(response.status_code, 404)

    def test_demote_missing_user_returns_404(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("forum_demote_user", args=["does_not_exist"]))

        self.assertEqual(response.status_code, 404)


class UnbanTests(TestCase):
    def test_unban_does_not_restore_posts_removed_for_other_reasons(self):
        user = get_user_model().objects.create_user(username="alice")
        mod_removal_date = timezone.now()
        kept_post = Post.objects.create(author=user, title="Live post", body="This is the body of the post")
        mod_removed_post = Post.objects.create(
            author=user, title="Mod removed post", body="This is the body of the post"
        )
        mod_removed_post.removal_date = mod_removal_date
        mod_removed_post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        mod_removed_post.save()
        mod_removed_reply = Reply.objects.create(author=user, post=kept_post, body="Mod removed reply")
        mod_removed_reply.removal_date = mod_removal_date
        mod_removed_reply.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        mod_removed_reply.save()

        user.ban(remove_posts_and_comments=True)
        user.unban()

        kept_post.refresh_from_db()
        mod_removed_post.refresh_from_db()
        mod_removed_reply.refresh_from_db()
        self.assertFalse(kept_post.is_removed)
        self.assertTrue(mod_removed_post.is_removed)
        self.assertEqual(mod_removed_post.removal_reason, RemovalReason.REMOVED_BY_MODERATOR)
        self.assertEqual(mod_removed_post.removal_date, mod_removal_date)
        self.assertTrue(mod_removed_reply.is_removed)
        self.assertEqual(mod_removed_reply.removal_reason, RemovalReason.REMOVED_BY_MODERATOR)
        self.assertEqual(mod_removed_reply.removal_date, mod_removal_date)

    def test_unban_does_not_restore_replies_removed_for_other_reasons(self):
        user = get_user_model().objects.create_user(username="alice")
        mod_removal_date = timezone.now()
        post = Post.objects.create(author=user, title="Post", body="This is the body of the post")
        kept_reply = Reply.objects.create(author=user, post=post, body="Live reply")
        mod_removed_reply = Reply.objects.create(author=user, post=post, body="Mod removed reply")
        mod_removed_reply.removal_date = mod_removal_date
        mod_removed_reply.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        mod_removed_reply.save()

        user.ban(remove_posts_and_comments=True)
        user.unban()

        kept_reply.refresh_from_db()
        mod_removed_reply.refresh_from_db()
        self.assertFalse(kept_reply.is_removed)
        self.assertTrue(mod_removed_reply.is_removed)
        self.assertEqual(mod_removed_reply.removal_reason, RemovalReason.REMOVED_BY_MODERATOR)
        self.assertEqual(mod_removed_reply.removal_date, mod_removal_date)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-delete-restore"}}
)
class RemoveRestorePostTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = get_user_model().objects.create_user(username="alice")
        self.staff_user = get_user_model().objects.create_user(username="mod", password="pw", is_staff=True)
        self.regular_user = get_user_model().objects.create_user(username="bob", password="pw")
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")

    def test_staff_can_remove_post(self):
        self.client.force_login(self.staff_user)

        response = self.client.post(reverse("forum_remove_post", args=[self.post.pk]))

        self.assertRedirects(response, reverse("forum_post", args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertIsNotNone(self.post.removal_date)
        self.assertEqual(self.post.removal_reason, "removed_by_moderator")

    def test_non_staff_cannot_remove_post(self):
        self.client.force_login(self.regular_user)

        response = self.client.post(reverse("forum_remove_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 403)
        self.post.refresh_from_db()
        self.assertFalse(self.post.is_removed)

    def test_staff_can_restore_post(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()
        self.client.force_login(self.staff_user)

        response = self.client.post(reverse("forum_restore_post", args=[self.post.pk]))

        self.assertRedirects(response, reverse("forum_post", args=[self.post.pk]))
        self.post.refresh_from_db()
        self.assertIsNone(self.post.removal_date)
        self.assertEqual(self.post.removal_reason, "")

    def test_removed_post_returns_410_for_anonymous_users(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()

        response = self.client.get(reverse("forum_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 410)

    def test_removed_post_visible_to_staff(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()
        self.client.force_login(self.staff_user)

        response = self.client.get(reverse("forum_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "This post was removed by a moderator.")

    def test_removing_a_post_invalidates_cached_page(self):
        primed = self.client.get(reverse("forum_post", args=[self.post.pk]))
        self.assertEqual(primed.status_code, 200)
        self.assertEqual(primed["X-Cache"], "MISS")
        self.assertNotContains(primed, "This post was removed by a moderator.")
        cached = self.client.get(reverse("forum_post", args=[self.post.pk]))
        self.assertEqual(cached["X-Cache"], "HIT")

        self.client.force_login(self.staff_user)
        self.client.post(reverse("forum_remove_post", args=[self.post.pk]))

        staff_view = self.client.get(reverse("forum_post", args=[self.post.pk]))
        self.assertEqual(staff_view.status_code, 200)
        self.assertContains(staff_view, "This post was removed by a moderator.")

        self.client.logout()
        anonymous_view = self.client.get(reverse("forum_post", args=[self.post.pk]))
        self.assertEqual(anonymous_view.status_code, 410)


class ReplyOnRemovedOrLockedPostTests(TestCase):
    def setUp(self):
        self.author = get_user_model().objects.create_user(username="alice")
        self.user = get_user_model().objects.create_user(username="bob", password="pw")
        self.staff_user = get_user_model().objects.create_user(username="mod", password="pw", is_staff=True)
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")

    def test_reply_to_removed_post_is_rejected(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "A reply to a removed post"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(post=self.post).exists())

    def test_reply_to_locked_post_is_rejected(self):
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "A reply to a locked post"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(post=self.post).exists())

    def test_reply_form_hidden_on_locked_post(self):
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.user)

        response = self.client.get(reverse("forum_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Reply to this post")
        self.assertContains(response, "This post is locked.")

    def test_reply_form_hidden_on_removed_post_for_staff(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()
        self.client.force_login(self.staff_user)

        response = self.client.get(reverse("forum_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Reply to this post")
        self.assertContains(response, "This post was removed by a moderator.")


class ReplyParentReplyTests(TestCase):
    def setUp(self):
        cache.clear()
        self.author = get_user_model().objects.create_user(username="alice", password="pw")
        self.other_author = get_user_model().objects.create_user(username="bob", password="pw")
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")

    def test_posting_reply_stores_parent_reply(self):
        parent = Reply.objects.create(author=self.author, post=self.post, body="Parent reply body")
        self.client.force_login(self.other_author)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "A child reply body", "parent_reply": parent.pk},
        )

        self.assertEqual(response.status_code, 302)
        child = Reply.objects.get(author=self.other_author, post=self.post)
        self.assertEqual(child.parent_reply_id, parent.pk)

    def test_posting_reply_with_parent_from_another_post_is_allowed(self):
        other_post = Post.objects.create(
            author=self.author, title="Another post title", body="This is the body of another post"
        )
        other_parent = Reply.objects.create(author=self.author, post=other_post, body="Parent reply body")
        self.client.force_login(self.other_author)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "A cross-post child reply", "parent_reply": other_parent.pk},
        )

        self.assertEqual(response.status_code, 302)
        child = Reply.objects.get(author=self.other_author, post=self.post)
        self.assertEqual(child.parent_reply_id, other_parent.pk)
        self.assertNotEqual(child.post_id, other_parent.post_id)

    def test_parent_reply_cannot_be_in_locked_post(self):
        parent = Reply.objects.create(author=self.author, post=self.post, body="Parent reply body")
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.other_author)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "A reply with a parent", "parent_reply": parent.pk},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(author=self.other_author).exists())

    @override_settings(RESULTS_PER_PAGE=2)
    def test_parent_reply_permalink_on_different_page(self):
        first_page_parent = Reply.objects.create(author=self.author, post=self.post, body="Parent reply body")
        for index in range(4):
            Reply.objects.create(
                author=self.other_author,
                post=self.post,
                body=f"Filler reply body number {index}",
            )
        last_page_child = Reply.objects.create(
            author=self.other_author,
            post=self.post,
            body="Child reply body",
            parent_reply=first_page_parent,
        )

        self.assertEqual(
            first_page_parent.get_absolute_url(),
            f"/forum/{self.post.pk}#reply-{first_page_parent.pk}",
        )
        self.assertEqual(
            last_page_child.get_absolute_url(),
            f"/forum/{self.post.pk}/page-3#reply-{last_page_child.pk}",
        )

    @override_settings(RESULTS_PER_PAGE=2)
    def test_reply_permalink_counts_removed_replies(self):
        # The thread page paginates over ALL replies (removed ones render as placeholder rows),
        # so get_absolute_url must count the same way. Otherwise the URL points at a page
        # that does not contain the reply.
        for index in range(3):
            removed = Reply.objects.create(
                author=self.other_author,
                post=self.post,
                body=f"Removed reply body number {index}",
            )
            removed.removal_date = timezone.now()
            removed.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
            removed.save()
        target = Reply.objects.create(author=self.author, post=self.post, body="Target reply body")

        self.assertEqual(
            target.get_absolute_url(),
            f"/forum/{self.post.pk}/page-2#reply-{target.pk}",
        )

        response = self.client.get(reverse("forum_post_page", args=[self.post.pk, 2]))
        self.assertContains(response, f'id="reply-{target.pk}"')

    def test_reply_visible_if_parent_reply_is_removed(self):
        parent = Reply.objects.create(author=self.author, post=self.post, body="Parent reply body")
        child = Reply.objects.create(
            author=self.other_author, post=self.post, body="Child reply body", parent_reply=parent
        )
        parent.removal_date = timezone.now()
        parent.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        parent.save()

        response = self.client.get(reverse("forum_post", args=[self.post.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, f'id="reply-{parent.pk}"')
        self.assertContains(response, f'id="reply-{child.pk}"')
        self.assertContains(response, "This reply was removed by a moderator.")


class PasswordChangeViewTests(TestCase):
    def test_logged_out_user_is_redirected_to_login(self):
        response = self.client.get(reverse("forum_password_change"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/forum/login"))

    def test_password_changes_shows_success_message(self):
        user = get_user_model().objects.create_user(username="alice", password="old-password-123")
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_password_change"),
            {
                "old_password": "old-password-123",
                "new_password1": "new-password-456",
                "new_password2": "new-password-456",
            },
        )

        self.assertRedirects(response, reverse("forum_password_change"), fetch_redirect_response=False)
        user.refresh_from_db()
        self.assertTrue(user.check_password("new-password-456"))
        follow_up = self.client.get(reverse("forum_password_change"))
        self.assertContains(follow_up, "Password changed.")

    def test_error_old_password_incorrect(self):
        user = get_user_model().objects.create_user(username="alice", password="old-password-123")
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_password_change"),
            {
                "old_password": "wrong-password",
                "new_password1": "new-password-456",
                "new_password2": "new-password-456",
            },
        )

        self.assertEqual(response.status_code, 200)
        user.refresh_from_db()
        self.assertTrue(user.check_password("old-password-123"))

    def test_error_new_passwords_differ(self):
        user = get_user_model().objects.create_user(username="alice", password="old-password-123")
        self.client.force_login(user)

        response = self.client.post(
            reverse("forum_password_change"),
            {
                "old_password": "old-password-123",
                "new_password1": "new-password-456",
                "new_password2": "different-password-789",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "didn’t match")
        user.refresh_from_db()
        self.assertTrue(user.check_password("old-password-123"))


@override_settings(
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "admin-settings-singleton"}
    },
)
class ForumAdminSettingsSingletonTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_changes_always_update_the_same_instance(self):
        ForumAdminSettings(disable_signup=True).save()
        ForumAdminSettings(pk=42, disable_posting=True).save()
        loaded = ForumAdminSettings.load()
        loaded.disable_replying = True
        loaded.save()

        self.assertEqual(ForumAdminSettings.objects.count(), 1)
        row = ForumAdminSettings.objects.get()
        self.assertEqual(row.pk, 1)
        self.assertTrue(row.disable_posting)
        self.assertTrue(row.disable_replying)


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "admin-settings-view"}},
)
class AdminSettingsViewTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_anonymous_is_redirected_to_login(self):
        response = self.client.get(reverse("forum_admin_settings"))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/forum/login"))

    def test_regular_user_gets_403(self):
        self.client.force_login(get_user_model().objects.create_user(username="bob"))
        response = self.client.get(reverse("forum_admin_settings"))
        self.assertEqual(response.status_code, 403)

    def test_moderator_gets_403(self):
        moderator = get_user_model().objects.create_user(username="mod", is_staff=True)
        self.client.force_login(moderator)
        response = self.client.get(reverse("forum_admin_settings"))
        self.assertEqual(response.status_code, 403)

    def test_admin_can_view_page(self):
        admin = get_user_model().objects.create_user(username="admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(reverse("forum_admin_settings"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Disable posting")

    def test_admin_can_set_and_clear_flags(self):
        admin = get_user_model().objects.create_user(username="admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)

        self.client.post(
            reverse("forum_admin_settings"),
            {
                "disable_signup": "on",
                "disable_posting": "on",
                "disable_replying": "on",
                "readonly_new_users": "on",
                "disable_email_digests": "on",
            },
        )
        settings_row = ForumAdminSettings.objects.get(pk=1)
        self.assertTrue(settings_row.disable_signup)
        self.assertTrue(settings_row.disable_posting)
        self.assertTrue(settings_row.disable_replying)
        self.assertTrue(settings_row.readonly_new_users)
        self.assertTrue(settings_row.disable_email_digests)

        self.client.post(reverse("forum_admin_settings"), {})
        settings_row = ForumAdminSettings.objects.get(pk=1)
        self.assertFalse(settings_row.disable_signup)
        self.assertFalse(settings_row.disable_posting)
        self.assertFalse(settings_row.disable_replying)
        self.assertFalse(settings_row.readonly_new_users)
        self.assertFalse(settings_row.disable_email_digests)


class AdminSettingsLinkVisibilityTests(TestCase):
    def test_admin_sees_link_in_settings(self):
        admin = get_user_model().objects.create_user(
            username="admin", email="admin@example.com", is_staff=True, is_superuser=True
        )
        self.client.force_login(admin)
        response = self.client.get(reverse("forum_settings"))
        self.assertContains(response, reverse("forum_admin_settings"))

    def test_moderator_does_not_see_link_in_settings(self):
        moderator = get_user_model().objects.create_user(username="mod", email="mod@example.com", is_staff=True)
        self.client.force_login(moderator)
        response = self.client.get(reverse("forum_settings"))
        self.assertNotContains(response, reverse("forum_admin_settings"))

    def test_regular_user_does_not_see_link_in_settings(self):
        user = get_user_model().objects.create_user(username="bob", email="bob@example.com")
        self.client.force_login(user)
        response = self.client.get(reverse("forum_settings"))
        self.assertNotContains(response, reverse("forum_admin_settings"))

    def test_admin_sees_link_in_forum_user_menu(self):
        admin = get_user_model().objects.create_user(username="admin", is_staff=True, is_superuser=True)
        self.client.force_login(admin)
        response = self.client.get(reverse("forum_index"))
        self.assertContains(response, reverse("forum_admin_settings"))

    def test_moderator_does_not_see_link_in_forum_user_menu(self):
        moderator = get_user_model().objects.create_user(username="mod", is_staff=True)
        self.client.force_login(moderator)
        response = self.client.get(reverse("forum_index"))
        self.assertNotContains(response, reverse("forum_admin_settings"))

    def test_regular_user_does_not_see_link_in_forum_user_menu(self):
        user = get_user_model().objects.create_user(username="bob")
        self.client.force_login(user)
        response = self.client.get(reverse("forum_index"))
        self.assertNotContains(response, reverse("forum_admin_settings"))


@override_settings(
    CACHES={
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "lockdown-enforcement"}
    },
)
class LockdownEnforcementTests(TestCase):
    def setUp(self):
        cache.clear()
        thirty_days_ago = timezone.now() - timedelta(days=30)
        self.author = get_user_model().objects.create_user(username="alice", date_joined=thirty_days_ago)
        self.old_user = get_user_model().objects.create_user(username="bob", password="pw", date_joined=thirty_days_ago)
        self.new_user = get_user_model().objects.create_user(username="carol", password="pw")
        self.staff_user = get_user_model().objects.create_user(
            username="mod", password="pw", is_staff=True, date_joined=thirty_days_ago
        )
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")

    def test_disable_posting_blocks_non_staff(self):
        ForumAdminSettings(disable_posting=True).save()
        self.client.force_login(self.old_user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "A new post title", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Post.objects.filter(author=self.old_user).exists())

    def test_disable_posting_allows_staff(self):
        ForumAdminSettings(disable_posting=True).save()
        self.client.force_login(self.staff_user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "A new post title", "category": "other", "body": "This is the body of the post"},
        )

        self.assertTrue(Post.objects.filter(author=self.staff_user).exists())

    def test_disable_replying_blocks_non_staff(self):
        ForumAdminSettings(disable_replying=True).save()
        self.client.force_login(self.old_user)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "This is a reply body"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(post=self.post, author=self.old_user).exists())

    def test_disable_replying_allows_staff(self):
        ForumAdminSettings(disable_replying=True).save()
        self.client.force_login(self.staff_user)

        self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "This is a reply body"},
        )

        self.assertTrue(Reply.objects.filter(post=self.post, author=self.staff_user).exists())

    def test_readonly_new_users_blocks_new_user_from_posting(self):
        ForumAdminSettings(readonly_new_users=True).save()
        self.client.force_login(self.new_user)

        response = self.client.post(
            reverse("forum_new_post"),
            {"title": "A new post title", "category": "other", "body": "This is the body of the post"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Post.objects.filter(author=self.new_user).exists())

    def test_readonly_new_users_allows_established_user_to_post(self):
        ForumAdminSettings(readonly_new_users=True).save()
        self.client.force_login(self.old_user)

        self.client.post(
            reverse("forum_new_post"),
            {"title": "A new post title", "category": "other", "body": "This is the body of the post"},
        )

        self.assertTrue(Post.objects.filter(author=self.old_user).exists())

    def test_readonly_new_users_blocks_new_user_from_replying(self):
        ForumAdminSettings(readonly_new_users=True).save()
        self.client.force_login(self.new_user)

        response = self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "This is a reply body"},
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(Reply.objects.filter(post=self.post, author=self.new_user).exists())

    def test_readonly_new_users_allows_established_user_to_reply(self):
        ForumAdminSettings(readonly_new_users=True).save()
        self.client.force_login(self.old_user)

        self.client.post(
            reverse("forum_post", args=[self.post.pk]),
            {"body": "This is a reply body"},
        )

        self.assertTrue(Reply.objects.filter(post=self.post, author=self.old_user).exists())

    def test_disable_signup_renders_notice_on_get(self):
        ForumAdminSettings(disable_signup=True).save()

        response = self.client.get(reverse("account_signup"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Sign-ups are paused")

    def test_disable_signup_blocks_account_creation(self):
        ForumAdminSettings(disable_signup=True).save()

        self.client.post(
            reverse("account_signup"),
            {
                "email": "dave@example.com",
                "username": "dave",
                "password1": "abc123",
                "password2": "abc123",
            },
        )

        self.assertFalse(get_user_model().objects.filter(username="dave").exists())


class PostReactionViewTests(TestCase):
    def setUp(self):
        self.author = get_user_model().objects.create_user(username="bob")
        self.reactor = get_user_model().objects.create_user(username="alice", password="pw")
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")

    def test_anonymous_user_cannot_react(self):
        response = self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 302)
        self.assertIn("/forum/login", response.url)
        self.assertFalse(PostReaction.objects.filter(post=self.post).exists())

    def test_authenticated_user_can_react(self):
        self.client.force_login(self.reactor)

        self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})

        row = PostReaction.objects.get(user=self.reactor, post=self.post)
        self.assertEqual(row.reaction, "thanks")

    def test_switching_reaction_updates_row_in_place(self):
        self.client.force_login(self.reactor)
        self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})
        first_pk = PostReaction.objects.get(user=self.reactor, post=self.post).pk

        self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "laugh"})

        rows = PostReaction.objects.filter(user=self.reactor, post=self.post)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().pk, first_pk)
        self.assertEqual(rows.get().reaction, "laugh")

    def test_empty_reaction_deletes_row(self):
        PostReaction.objects.create(user=self.reactor, post=self.post, reaction="thanks")
        self.client.force_login(self.reactor)

        self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": ""})

        self.assertFalse(PostReaction.objects.filter(user=self.reactor, post=self.post).exists())

    def test_reacting_to_own_post_returns_400(self):
        self.client.force_login(self.author)

        response = self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PostReaction.objects.filter(user=self.author, post=self.post).exists())

    def test_unknown_reaction_returns_400(self):
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "heart"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PostReaction.objects.filter(user=self.reactor, post=self.post).exists())

    def test_reacting_to_removed_post_returns_404(self):
        self.post.removal_date = timezone.now()
        self.post.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.post.save()
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 404)
        self.assertFalse(PostReaction.objects.filter(user=self.reactor, post=self.post).exists())

    def test_reacting_to_locked_post_returns_400(self):
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_post", args=[self.post.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(PostReaction.objects.filter(user=self.reactor, post=self.post).exists())

    def test_user_cannot_exceed_daily_reaction_limit(self):
        for index in range(settings.FORUM_REACTIONS_PER_USER_PER_DAY):
            earlier_post = Post.objects.create(
                author=self.author, title=f"Earlier post {index}", body="This is the body of the post"
            )
            PostReaction.objects.create(user=self.reactor, post=earlier_post, reaction="thanks")
        self.client.force_login(self.reactor)

        self.client.post(
            reverse("forum_react_post", args=[self.post.pk]),
            {"reaction": "thanks"},
        )

        self.assertFalse(PostReaction.objects.filter(user=self.reactor, post=self.post).exists())


class ReplyReactionViewTests(TestCase):
    def setUp(self):
        self.author = get_user_model().objects.create_user(username="bob")
        self.reactor = get_user_model().objects.create_user(username="alice", password="pw")
        self.post = Post.objects.create(author=self.author, title="A post title", body="This is the body of the post")
        self.reply = Reply.objects.create(author=self.author, post=self.post, body="A reply body")

    def test_anonymous_user_cannot_react(self):
        response = self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 302)
        self.assertIn("/forum/login", response.url)
        self.assertFalse(ReplyReaction.objects.filter(reply=self.reply).exists())

    def test_authenticated_user_can_react(self):
        self.client.force_login(self.reactor)

        self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})

        row = ReplyReaction.objects.get(user=self.reactor, reply=self.reply)
        self.assertEqual(row.reaction, "thanks")

    def test_switching_reaction_updates_row_in_place(self):
        self.client.force_login(self.reactor)
        self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})
        first_pk = ReplyReaction.objects.get(user=self.reactor, reply=self.reply).pk

        self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "laugh"})

        rows = ReplyReaction.objects.filter(user=self.reactor, reply=self.reply)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().pk, first_pk)
        self.assertEqual(rows.get().reaction, "laugh")

    def test_empty_reaction_deletes_row(self):
        ReplyReaction.objects.create(user=self.reactor, reply=self.reply, reaction="thanks")
        self.client.force_login(self.reactor)

        self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": ""})

        self.assertFalse(ReplyReaction.objects.filter(user=self.reactor, reply=self.reply).exists())

    def test_reacting_to_own_reply_returns_400(self):
        self.client.force_login(self.author)

        response = self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReplyReaction.objects.filter(user=self.author, reply=self.reply).exists())

    def test_unknown_reaction_returns_400(self):
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "heart"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReplyReaction.objects.filter(user=self.reactor, reply=self.reply).exists())

    def test_reacting_to_removed_reply_returns_404(self):
        self.reply.removal_date = timezone.now()
        self.reply.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.reply.save()
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 404)
        self.assertFalse(ReplyReaction.objects.filter(user=self.reactor, reply=self.reply).exists())

    def test_reacting_to_reply_on_locked_post_returns_400(self):
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.reactor)

        response = self.client.post(reverse("forum_react_reply", args=[self.reply.pk]), {"reaction": "thanks"})

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReplyReaction.objects.filter(user=self.reactor, reply=self.reply).exists())


class ReactionModelTests(TestCase):
    def test_reaction_by_returns_user_reaction_code(self):
        author = get_user_model().objects.create_user(username="bob")
        reactor = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=author, title="A post title", body="This is the body of the post")
        PostReaction.objects.create(user=reactor, post=post, reaction="thanks")

        self.assertEqual(post.reaction_by(reactor), "thanks")

    def test_reaction_by_returns_none_without_reaction(self):
        author = get_user_model().objects.create_user(username="bob")
        other = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=author, title="A post title", body="This is the body of the post")

        self.assertIsNone(post.reaction_by(other))

    def test_reaction_count_by_type_groups_by_emoji_and_sorts_descending(self):
        author = get_user_model().objects.create_user(username="author")
        alice = get_user_model().objects.create_user(username="alice")
        bob = get_user_model().objects.create_user(username="bob")
        charlie = get_user_model().objects.create_user(username="charlie")
        dan = get_user_model().objects.create_user(username="dan")
        post = Post.objects.create(author=author, title="A post title", body="This is the body of the post")
        PostReaction.objects.create(user=alice, post=post, reaction="thanks")
        PostReaction.objects.create(user=bob, post=post, reaction="thanks")
        PostReaction.objects.create(user=charlie, post=post, reaction="thanks")
        PostReaction.objects.create(user=dan, post=post, reaction="laugh")

        self.assertEqual(list(post.reaction_count_by_type().items()), [("thanks", 3), ("laugh", 1)])

    def test_reaction_count_by_type_is_empty_without_reactions(self):
        author = get_user_model().objects.create_user(username="author")
        post = Post.objects.create(author=author, title="A post title", body="This is the body of the post")

        self.assertEqual(post.reaction_count_by_type(), {})
