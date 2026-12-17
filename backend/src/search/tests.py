from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone

from forum.models import Post, RemovalReason, Reply
from search.services import to_post_document, to_reply_document


class ForumSearchIndexSignalTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="alice")
        patcher = patch("search.services.get_forum_search_index")
        get_index = patcher.start()
        self.addCleanup(patcher.stop)
        self.index = MagicMock()
        get_index.return_value = self.index

    def test_creating_post_adds_it_to_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A nice post title", body="A nice post body text")

        self.index.add_documents.assert_called_once()
        document = self.index.add_documents.call_args.args[0][0]
        self.assertEqual(document["id"], f"post_{post.pk}")
        self.assertEqual(document["title"], "A nice post title")
        self.assertEqual(document["body"], "A nice post body text")

    def test_editing_post_reindexes_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="Original title", body="Original body text")
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            post.title = "Edited title"
            post.save()

        document = self.index.add_documents.call_args.args[0][0]
        self.assertEqual(document["id"], f"post_{post.pk}")
        self.assertEqual(document["title"], "Edited title")

    def test_removing_post_removes_it_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="Spam title line", body="Spam body text")
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            post.removal_date = timezone.now()
            post.save()

        self.index.add_documents.assert_not_called()
        self.index.delete_document.assert_called_with(f"post_{post.pk}")

        # Remove replies too
        self.index.delete_documents.assert_called_with({"filter": f"post_id = {post.pk}"})

    def test_restoring_post_reindexes_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(
                author=self.user,
                title="Removed post title",
                body="Removed post body text",
                removal_date=timezone.now(),
            )
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            post.removal_date = None
            post.save()

        document = self.index.add_documents.call_args.args[0][0]
        self.assertEqual(document["id"], f"post_{post.pk}")

    def test_hard_deleting_post_removes_it_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
        post_id = post.pk
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            post.delete()

        self.index.delete_document.assert_called_with(f"post_{post_id}")

    def test_creating_reply_adds_it_to_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            reply = Reply.objects.create(author=self.user, post=post, body="A reply body text")

        document = self.index.add_documents.call_args.args[0][0]
        self.assertEqual(document["id"], f"reply_{reply.pk}")
        self.assertEqual(document["body"], "A reply body text")
        self.assertEqual(document["post_id"], post.pk)

    def test_editing_reply_reindexes_it(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
            reply = Reply.objects.create(author=self.user, post=post, body="Original reply body")
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            reply.body = "Edited reply body"
            reply.save()

        document = self.index.add_documents.call_args.args[0][0]
        self.assertEqual(document["id"], f"reply_{reply.pk}")
        self.assertEqual(document["body"], "Edited reply body")

    def test_soft_removing_reply_removes_it_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
            reply = Reply.objects.create(author=self.user, post=post, body="A reply body text")
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            reply.removal_date = timezone.now()
            reply.save()

        self.index.delete_document.assert_called_with(f"reply_{reply.pk}")

    def test_hard_deleting_reply_removes_it_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
            reply = Reply.objects.create(author=self.user, post=post, body="A reply body text")
        reply_id = reply.pk
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            reply.delete()

        self.index.delete_document.assert_called_with(f"reply_{reply_id}")

    def test_banning_user_removes_their_posts_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            spammer = get_user_model().objects.create_user(username="spammer")
            active_post = Post.objects.create(
                author=spammer, title="Active post title", body="An active post body text"
            )
            Post.objects.create(
                author=spammer,
                title="Mod removed post title",
                body="A mod removed post body text",
                removal_date=timezone.now(),
                removal_reason=RemovalReason.REMOVED_BY_MODERATOR,
            )
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            spammer.ban(remove_posts_and_comments=True)

        self.index.delete_document.assert_called_once_with(f"post_{active_post.pk}")

    def test_banning_user_removes_their_replies_from_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            spammer = get_user_model().objects.create_user(username="spammer")
            parent_post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
            active_reply = Reply.objects.create(author=spammer, post=parent_post, body="An active reply body text")
            Reply.objects.create(
                author=spammer,
                post=parent_post,
                body="A mod removed reply body text",
                removal_date=timezone.now(),
                removal_reason=RemovalReason.REMOVED_BY_MODERATOR,
            )
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            spammer.ban(remove_posts_and_comments=True)

        self.index.delete_document.assert_called_once_with(f"reply_{active_reply.pk}")

    def test_unbanning_user_restores_their_posts_in_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            spammer = get_user_model().objects.create_user(username="spammer")
            active_post = Post.objects.create(
                author=spammer, title="Active post title", body="An active post body text"
            )
            Post.objects.create(
                author=spammer,
                title="Mod removed post title",
                body="A mod removed post body text",
                removal_date=timezone.now(),
                removal_reason=RemovalReason.REMOVED_BY_MODERATOR,
            )
            spammer.ban(remove_posts_and_comments=True)
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            spammer.unban()

        active_post.refresh_from_db()
        self.index.add_documents.assert_called_once_with([to_post_document(active_post)])

    def test_unbanning_user_restores_their_replies_in_index(self):
        with self.captureOnCommitCallbacks(execute=True):
            spammer = get_user_model().objects.create_user(username="spammer")
            parent_post = Post.objects.create(author=self.user, title="A post title", body="A post body text")
            active_reply = Reply.objects.create(author=spammer, post=parent_post, body="An active reply body text")
            Reply.objects.create(
                author=spammer,
                post=parent_post,
                body="A mod removed reply body text",
                removal_date=timezone.now(),
                removal_reason=RemovalReason.REMOVED_BY_MODERATOR,
            )
            spammer.ban(remove_posts_and_comments=True)
        self.index.reset_mock()

        with self.captureOnCommitCallbacks(execute=True):
            spammer.unban()

        active_reply.refresh_from_db()
        parent_post.refresh_from_db()
        self.assertEqual(self.index.add_documents.call_count, 2)
        self.index.add_documents.assert_any_call([to_reply_document(active_reply)])
        self.index.add_documents.assert_any_call([to_post_document(parent_post)])
