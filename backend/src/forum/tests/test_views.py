from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from forum.models import (
    ForumAdminSettings,
    Post,
    PostReaction,
    RemovalReason,
    Reply,
    ReplyReaction,
    ReportedPost,
    ReportedReply,
)
from forum.views import IndexView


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
