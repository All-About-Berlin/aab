from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from forum.models import ForumAdminSettings, Post, Reply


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
