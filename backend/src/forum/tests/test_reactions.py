from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from forum.models import Post, PostReaction, RemovalReason, Reply, ReplyReaction


class ReactionViewTestsMixin:
    """
    Shared tests for PostReactionView and ReplyReactionView
    """

    reaction_model = None
    react_url_name = ""

    def react(self, target, reaction):
        return self.client.post(reverse(self.react_url_name, args=[target.pk]), {"reaction": reaction})

    def test_anonymous_user_cannot_react(self):
        response = self.react(self.reaction_target, "thanks")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/forum/login", response.url)
        self.assertFalse(self.reaction_model.objects.filter(**self.reaction_target_filter).exists())

    def test_authenticated_user_can_react(self):
        self.client.force_login(self.reacting_user)
        self.react(self.reaction_target, "thanks")
        row = self.reaction_model.objects.get(user=self.reacting_user, **self.reaction_target_filter)
        self.assertEqual(row.reaction, "thanks")

    def test_switching_reaction_updates_row_in_place(self):
        self.client.force_login(self.reacting_user)
        self.react(self.reaction_target, "thanks")
        first_pk = self.reaction_model.objects.get(user=self.reacting_user, **self.reaction_target_filter).pk

        self.react(self.reaction_target, "laugh")

        rows = self.reaction_model.objects.filter(user=self.reacting_user, **self.reaction_target_filter)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().pk, first_pk)
        self.assertEqual(rows.get().reaction, "laugh")

    def test_empty_reaction_deletes_row(self):
        self.reaction_model.objects.create(user=self.reacting_user, reaction="thanks", **self.reaction_target_filter)
        self.client.force_login(self.reacting_user)

        self.react(self.reaction_target, "")

        self.assertFalse(
            self.reaction_model.objects.filter(user=self.reacting_user, **self.reaction_target_filter).exists()
        )

    def test_reacting_to_own_target_returns_400(self):
        self.client.force_login(self.author)

        response = self.react(self.reaction_target, "thanks")

        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.reaction_model.objects.filter(user=self.author, **self.reaction_target_filter).exists())

    def test_unknown_reaction_returns_400(self):
        self.client.force_login(self.reacting_user)

        response = self.react(self.reaction_target, "heart")

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            self.reaction_model.objects.filter(user=self.reacting_user, **self.reaction_target_filter).exists()
        )

    def test_reacting_to_removed_target_returns_404(self):
        self.reaction_target.removal_date = timezone.now()
        self.reaction_target.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        self.reaction_target.save()
        self.client.force_login(self.reacting_user)

        response = self.react(self.reaction_target, "thanks")

        self.assertEqual(response.status_code, 404)
        self.assertFalse(
            self.reaction_model.objects.filter(user=self.reacting_user, **self.reaction_target_filter).exists()
        )

    def test_reacting_on_locked_post_returns_400(self):
        self.post.locked_date = timezone.now()
        self.post.save()
        self.client.force_login(self.reacting_user)

        response = self.react(self.reaction_target, "thanks")

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            self.reaction_model.objects.filter(user=self.reacting_user, **self.reaction_target_filter).exists()
        )


class PostReactionViewTests(ReactionViewTestsMixin, TestCase):
    reaction_model = PostReaction
    react_url_name = "forum_react_post"

    @classmethod
    def setUpTestData(cls):
        cls.author = get_user_model().objects.create_user(username="bob")
        cls.reacting_user = get_user_model().objects.create_user(username="alice", password="pw")
        cls.post = Post.objects.create(author=cls.author, title="A post title", body="This is the body of the post")
        cls.reaction_target = cls.post
        cls.reaction_target_filter = {"post": cls.post}

    def test_user_cannot_exceed_daily_reaction_limit(self):
        for index in range(settings.FORUM_REACTIONS_PER_USER_PER_DAY):
            earlier_post = Post.objects.create(
                author=self.author, title=f"Earlier post {index}", body="This is the body of the post"
            )
            PostReaction.objects.create(user=self.reacting_user, post=earlier_post, reaction="thanks")
        self.client.force_login(self.reacting_user)

        self.react(self.post, "thanks")

        self.assertFalse(PostReaction.objects.filter(user=self.reacting_user, post=self.post).exists())


class ReplyReactionViewTests(ReactionViewTestsMixin, TestCase):
    reaction_model = ReplyReaction
    react_url_name = "forum_react_reply"

    @classmethod
    def setUpTestData(cls):
        cls.author = get_user_model().objects.create_user(username="bob")
        cls.reacting_user = get_user_model().objects.create_user(username="alice", password="pw")
        cls.post = Post.objects.create(author=cls.author, title="A post title", body="This is the body of the post")
        cls.reply = Reply.objects.create(author=cls.author, post=cls.post, body="A reply body")
        cls.reaction_target = cls.reply
        cls.reaction_target_filter = {"reply": cls.reply}


class ReactionModelTests(TestCase):
    def test_reaction_by_returns_user_reaction_code(self):
        author = get_user_model().objects.create_user(username="bob")
        reacting_user = get_user_model().objects.create_user(username="alice")
        post = Post.objects.create(author=author, title="A post title", body="This is the body of the post")
        PostReaction.objects.create(user=reacting_user, post=post, reaction="thanks")

        self.assertEqual(post.reaction_by(reacting_user), "thanks")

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
