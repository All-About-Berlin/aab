import hashlib
import hmac
import logging
from datetime import datetime, timedelta
from urllib.parse import urlencode

from allauth.account import app_settings as allauth_settings
from allauth.account.models import EmailAddress
from allauth.account.views import (
    ConfirmEmailView as BaseConfirmEmailView,
    EmailVerificationSentView as BaseEmailVerificationSentView,
    SignupView as BaseSignupView,
)
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import PasswordChangeView as DjangoPasswordChangeView
from django.contrib.syndication.views import Feed
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.paginator import EmptyPage, Paginator
from django.db import transaction
from django.db.models import Count, Exists, F, IntegerField, Max, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Coalesce
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseGone
from django.shortcuts import redirect, render
from django.template.defaultfilters import pluralize
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import CreateView, DetailView, ListView, TemplateView, UpdateView, View
from django.views.generic.edit import FormMixin
from django_countries import countries

from api.jinja2 import make_safe_markdown
from forum.forms import AdminSettingsForm, PasswordChangeForm, PostForm, ReplyForm, SettingsForm, UserFlairForm
from forum.models import (
    Category,
    FollowedPost,
    ForumAdminSettings,
    Post,
    PostReaction,
    ReactionChoices,
    RemovalReason,
    Reply,
    ReplyReaction,
    ReportedPost,
    ReportedReply,
    User,
)


RATE_LIMIT_INTERVAL = timedelta(minutes=1)

logger = logging.getLogger(__name__)


class RateLimitError(Exception):
    pass


def get_cloudflare_ip_country_code(request: HttpRequest) -> str:
    cf_country = request.META.get("HTTP_CF_IPCOUNTRY", "")
    return cf_country if cf_country in countries else ""


def apply_rate_limit(model, user, ip: str | None = None) -> None:
    if user.is_staff:
        return

    try:
        now = timezone.now()
        a_minute_ago = now - timedelta(minutes=1)
        an_hour_ago = now - timedelta(hours=1)
        a_day_ago = now - timedelta(hours=24)
        is_new_account = user.date_joined >= a_day_ago

        if model is Post:
            if Post.objects.filter(author=user, creation_date__gte=a_minute_ago).exists():
                raise RateLimitError("Wait at least 60 seconds between posts.")

            post_count_last_24_hours = Post.objects.filter(author=user, creation_date__gte=a_day_ago).count()
            if post_count_last_24_hours >= settings.FORUM_POSTS_PER_USER_PER_DAY:
                limit = settings.FORUM_POSTS_PER_USER_PER_DAY
                raise RateLimitError(
                    f"Wait before posting. You can post {pluralize(limit, f'once,{limit} times')} per day."
                )

            if is_new_account:
                posts_last_hour = Post.objects.filter(author=user, creation_date__gte=an_hour_ago).count()
                if posts_last_hour >= settings.FORUM_POSTS_PER_NEW_USER_PER_HOUR:
                    limit = settings.FORUM_POSTS_PER_NEW_USER_PER_HOUR
                    raise RateLimitError(
                        f"Wait before posting. New users can post {pluralize(limit, f'once,{limit} times')} per hour."
                    )
                if post_count_last_24_hours >= settings.FORUM_POSTS_PER_NEW_USER_PER_DAY:
                    limit = settings.FORUM_POSTS_PER_NEW_USER_PER_DAY
                    raise RateLimitError(
                        f"Wait before posting. New users can post {pluralize(limit, f'once,{limit} times')} a day."
                    )

            if ip:
                post_count_from_ip_last_24_hours = Post.objects.filter(
                    author_ip=ip, creation_date__gte=a_day_ago
                ).count()
                if post_count_from_ip_last_24_hours >= settings.FORUM_POSTS_PER_IP_PER_DAY:
                    raise RateLimitError("Wait before posting. There is too much activity from this IP address.")

        elif model is Reply:
            replies_last_24_hours = list(
                Reply.objects.filter(author=user, creation_date__gte=a_day_ago).values_list("creation_date", flat=True)
            )
            replies_last_hour = [reply_date for reply_date in replies_last_24_hours if reply_date >= an_hour_ago]
            replies_last_minute = [reply_date for reply_date in replies_last_hour if reply_date >= a_minute_ago]

            if len(replies_last_minute):
                raise RateLimitError("Wait at least 60 seconds between replies.")

            if is_new_account:
                if len(replies_last_hour) >= settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR:
                    limit = settings.FORUM_REPLIES_PER_NEW_USER_PER_HOUR
                    raise RateLimitError(
                        f"Wait before posting. New users can reply {pluralize(limit, f'once,{limit} times')} per hour."
                    )

            if len(replies_last_24_hours) >= settings.FORUM_REPLIES_PER_USER_PER_DAY:
                limit = settings.FORUM_REPLIES_PER_USER_PER_DAY
                raise RateLimitError(
                    f"Wait before posting. You can reply {pluralize(limit, f'once,{limit} times')} per day."
                )

            if ip:
                reply_count_from_ip_last_24_hours = Reply.objects.filter(
                    author_ip=ip, creation_date__gte=a_day_ago
                ).count()
                if reply_count_from_ip_last_24_hours >= settings.FORUM_REPLIES_PER_IP_PER_DAY:
                    raise RateLimitError("Wait before replying. There is too much activity from this IP address.")

        elif model in (ReportedPost, ReportedReply):
            report_filters = {"reported_by": user, "report_date__gte": a_day_ago}
            report_count_in_last_24_hours = (
                ReportedPost.objects.filter(**report_filters).count()
                + ReportedReply.objects.filter(**report_filters).count()
            )
            if report_count_in_last_24_hours >= settings.FORUM_REPORTS_PER_USER_PER_DAY:
                raise RateLimitError("You have reached the reporting limit for today.")

        elif model in (PostReaction, ReplyReaction):
            reaction_filters = {"user": user, "modification_date__gte": a_day_ago}
            reaction_count_in_last_24_hours = (
                PostReaction.objects.filter(**reaction_filters).count()
                + ReplyReaction.objects.filter(**reaction_filters).count()
            )
            if reaction_count_in_last_24_hours >= settings.FORUM_REACTIONS_PER_USER_PER_DAY:
                raise RateLimitError("You have reached the reaction limit for today.")

        elif model is User:
            if not user.signup_ip:
                return

            accounts_from_ip_last_hour = User.objects.filter(
                Q(signup_ip=user.signup_ip, date_joined__gte=an_hour_ago)
                | Q(last_login_ip=user.signup_ip, last_login__gte=an_hour_ago)
            ).count()
            accounts_from_ip_last_day = User.objects.filter(
                Q(signup_ip=user.signup_ip, date_joined__gte=a_day_ago)
                | Q(last_login_ip=user.signup_ip, last_login__gte=a_day_ago)
            ).count()

            if (
                accounts_from_ip_last_hour >= settings.FORUM_SIGNUPS_PER_IP_PER_HOUR
                or accounts_from_ip_last_day >= settings.FORUM_SIGNUPS_PER_IP_PER_DAY
            ):
                raise RateLimitError("Wait a bit. You are creating too many accounts.")
    except RateLimitError:
        username = getattr(user, "username", "") or "anonymous"
        log_ip = ip or getattr(user, "signup_ip", None) or "-"
        logger.warning("Rate limit hit (user: %s, ip:%s, model: %s)", username, log_ip, model.__name__)
        raise


def get_follow_unfollow_token(user: User, post_id: int | None = None) -> str:
    message = f"{user.pk}:{user.date_joined.isoformat()}"
    if post_id is not None:
        message += f":{post_id}"
    return hmac.new(settings.SECRET_KEY.encode(), message.encode(), hashlib.sha256).hexdigest()


def get_notifications_off_url(user: User) -> str:
    query = urlencode({"user": user.username, "token": get_follow_unfollow_token(user)})
    return f"{settings.BASE_URL}{reverse('forum_turn_off_notifications')}?{query}"


def get_list_unsubscribe_headers(user: User) -> dict[str, str]:
    return {
        "List-Unsubscribe": f"<{get_notifications_off_url(user)}>",
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


class CacheControlMixin:
    """
    Set different cache headers for anonymous and logged-in users. These headers
    affect how Cloudflare caches forum pages.
    """

    anonymous_user_cache_ttl: int = 60
    authenticated_user_cache_ttl: int | None = None

    def get_anonymous_user_cache_ttl(self, request: HttpRequest) -> int:
        return self.anonymous_user_cache_ttl

    def get_authenticated_user_cache_ttl(self, request: HttpRequest) -> int | None:
        return self.authenticated_user_cache_ttl

    def get_cache_control_header(self, request: HttpRequest) -> str:
        if request.user.is_authenticated:
            ttl = self.get_authenticated_user_cache_ttl(request)
            if ttl is None:
                return "private, no-store"
            return f"private, max-age={ttl}"
        return f"public, s-maxage={self.get_anonymous_user_cache_ttl(request)}"

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        response = super().dispatch(request, *args, **kwargs)
        if request.method in ("GET", "HEAD"):
            response["Cache-Control"] = self.get_cache_control_header(request)
        return response


class VersionedCacheMixin:
    """
    Serves a cached page to anonymous GET and HEAD requests. No cache for logged-in users.

    Cache gets invalidated when get_content_modification_date changes.
    """

    cached_methods = {"GET", "HEAD"}

    # Only those GET params are considered for the cache key
    cache_querystring_params: tuple[str, ...] = ()

    def get_content_modification_date(self, request: HttpRequest) -> datetime | None:
        raise NotImplementedError

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        if request.method not in self.cached_methods or request.user.is_authenticated:
            return super().dispatch(request, *args, **kwargs)

        content_timestamp = self.get_content_modification_date(request)
        if content_timestamp is None:
            return super().dispatch(request, *args, **kwargs)

        allowed_querystring_params = [
            (key, value) for key in sorted(self.cache_querystring_params) for value in request.GET.getlist(key)
        ]
        sorted_querystring = urlencode(allowed_querystring_params)
        cache_key = f"{type(self).__name__}:{request.path}:{sorted_querystring}:{content_timestamp.isoformat()}"
        cached_response = cache.get(cache_key)
        if cached_response:
            cached_response["X-Cache"] = "HIT"
            return cached_response

        response = super().dispatch(request, *args, **kwargs)
        if response.status_code == 200:
            if hasattr(response, "render") and not response.is_rendered:
                response.render()
            for cookie in list(response.cookies):
                del response.cookies[cookie]
            cache.set(cache_key, response)
        response["X-Cache"] = "MISS"
        return response


def annotate_posts_with_report_info(queryset):
    post_reports = (
        ReportedPost.objects.filter(post=OuterRef("pk"), dismissed_date__isnull=True)
        .values("post")
        .annotate(count=Count("*"))
        .values("count")
    )
    reported_replies = ReportedReply.objects.filter(
        reply__post=OuterRef("pk"),
        reply__removal_date__isnull=True,
        dismissed_date__isnull=True,
    )
    reply_reports = reported_replies.values("reply__post").annotate(count=Count("*")).values("count")
    first_reported_reply = reported_replies.order_by("reply__creation_date").values("reply_id")[:1]
    return queryset.annotate(
        pending_report_count=(
            Coalesce(Subquery(post_reports, output_field=IntegerField()), 0)
            + Coalesce(Subquery(reply_reports, output_field=IntegerField()), 0)
        ),
        is_reported=Exists(ReportedPost.objects.filter(post=OuterRef("pk"), dismissed_date__isnull=True)),
        first_reported_reply_id=Subquery(first_reported_reply, output_field=IntegerField()),
    )


def attach_first_reported_replies(posts) -> None:
    reply_ids = {post.first_reported_reply_id for post in posts if post.first_reported_reply_id}
    replies_by_id = {reply.pk: reply for reply in Reply.objects.filter(pk__in=reply_ids)}
    for post in posts:
        post.first_reported_reply = replies_by_id.get(post.first_reported_reply_id)


class StaffRequiredMixin(LoginRequiredMixin):
    """
    Only mods and admins
    """

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_staff:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class AdminRequiredMixin(LoginRequiredMixin):
    """
    Only admins (is_superuser)
    """

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and not request.user.is_superuser:
            raise PermissionDenied
        return super().dispatch(request, *args, **kwargs)


class IndexView(CacheControlMixin, VersionedCacheMixin, ListView):
    template_name = "forum/index.html"
    paginate_by = settings.RESULTS_PER_PAGE
    cache_querystring_params = ("category",)

    def get_anonymous_user_cache_ttl(self, request: HttpRequest) -> int:
        # Cache the first page for a shorter time
        return self.anonymous_user_cache_ttl if self.kwargs.get("page", 1) == 1 else 300

    def get_template_names(self) -> list[str]:
        forum_settings = ForumAdminSettings.load()
        if forum_settings.launch_mode and not self.request.user.is_authenticated:
            return ["forum/launchModeIndex.html"]
        return [self.template_name]

    def get_base_queryset(self):
        queryset = Post.objects.visible()
        category = self.request.GET.get("category")
        if category:
            if category not in Category.values:
                raise Http404
            queryset = queryset.filter(category=category)
        return queryset

    def get_content_modification_date(self, request: HttpRequest) -> datetime | None:
        return (
            self.get_base_queryset().order_by("-modification_date").values_list("modification_date", flat=True).first()
        )

    def get_queryset(self):
        visible_replies = Q(replies__removal_date__isnull=True)
        queryset = (
            self.get_base_queryset()
            .defer("body")
            .annotate(
                last_activity_date=Coalesce(Max("replies__creation_date", filter=visible_replies), F("creation_date")),
                reply_count=Count("replies", filter=visible_replies),
            )
        )
        if self.request.user.is_staff:
            return annotate_posts_with_report_info(queryset).order_by("-pending_report_count", "-last_activity_date")
        return queryset.order_by("-last_activity_date")

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        category = self.request.GET.get("category")
        context["category"] = Category(category) if category else None
        if self.request.user.is_staff:
            attach_first_reported_replies(context["page_obj"].object_list)
            context["forum_settings"] = ForumAdminSettings.load()
        return context


class IndexRssFeed(Feed):
    title = "All About Berlin forum"
    link = "/forum"
    description = "All About Berlin's most recent forum threads"
    language = "en"

    def __init__(self, queryset) -> None:
        self.queryset = queryset
        self.safe_markdown = make_safe_markdown()

    def items(self) -> list[Post]:
        return list(self.queryset[:50])

    def item_title(self, item: Post) -> str:
        return item.title

    def item_description(self, item: Post) -> str:
        return self.safe_markdown(item.body)

    def item_pubdate(self, item: Post) -> datetime:
        return item.last_activity_date

    def item_link(self, item: Post) -> str:
        return item.get_absolute_url()

    def item_author_name(self, item: Post) -> str:
        return item.author.username

    def item_categories(self, item: Post) -> list[str]:
        return [item.get_category_display()]


class IndexRssView(IndexView):
    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        # RSS item_description needs body; undo IndexView's defer.
        queryset = (
            self.get_queryset()
            .select_related("author")
            .only("pk", "title", "body", "category", "author", "creation_date")
        )
        return IndexRssFeed(queryset)(request, *args, **kwargs)


class RulesView(CacheControlMixin, TemplateView):
    template_name = "forum/rules.html"
    anonymous_user_cache_ttl = 60 * 60 * 24

    def get_cache_control_header(self, request: HttpRequest) -> str:
        # Also cache for signed-in users
        return f"public, s-maxage={self.get_anonymous_user_cache_ttl(request)}"


class SitemapView(CacheControlMixin, TemplateView):
    template_name = "forum/sitemap.xml"
    content_type = "application/xml"
    cache_key = "forum-sitemap"
    server_cache_ttl = 60 * 60 * 24
    anonymous_user_cache_ttl = 60 * 60 * 24

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        cached_response = cache.get(self.cache_key)
        if cached_response is not None:
            return cached_response
        response = super().dispatch(request, *args, **kwargs)
        if hasattr(response, "render") and not response.is_rendered:
            response.render()
        cache.set(self.cache_key, response, self.server_cache_ttl)
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        page_size = settings.RESULTS_PER_PAGE
        paginator = Paginator(Post.objects.visible().order_by("-modification_date"), page_size)
        context["forum_index_page_numbers"] = list(range(2, paginator.num_pages + 1))

        post_rows = (
            Post.objects.visible()
            .annotate(
                reply_count=Count(
                    "replies",
                    filter=Q(replies__removal_date__isnull=True),
                ),
                last_reply_date=Max(
                    "replies__modification_date",
                    filter=Q(replies__removal_date__isnull=True),
                ),
            )
            .order_by("-modification_date")
            .values("pk", "reply_count", "modification_date", "last_reply_date")
        )
        posts = [
            {
                "pk": row["pk"],
                "extra_pages": range(2, (row["reply_count"] + page_size - 1) // page_size + 1),
                "lastmod": max(filter(None, (row["modification_date"], row["last_reply_date"]))),
            }
            for row in post_rows
        ]
        context["posts"] = posts
        context["forum_index_lastmod"] = max((post["lastmod"] for post in posts), default=timezone.now())
        return context


class PostCreateView(CacheControlMixin, LoginRequiredMixin, CreateView):
    form_class = PostForm
    template_name = "forum/newPost.html"

    def post(self, request, *args, **kwargs):
        if not request.user.can_post():
            raise PermissionDenied
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        try:
            apply_rate_limit(Post, self.request.user, self.request.META.get("HTTP_X_REAL_IP"))
        except RateLimitError as error:
            form.add_error(None, str(error))
            response = self.form_invalid(form)
            response.status_code = 429
            return response
        form.instance.author = self.request.user
        form.instance.author_ip = self.request.META.get("HTTP_X_REAL_IP")
        form.instance.author_ip_location = get_cloudflare_ip_country_code(self.request)
        response = super().form_valid(form)
        if form.cleaned_data["follow_post"]:
            FollowedPost.objects.create(user=self.request.user, post=self.object)
        return response

    def get_success_url(self):
        return self.object.get_absolute_url()


class PostView(CacheControlMixin, VersionedCacheMixin, FormMixin, DetailView):
    model = Post
    template_name = "forum/post.html"
    form_class = ReplyForm
    context_object_name = "post"
    cache_querystring_params = ()

    def get_queryset(self):
        return (
            Post.objects.all()
            .select_related("author")
            .prefetch_related(
                Prefetch(
                    "reports",
                    queryset=ReportedPost.objects.filter(dismissed_date__isnull=True).select_related("reported_by"),
                ),
                "reactions",
            )
        )

    def get_content_modification_date(self, request: HttpRequest) -> datetime | None:
        return self.get_queryset().filter(pk=self.kwargs["pk"]).values_list("modification_date", flat=True).first()

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        self.object = self.get_object()
        if not self.object.can_be_viewed_by(request.user):
            return HttpResponseGone()
        context = self.get_context_data(object=self.object)
        return self.render_to_response(context)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        replies = self.object.replies.with_parent_children_author_and_reports().order_by("creation_date")
        paginator = Paginator(replies, settings.RESULTS_PER_PAGE)
        try:
            context["page_obj"] = paginator.page(self.kwargs.get("page", 1))
        except EmptyPage:
            raise Http404
        context["reaction_choices"] = ReactionChoices
        if self.request.user.is_authenticated:
            context["is_following"] = FollowedPost.objects.filter(user=self.request.user, post=self.object).exists()
            context["forum_settings"] = ForumAdminSettings.load()
        form = context["form"]
        context["parent_reply"] = form.cleaned_data.get("parent_reply") if hasattr(form, "cleaned_data") else None
        return context

    @method_decorator(login_required)
    def post(self, request, *args, **kwargs):
        """
        Add a reply to this post
        """
        self.object = self.get_object()
        if not self.object.can_be_replied_to_by(request.user):
            raise PermissionDenied
        form = self.get_form()
        if form.is_valid():
            return self.form_valid(form)
        return self.form_invalid(form)

    def form_valid(self, form):
        try:
            apply_rate_limit(Reply, self.request.user, self.request.META.get("HTTP_X_REAL_IP"))
        except RateLimitError as error:
            form.add_error(None, str(error))
            response = self.form_invalid(form)
            response.status_code = 429
            return response
        reply = form.save(commit=False)
        reply.author = self.request.user
        reply.author_ip = self.request.META.get("HTTP_X_REAL_IP")
        reply.author_ip_location = get_cloudflare_ip_country_code(self.request)
        reply.post = self.object
        reply.save()
        if form.cleaned_data["follow_post"]:
            FollowedPost.objects.get_or_create(user=self.request.user, post=self.object)
        return redirect(reply.get_absolute_url())


class ReplyPermalinkView(CacheControlMixin, View):
    """
    Post replies are paginated. This redirects to the reply on the correct page
    of a post.

    We use a redirect to avoid calculating the page number of a reply every time
    we link to it.

    Redirects are cached forever, until the forum cache is cleared.
    """

    http_method_names = ["get"]

    def get_reply(self, post_pk: int, reply_pk: int):
        return Reply.objects.filter(pk=reply_pk, post_id=post_pk).only("post_id", "creation_date").first()

    def get(self, request: HttpRequest, pk: int, reply_pk: int) -> HttpResponse:
        cache_key = f"forum_reply_permalink:{pk}:{reply_pk}"
        url = cache.get(cache_key)
        if url is None:
            reply = self.get_reply(pk, reply_pk)
            if reply is None:
                raise Http404

            # Removed replies still count in RESULTS_PER_PAGE: they render as a "reply removed" row.
            earlier_replies = Reply.objects.filter(post_id=reply.post_id, creation_date__lt=reply.creation_date).count()
            page = earlier_replies // settings.RESULTS_PER_PAGE + 1
            post_url = (
                reverse("forum_post_page", args=[reply.post_id, page])
                if page > 1
                else reverse("forum_post", args=[reply.post_id])
            )
            url = f"{post_url}#reply-{reply.pk}"
            cache.set(cache_key, url, timeout=None)
        return redirect(url, permanent=True)


class PostLockView(StaffRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        post = Post.objects.visible().filter(pk=pk).first()
        if post is None:
            raise Http404
        post.locked_date = None if post.is_locked else timezone.now()
        post.save()
        return redirect(post)


class PostReportView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        post = Post.objects.visible().filter(pk=pk).first()
        if post is None:
            raise Http404
        if post.author_id == request.user.pk:
            return HttpResponseBadRequest()
        try:
            apply_rate_limit(ReportedPost, request.user)
        except RateLimitError as error:
            messages.error(request, str(error))
            return redirect(post)
        ReportedPost.objects.get_or_create(reported_by=request.user, post=post)
        return redirect(post)


class PostReactionView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        post = Post.objects.visible().filter(pk=pk).first()
        if post is None:
            raise Http404
        if not post.can_be_reacted_to_by(request.user):
            return HttpResponseBadRequest()
        try:
            apply_rate_limit(PostReaction, request.user)
        except RateLimitError:
            return redirect(post)
        reaction = request.POST.get("reaction")
        if not reaction:
            PostReaction.objects.filter(user=request.user, post=post).delete()
        elif reaction in ReactionChoices.values:
            PostReaction.objects.update_or_create(user=request.user, post=post, defaults={"reaction": reaction})
        else:
            return HttpResponseBadRequest()
        return redirect(post)


class PostDismissReportView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        post = Post.objects.filter(pk=pk).first()
        if post is None:
            raise Http404
        if request.user.is_staff:
            ReportedPost.objects.filter(post=post, dismissed_date__isnull=True).update(dismissed_date=timezone.now())
        else:
            ReportedPost.objects.filter(post=post, reported_by=request.user).delete()
        return redirect(post)


class PostFollowToggleView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        post = Post.objects.filter(pk=pk).first()
        if post is None:
            raise Http404
        if not post.can_be_followed_by(request.user):
            raise PermissionDenied
        with transaction.atomic():
            follow, created = FollowedPost.objects.get_or_create(user=request.user, post=post)
            if not created:
                follow.delete()
        if created:
            messages.success(
                request,
                "You are following this post. You will get a notification when someone replies.",
            )
        else:
            messages.success(
                request, "You are no longer following this post. You will not get notifications about new replies."
            )
        return redirect(post)


class PostUnfollowView(CacheControlMixin, View):
    """
    The URL requires an unguessable HMAC hash to prevent one user from
    unfollowing a post on behalf of another.
    """

    template_name = "forum/unfollowPost.html"

    def get_user_and_post_from_params(self, params, pk):
        post = Post.objects.filter(pk=pk).first()
        user = get_user_model().objects.filter(username=params["user"]).first()
        if user is None or post is None:
            raise KeyError
        if not hmac.compare_digest(get_follow_unfollow_token(user, post.pk), params["token"]):
            raise KeyError
        return user, post

    def get(self, request, pk, *args, **kwargs):
        try:
            user, post = self.get_user_and_post_from_params(request.GET, pk)
        except KeyError:
            return HttpResponseBadRequest()
        return render(
            request,
            self.template_name,
            {
                "token_user": user,
                "post": post,
                "token": request.GET["token"],
                "is_following": FollowedPost.objects.filter(user=user, post=post).exists(),
            },
        )

    def post(self, request, pk, *args, **kwargs):
        try:
            user, post = self.get_user_and_post_from_params(request.POST, pk)
        except KeyError:
            return HttpResponseBadRequest()
        FollowedPost.objects.filter(user=user, post=post).delete()
        return render(
            request,
            self.template_name,
            {"token_user": user, "post": post, "is_following": False},
        )


class ReplyReportView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        reply = Reply.objects.visible().filter(pk=pk).first()
        if reply is None:
            raise Http404
        if reply.author_id == request.user.pk:
            return HttpResponseBadRequest()
        try:
            apply_rate_limit(ReportedReply, request.user)
        except RateLimitError as error:
            messages.error(request, str(error))
            return redirect(reply)
        ReportedReply.objects.get_or_create(reported_by=request.user, reply=reply)
        return redirect(reply)


class ReplyReactionView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        reply = Reply.objects.visible().filter(pk=pk).first()
        if reply is None:
            raise Http404
        if not reply.can_be_reacted_to_by(request.user):
            return HttpResponseBadRequest()
        try:
            apply_rate_limit(ReplyReaction, request.user)
        except RateLimitError:
            return redirect(reply)
        reaction = request.POST.get("reaction")
        if not reaction:
            ReplyReaction.objects.filter(user=request.user, reply=reply).delete()
        elif reaction in ReactionChoices.values:
            ReplyReaction.objects.update_or_create(user=request.user, reply=reply, defaults={"reaction": reaction})
        else:
            return HttpResponseBadRequest()
        return redirect(reply)


class ReplyDismissReportView(LoginRequiredMixin, View):
    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        reply = Reply.objects.filter(pk=pk).first()
        if reply is None:
            raise Http404
        if request.user.is_staff:
            ReportedReply.objects.filter(reply=reply, dismissed_date__isnull=True).update(dismissed_date=timezone.now())
        else:
            ReportedReply.objects.filter(reply=reply, reported_by=request.user).delete()
        return redirect(reply)


class BaseEntryRemoveView(StaffRequiredMixin, View):
    model = None

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        obj = self.model.objects.visible().filter(pk=pk).select_related("author").first()
        if obj is None:
            raise Http404
        obj.removal_date = timezone.now()
        obj.removal_reason = RemovalReason.REMOVED_BY_MODERATOR
        obj.save()
        return redirect(obj)


class BaseEntryRestoreView(StaffRequiredMixin, View):
    model = None

    def post(self, request: HttpRequest, pk: int) -> HttpResponse:
        obj = self.model.objects.filter(pk=pk, removal_date__isnull=False).first()
        if obj is None:
            raise Http404
        obj.removal_date = None
        obj.removal_reason = ""
        obj.save()
        return redirect(obj)


class ConfirmAccountCreationView(CacheControlMixin, BaseConfirmEmailView):
    template_name = "account/account_creation_confirm.html"

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        response = super().get(request, *args, **kwargs)
        if self.object is not None:
            return response
        try:
            email_address_pk = signing.loads(self.kwargs["key"], salt=allauth_settings.SALT)
        except signing.BadSignature:
            return response
        is_account_already_verified = EmailAddress.objects.filter(pk=email_address_pk, verified=True).exists()
        if is_account_already_verified:
            return redirect("forum_index")
        return response


class ConfirmEmailChangeView(CacheControlMixin, BaseConfirmEmailView):
    template_name = "account/email_change_confirm.html"


class AccountCreationEmailSentView(CacheControlMixin, BaseEmailVerificationSentView):
    template_name = "account/account_creation_email_sent.html"


class UserSignupView(CacheControlMixin, BaseSignupView):
    def closed(self) -> HttpResponse:
        return self.render_to_response(self.get_context_data(signup_closed=True))

    def form_valid(self, form) -> HttpResponse:
        try:
            apply_rate_limit(User, User(signup_ip=self.request.META.get("HTTP_X_REAL_IP")))
        except RateLimitError as error:
            form.add_error(None, str(error))
            response = self.form_invalid(form)
            response.status_code = 429
            return response
        return super().form_valid(form)


class UserSettingsView(CacheControlMixin, LoginRequiredMixin, UpdateView):
    model = User
    form_class = SettingsForm
    template_name = "forum/settings.html"

    def get_object(self, queryset=None) -> User:
        return self.request.user

    def form_valid(self, form) -> HttpResponse:
        new_email = form.cleaned_data["email"].lower()
        email_changed = new_email != self.request.user.email.lower()
        response = super().form_valid(form)
        if email_changed:
            EmailAddress.objects.add_new_email(self.request, self.request.user, new_email)

            # Helps ForumAccountAdapter decide what page to show after validating the email: rules or settings
            self.request.session["forum_email_change_pending"] = True

            messages.success(
                self.request,
                f"Confirmation email sent to {new_email}. Click the link in the email to update your email address.",
            )
        else:
            messages.success(self.request, "Settings saved.")
        return response

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["pending_email"] = (
            EmailAddress.objects.filter(user=self.request.user, verified=False).order_by("pk").last()
        )
        context["followed_posts"] = (
            Post.objects.visible().filter(followed_posts__user=self.request.user).order_by("-modification_date")
        )
        return context

    def get_success_url(self) -> str:
        return reverse("forum_settings")


class PasswordChangeView(CacheControlMixin, DjangoPasswordChangeView):
    form_class = PasswordChangeForm
    template_name = "forum/password_change.html"
    success_url = reverse_lazy("forum_password_change")

    def form_valid(self, form) -> HttpResponse:
        messages.success(self.request, "Password changed.")
        return super().form_valid(form)


class AdminSettingsView(CacheControlMixin, AdminRequiredMixin, UpdateView):
    model = ForumAdminSettings
    form_class = AdminSettingsForm
    template_name = "forum/admin_settings.html"

    def get_object(self, queryset=None) -> ForumAdminSettings:
        return ForumAdminSettings.load()

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["moderators"] = list(get_user_model().objects.filter(is_staff=True).order_by("username"))
        return context

    def form_valid(self, form) -> HttpResponse:
        messages.success(self.request, "Admin settings saved.")
        return super().form_valid(form)

    def get_success_url(self) -> str:
        return reverse("forum_admin_settings")


class UserProfileView(CacheControlMixin, LoginRequiredMixin, DetailView):
    model = get_user_model()
    template_name = "forum/userProfile.html"
    slug_field = "username"
    slug_url_kwarg = "username"
    context_object_name = "profile_user"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.object

        posts = user.forum_posts.annotate(
            last_activity_date=Coalesce(Max("replies__creation_date"), F("creation_date")),
            reply_count=Count("replies"),
        ).order_by("-creation_date")
        if self.request.user.is_staff:
            # Staff sees number of reports, removed posts
            posts = annotate_posts_with_report_info(posts)
        else:
            posts = posts.visible()

        replies = user.forum_replies.with_parent_children_author_and_reports().order_by("-creation_date")
        if not self.request.user.is_staff:
            replies = replies.visible()

        context["posts"] = list(posts[: settings.RESULTS_PER_PAGE])
        context["replies"] = replies[: settings.RESULTS_PER_PAGE]
        context["post_count"] = posts.count()
        context["reply_count"] = replies.count()

        if self.request.user.is_staff:
            attach_first_reported_replies(context["posts"])
        if self.request.user.is_superuser:
            context["flair_form"] = UserFlairForm(instance=user)
        return context


class UserFlairUpdateView(AdminRequiredMixin, UpdateView):
    model = get_user_model()
    form_class = UserFlairForm
    slug_field = "username"
    slug_url_kwarg = "username"
    http_method_names = ["post"]

    def form_valid(self, form) -> HttpResponse:
        messages.success(self.request, "Profile updated.")
        return super().form_valid(form)

    def form_invalid(self, form) -> HttpResponse:
        for error in form.errors.values():
            messages.error(self.request, error[0])
        return redirect(self.object)

    def get_success_url(self) -> str:
        return self.object.get_absolute_url()


class UserBanView(StaffRequiredMixin, View):
    def post(self, request: HttpRequest, username: str) -> HttpResponse:
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise Http404
        if not user.can_be_banned_by(request.user):
            return HttpResponseBadRequest()
        remove_posts_and_comments = request.POST.get("remove_posts_and_comments") == "1"
        user.ban(remove_posts_and_comments=remove_posts_and_comments)
        return redirect(user)


class UserUnbanView(StaffRequiredMixin, View):
    def post(self, request: HttpRequest, username: str) -> HttpResponse:
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise Http404
        user.unban()
        return redirect(user)


class UserPromoteView(AdminRequiredMixin, View):
    def post(self, request: HttpRequest, username: str) -> HttpResponse:
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise Http404
        if not user.can_be_promoted_by(request.user):
            return HttpResponseBadRequest()
        user.is_staff = True
        user.save()
        return redirect(user)


class UserDemoteView(AdminRequiredMixin, View):
    def post(self, request: HttpRequest, username: str) -> HttpResponse:
        user = get_user_model().objects.filter(username=username).first()
        if user is None:
            raise Http404
        if not user.can_be_demoted_by(request.user):
            return HttpResponseBadRequest()
        user.is_staff = False
        user.save()
        return redirect(user)


@method_decorator(csrf_exempt, name="dispatch")
class UserTurnOffNotificationsView(CacheControlMixin, View):
    """
    The URL requires an unguessable HMAC hash to prevent one user from
    turning off notifications for another. CSRF-exempt so Gmail's one-click
    unsubscribe (RFC 8058) can POST here; the HMAC token is the auth.
    """

    template_name = "forum/turnOffAllNotifications.html"

    def get_user_from_params(self, params):
        user = get_user_model().objects.filter(username=params["user"]).first()
        if user is None:
            raise KeyError
        if not hmac.compare_digest(get_follow_unfollow_token(user), params["token"]):
            raise KeyError
        return user

    def get(self, request, *args, **kwargs):
        try:
            user = self.get_user_from_params(request.GET)
        except KeyError:
            return HttpResponseBadRequest()
        return render(
            request,
            self.template_name,
            {"token_user": user, "token": request.GET["token"]},
        )

    def post(self, request, *args, **kwargs):
        # Gmail's one-click unsubscribe button makes a POST request with no other params
        is_one_click_unsubscribe = request.POST.get("List-Unsubscribe") == "One-Click"

        # Otherwise, it's the standard one-click unsubscribe link at the bottom of the email
        request_params = request.GET if is_one_click_unsubscribe else request.POST
        try:
            user_to_unsubscribe = self.get_user_from_params(request_params)
        except KeyError:
            return HttpResponseBadRequest()

        user_to_unsubscribe.email_notifications = False
        user_to_unsubscribe.save()

        return render(request, self.template_name, {"token_user": user_to_unsubscribe})
