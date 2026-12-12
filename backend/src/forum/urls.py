from allauth.account import views as allauth_views
from django.urls import path, re_path
from django.views.decorators.cache import cache_page

from forum import views


urlpatterns = [
    path("forum", views.IndexView.as_view(), name="forum_index"),
    path("forum/page-<int:page>", views.IndexView.as_view(), name="forum_index_page"),
    path("forum/feed.rss", cache_page(60 * 5)(views.IndexRssFeed()), name="forum_feed"),
    path("forum/signup/welcome", views.UserSignupWelcomeView.as_view(), name="forum_signup_welcome"),
    path("forum/rules", views.RulesView.as_view(), name="forum_rules"),
    path("forum/login", allauth_views.login, name="account_login"),
    path("forum/logout", allauth_views.logout, name="account_logout"),
    path("forum/signup", views.UserSignupView.as_view(), name="account_signup"),
    path("forum/confirm-email", allauth_views.email_verification_sent, name="account_email_verification_sent"),
    path("forum/confirm-email/<key>", allauth_views.confirm_email, name="account_confirm_email"),
    path("forum/password/reset", allauth_views.password_reset, name="account_reset_password"),
    path("forum/password/reset/done", allauth_views.password_reset_done, name="account_reset_password_done"),
    re_path(
        r"^forum/password/reset/key/(?P<uidb36>[0-9A-Za-z]+)-(?P<key>.+)$",
        allauth_views.password_reset_from_key,
        name="account_reset_password_from_key",
    ),
    path(
        "forum/password/reset/key/done",
        allauth_views.password_reset_from_key_done,
        name="account_reset_password_from_key_done",
    ),
    path("forum/users/<str:username>", views.UserProfileView.as_view(), name="forum_user"),
    path("forum/users/<str:username>/ban", views.BanUserView.as_view(), name="forum_ban_user"),
    path("forum/users/<str:username>/unban", views.UnbanUserView.as_view(), name="forum_unban_user"),
    path("forum/new", views.NewPostView.as_view(), name="forum_new_post"),
    path("forum/settings", views.UserSettingsView.as_view(), name="forum_settings"),
    path("forum/notifications/off", views.TurnOffNotificationsView.as_view(), name="forum_turn_off_notifications"),
    path(
        "forum/<int:pk>/unfollow",
        views.UnfollowPostView.as_view(),
        name="forum_unfollow_post",
    ),
    path("forum/<int:pk>", views.PostView.as_view(), name="forum_post"),
    path("forum/<int:pk>/page-<int:page>", views.PostView.as_view(), name="forum_post_page"),
    path("forum/<int:pk>/follow", views.FollowToggleView.as_view(), name="forum_follow_toggle"),
    path("forum/<int:pk>/lock", views.LockPostView.as_view(), name="forum_lock_post"),
    path("forum/<int:pk>/report", views.ReportPostView.as_view(), name="forum_report_post"),
    path(
        "forum/<int:pk>/reports/dismiss",
        views.DismissReportedPostView.as_view(),
        name="forum_dismiss_reported_post",
    ),
    path("forum/replies/<int:pk>/report", views.ReportReplyView.as_view(), name="forum_report_reply"),
    path(
        "forum/replies/<int:pk>/reports/dismiss",
        views.DismissReportedReplyView.as_view(),
        name="forum_dismiss_reported_reply",
    ),
    path(
        "forum/replies/<int:pk>/delete",
        views.DeleteReplyView.as_view(ban_author=False),
        name="forum_delete_reply",
    ),
    path(
        "forum/replies/<int:pk>/restore",
        views.RestoreDeletedReplyView.as_view(),
        name="forum_restore_reply",
    ),
    path(
        "forum/replies/<int:pk>/delete-and-ban",
        views.DeleteReplyView.as_view(ban_author=True),
        name="forum_delete_reply_and_ban_user",
    ),
]
