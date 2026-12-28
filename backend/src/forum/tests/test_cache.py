from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse

from forum.models import ForumAdminSettings, Post, Reply
from forum.views import IndexView


@override_settings(
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "forum-cache-tests"}},
    RESULTS_PER_PAGE=2,
)
@patch.object(IndexView, "paginate_by", 2)
class ForumCacheTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        ForumAdminSettings.objects.filter(pk=1).update(launch_mode=False)
        cls.user = get_user_model().objects.create_user(username="alice")
        cls.post = Post.objects.create(author=cls.user, title="Original title", body="Original body")
        cls.url = reverse("forum_post", args=[cls.post.pk])

    def setUp(self):
        cache.clear()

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
