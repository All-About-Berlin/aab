from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from forum.models import Post, Reply, ReportedPost, ReportedReply


class SelfReportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user_1 = get_user_model().objects.create_user(username="alice")
        cls.user_2 = get_user_model().objects.create_user(username="bob")

    def test_reporting_own_post_returns_400(self):
        post = Post.objects.create(author=self.user_1, title="My own post", body="This is the body of the post")
        self.client.force_login(self.user_1)

        response = self.client.post(reverse("forum_report_post", args=[post.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReportedPost.objects.filter(reported_by=self.user_1, post=post).exists())

    def test_reporting_own_reply_returns_400(self):
        post = Post.objects.create(author=self.user_1, title="My own post", body="This is the body of the post")
        reply = Reply.objects.create(author=self.user_1, post=post, body="My own reply body")
        self.client.force_login(self.user_1)

        response = self.client.post(reverse("forum_report_reply", args=[reply.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(ReportedReply.objects.filter(reported_by=self.user_1, reply=reply).exists())

    def test_can_be_reported_by_returns_false_for_own_content(self):
        post = Post.objects.create(author=self.user_1, title="My own post", body="This is the body of the post")
        reply = Reply.objects.create(author=self.user_1, post=post, body="My own reply body")

        self.assertFalse(post.can_be_reported_by(self.user_1))
        self.assertFalse(reply.can_be_reported_by(self.user_1))

    def test_can_be_reported_by_returns_true_for_someone_elses_content(self):
        post = Post.objects.create(author=self.user_1, title="Alice's post", body="This is the body of the post")
        reply = Reply.objects.create(author=self.user_1, post=post, body="Alice's reply body")

        self.assertTrue(post.can_be_reported_by(self.user_2))
        self.assertTrue(reply.can_be_reported_by(self.user_2))
