from collections import Counter, OrderedDict
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser, AbstractUser, AnonymousUser
from django.core.cache import cache
from django.core.validators import MaxLengthValidator, MinLengthValidator
from django.db import models, transaction
from django.urls import reverse
from django.utils import timezone
from django_countries.fields import CountryField

TITLE_MIN_LENGTH = 10
TITLE_MAX_LENGTH = 100
BODY_MIN_LENGTH = 10
BODY_MAX_LENGTH = 30000


class User(AbstractUser):
    email_notifications = models.BooleanField(default=True)
    last_email_digest_date = models.DateTimeField(null=True, blank=True)
    signup_ip = models.GenericIPAddressField(null=True, blank=True)
    signup_ip_location = CountryField(blank=True)
    last_login_ip = models.GenericIPAddressField(null=True, blank=True)
    last_login_ip_location = CountryField(blank=True)
    flair = models.CharField(max_length=25, blank=True)
    flair_url = models.URLField(blank=True)
    full_name = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)

    @property
    def display_username(self) -> str:
        return self.full_name or f"@{self.username}"

    @property
    def is_new(self) -> bool:
        # New users can have restricted permissions or lower rate limits
        return self.date_joined >= timezone.now() - timedelta(hours=24)

    def can_post(self) -> bool:
        if self.is_staff:
            return True
        forum_settings = ForumAdminSettings.load()
        if forum_settings.disable_posting:
            return False
        if forum_settings.readonly_new_users and self.is_new:
            return False
        return True

    def can_reply(self) -> bool:
        if self.is_staff:
            return True
        forum_settings = ForumAdminSettings.load()
        if forum_settings.disable_replying:
            return False
        if forum_settings.readonly_new_users and self.is_new:
            return False
        return True

    def get_absolute_url(self) -> str:
        return reverse("forum_user", args=[self.username])

    @transaction.atomic
    def ban(self, remove_posts_and_comments: bool) -> None:
        self.is_active = False
        self.save()
        if remove_posts_and_comments:
            now = timezone.now()
            # Don't batch those queries! Signals rely on individual save() calls
            for post in self.forum_posts.filter(removal_date__isnull=True):
                post.removal_date = now
                post.removal_reason = RemovalReason.USER_BANNED
                post.save()
            for reply in self.forum_replies.filter(removal_date__isnull=True):
                reply.removal_date = now
                reply.removal_reason = RemovalReason.USER_BANNED
                reply.save()

    @transaction.atomic
    def unban(self) -> None:
        self.is_active = True
        self.save()
        # Don't batch those queries! Signals rely on individual save() calls
        for post in self.forum_posts.filter(removal_reason=RemovalReason.USER_BANNED):
            post.removal_date = None
            post.removal_reason = ""
            post.save()
        for reply in self.forum_replies.filter(removal_reason=RemovalReason.USER_BANNED):
            reply.removal_date = None
            reply.removal_reason = ""
            reply.save()

    def can_be_banned_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        # Only mods can ban users
        if not user.is_staff:
            return False

        # Can't ban already banned users
        if not self.is_active:
            return False

        # Users can't ban themselves
        if self == user:
            return False

        # Only admins can ban other mods
        if self.is_staff and not user.is_superuser:
            return False

        return True

    def can_be_unbanned_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff and not self.is_active

    def can_be_promoted_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_superuser and self.is_active and not self.is_staff

    def can_be_demoted_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_superuser and self.is_staff and not self.is_superuser


class Category(models.TextChoices):
    HOUSING = "housing", "Housing"
    WORK = "work", "Work"
    IMMIGRATION = "immigration", "Immigration"
    LIVING_IN_GERMANY = "living-in-germany", "Life in Germany"
    PERSONAL_FINANCE = "personal-finance", "Personal finance"
    FAMILY_FRIENDS_PETS = "family-friends-pets", "Family, friends, pets"
    WHERE_TO_FIND = "where-to-find", "Where to find..."
    SELF_EMPLOYMENT = "self-employment", "Self-employment"
    OTHER = "other", "Other"


class RemovalReason(models.TextChoices):
    USER_BANNED = "user_banned", "User banned"
    REMOVED_BY_MODERATOR = "removed_by_moderator", "Removed by moderator"
    REMOVED_BY_USER = "removed_by_user", "Removed by user"
    OTHER = "other", "Other"


class ReactionChoices(models.TextChoices):
    THANKS = "thanks", "Thanks"
    METOO = "metoo", "Me too"
    SURPRISE = "surprise", "Surprising"
    LAUGH = "laugh", "Funny"
    SAD = "sad", "Sad"
    ANGRY = "angry", "Frustrating"


class BaseEntryQuerySet(models.QuerySet):
    def visible(self):
        return self.filter(removal_date__isnull=True)


class ReplyQuerySet(BaseEntryQuerySet):
    def with_parent_children_author_and_reports(self):
        """
        Used to display the reply list
        """
        return self.select_related(
            "author",
            "post",
            "parent_reply__author",
        ).prefetch_related(
            models.Prefetch(
                "reports",
                queryset=ReportedReply.objects.filter(dismissed_date__isnull=True).select_related("reported_by"),
            ),
            models.Prefetch(
                "child_replies",
                queryset=Reply.objects.visible().order_by("creation_date"),
            ),
            "reactions",
        )


class BaseEntry(models.Model):
    class Meta:
        abstract = True

    @property
    def is_removed(self) -> bool:
        return self.removal_date is not None

    @property
    def report_count(self) -> int:
        return len(self.reports.all())

    def is_reported_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        if not user.is_authenticated:
            return False
        return any(report.reported_by_id == user.pk for report in self.reports.all())

    def can_be_viewed_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff or not self.is_removed

    def can_be_removed_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff and not self.is_removed

    def can_be_restored_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff and self.is_removed

    def can_be_reported_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return (
            user.is_authenticated
            and self.author_id != user.pk
            and not self.is_removed
            and not self.is_reported_by(user)
        )

    def reports_can_be_dismissed_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return self.is_reported_by(user)

    def has_reports_dismissable_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff and self.report_count > 0

    def can_be_reacted_to_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_authenticated and self.author_id != user.pk and not self.is_removed and not self.post.is_locked

    def reaction_by(self, user: AbstractBaseUser | AnonymousUser) -> str | None:
        # Returns a given user's reaction, or None
        if not user.is_authenticated:
            return None
        for reaction in self.reactions.all():
            if reaction.user_id == user.pk:
                return reaction.reaction
        return None

    def reaction_count_by_type(self) -> OrderedDict[str, int]:
        # Returns the number of reactions of each type, sorted from highest to lowest count
        return OrderedDict(Counter(r.reaction for r in self.reactions.all()).most_common())


class Post(BaseEntry):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="forum_posts")
    author_ip = models.GenericIPAddressField(null=True, blank=True)
    author_ip_location = CountryField(blank=True)
    title = models.CharField(
        max_length=TITLE_MAX_LENGTH,
        validators=[
            MinLengthValidator(
                TITLE_MIN_LENGTH,
                message=f"Your post title must have at least {TITLE_MIN_LENGTH} characters.",
            ),
        ],
    )
    body = models.TextField(
        validators=[
            MinLengthValidator(
                BODY_MIN_LENGTH,
                message=f"Your post must have at least {BODY_MIN_LENGTH} characters.",
            ),
            MaxLengthValidator(
                BODY_MAX_LENGTH,
                message=f"Your post must have at most {BODY_MAX_LENGTH:,} characters.",
            ),
        ],
    )
    category = models.CharField(max_length=32, choices=Category, default=Category.OTHER)
    creation_date = models.DateTimeField(auto_now_add=True, db_index=True)
    modification_date = models.DateTimeField(auto_now=True, db_index=True)
    removal_date = models.DateTimeField(null=True, blank=True)
    removal_reason = models.CharField(max_length=32, choices=RemovalReason, blank=True)
    locked_date = models.DateTimeField(null=True, blank=True)

    objects = BaseEntryQuerySet.as_manager()

    @property
    def is_locked(self) -> bool:
        return self.locked_date is not None

    @property
    def post(self) -> "Post":
        return self

    def can_be_replied_to_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        if not user.is_authenticated or self.is_locked or self.is_removed:
            return False
        return user.can_reply()

    def can_be_locked_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff and not self.is_removed

    def can_be_followed_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_authenticated and not self.is_removed

    def can_be_moderated_by(self, user: AbstractBaseUser | AnonymousUser) -> bool:
        return user.is_staff

    def get_absolute_url(self) -> str:
        return reverse("forum_post", args=[self.pk])

    def __str__(self):
        return self.title

    class Meta:
        verbose_name_plural = "posts"
        indexes = [models.Index(fields=["author", "creation_date"])]


class Reply(BaseEntry):
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="forum_replies")
    author_ip = models.GenericIPAddressField(null=True, blank=True)
    author_ip_location = CountryField(blank=True)
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="replies")
    parent_reply = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="child_replies",
    )
    body = models.TextField(
        validators=[
            MinLengthValidator(
                BODY_MIN_LENGTH,
                message=f"Your reply must have at least {BODY_MIN_LENGTH} characters.",
            ),
            MaxLengthValidator(
                BODY_MAX_LENGTH,
                message=f"Your reply must have at most {BODY_MAX_LENGTH:,} characters.",
            ),
        ],
    )
    creation_date = models.DateTimeField(auto_now_add=True, db_index=True)
    modification_date = models.DateTimeField(auto_now=True)
    removal_date = models.DateTimeField(null=True, blank=True)
    removal_reason = models.CharField(max_length=32, choices=RemovalReason, blank=True)

    objects = ReplyQuerySet.as_manager()

    def get_absolute_url(self) -> str:
        # Note: removed replies still count in RESULTS_PER_PAGE, because they're shown as a "reply removed" message
        earlier_replies = Reply.objects.filter(post=self.post, creation_date__lt=self.creation_date).count()
        page = earlier_replies // settings.RESULTS_PER_PAGE + 1
        if page > 1:
            url = reverse("forum_post_page", args=[self.post.pk, page])
        else:
            url = reverse("forum_post", args=[self.post.pk])
        return f"{url}#reply-{self.pk}"

    class Meta:
        ordering = ["creation_date"]
        verbose_name_plural = "replies"
        indexes = [models.Index(fields=["author", "creation_date"])]


class FollowedPost(models.Model):
    """
    Tracks that a user follows a post and gets notified about new replies
    """

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="follows")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="followed_posts", db_index=True)
    creation_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "post")


class ReportedPost(models.Model):
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="forum_reported_posts"
    )
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="reports")
    report_date = models.DateTimeField(auto_now_add=True)
    dismissed_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("reported_by", "post")


class ReportedReply(models.Model):
    reported_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="forum_reported_replies"
    )
    reply = models.ForeignKey(Reply, on_delete=models.CASCADE, related_name="reports")
    report_date = models.DateTimeField(auto_now_add=True)
    dismissed_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ("reported_by", "reply")


class PostReaction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="forum_post_reactions")
    post = models.ForeignKey(Post, on_delete=models.CASCADE, related_name="reactions")
    reaction = models.CharField(max_length=16, choices=ReactionChoices.choices)
    creation_date = models.DateTimeField(auto_now_add=True)
    modification_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "post")


class ReplyReaction(models.Model):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="forum_reply_reactions")
    reply = models.ForeignKey(Reply, on_delete=models.CASCADE, related_name="reactions")
    reaction = models.CharField(max_length=16, choices=ReactionChoices.choices)
    creation_date = models.DateTimeField(auto_now_add=True)
    modification_date = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("user", "reply")


class ForumAdminSettings(models.Model):
    """
    Singleton for forum-wide settings that can be changed from the UI
    """

    CACHE_KEY = "forum_admin_settings"

    launch_mode = models.BooleanField(default=False)
    disable_signup = models.BooleanField(default=False)
    disable_posting = models.BooleanField(default=False)
    disable_replying = models.BooleanField(default=False)
    readonly_new_users = models.BooleanField(default=False)
    disable_email_digests = models.BooleanField(default=False)

    @property
    def is_in_lockdown(self) -> bool:
        return any([self.disable_signup, self.disable_posting, self.disable_replying, self.readonly_new_users])

    def save(self, *args, **kwargs) -> None:
        self.pk = 1
        with transaction.atomic():
            previous_launch_mode_value = (
                ForumAdminSettings.objects.select_for_update()
                .filter(pk=1)
                .values_list("launch_mode", flat=True)
                .first()
            )
            super().save(*args, **kwargs)

            def refresh_cache() -> None:
                if previous_launch_mode_value != self.launch_mode:
                    cache.clear()
                cache.set(self.CACHE_KEY, self)

            transaction.on_commit(refresh_cache)

    @classmethod
    def load(cls) -> "ForumAdminSettings":
        # Only hit the DB once per thread
        instance = cache.get(cls.CACHE_KEY)
        if instance is None:
            instance, _ = cls.objects.get_or_create(pk=1)
            cache.set(cls.CACHE_KEY, instance)
        return instance
