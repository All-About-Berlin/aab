from allauth.account import views as allauth_views
from django.urls import path, re_path
from django.views.generic import RedirectView

from forum import views
from forum.models import Post, Reply


urlpatterns = [
    path("forum", views.IndexView.as_view(), name="forum_index"),
    path("forum/page-1", RedirectView.as_view(pattern_name="forum_index", permanent=True, query_string=True)),
    path("forum/page-<int:page>", views.IndexView.as_view(), name="forum_index_page"),
    path("forum/feed.rss", views.IndexRssView.as_view(), name="forum_feed"),
    path("forum/rules", views.RulesView.as_view(), name="forum_rules"),
    path("forum/sitemap.xml", views.SitemapView.as_view(), name="forum_sitemap"),
    path("forum/login", allauth_views.login, name="account_login"),
    path("forum/logout", allauth_views.logout, name="account_logout"),
    path("forum/signup", views.UserSignupView.as_view(), name="account_signup"),
    path(
        "forum/confirm-email",
        views.AccountCreationEmailSentView.as_view(),
        name="account_email_verification_sent",
    ),
    path("forum/verify-account/<key>", views.ConfirmAccountCreationView.as_view(), name="verify_account"),
    path(
        "forum/confirm-email-change/<key>",
        views.ConfirmEmailChangeView.as_view(),
        name="account_confirm_email_change",
    ),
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
    path("forum/users/<str:username>/ban", views.UserBanView.as_view(), name="forum_ban_user"),
    path("forum/users/<str:username>/unban", views.UserUnbanView.as_view(), name="forum_unban_user"),
    path("forum/users/<str:username>/promote", views.UserPromoteView.as_view(), name="forum_promote_user"),
    path("forum/users/<str:username>/demote", views.UserDemoteView.as_view(), name="forum_demote_user"),
    path("forum/users/<str:username>/flair", views.UserFlairUpdateView.as_view(), name="forum_edit_user_flair"),
    path("forum/new", views.PostCreateView.as_view(), name="forum_new_post"),
    path("forum/settings", views.UserSettingsView.as_view(), name="forum_settings"),
    path("forum/settings/password", views.PasswordChangeView.as_view(), name="forum_password_change"),
    path("forum/settings/admin", views.AdminSettingsView.as_view(), name="forum_admin_settings"),
    path("forum/notifications/off", views.UserTurnOffNotificationsView.as_view(), name="forum_turn_off_notifications"),
    path(
        "forum/<int:pk>/unfollow",
        views.PostUnfollowView.as_view(),
        name="forum_unfollow_post",
    ),
    path("forum/<int:pk>", views.PostView.as_view(), name="forum_post"),
    path("forum/<int:pk>/page-<int:page>", views.PostView.as_view(), name="forum_post_page"),
    path(
        "forum/<int:pk>/reply-<int:reply_pk>",
        views.ReplyPermalinkView.as_view(),
        name="forum_reply_permalink",
    ),
    path("forum/<int:pk>/follow", views.PostFollowToggleView.as_view(), name="forum_follow_toggle"),
    path("forum/<int:pk>/lock", views.PostLockView.as_view(), name="forum_lock_post"),
    path("forum/<int:pk>/report", views.PostReportView.as_view(), name="forum_report_post"),
    path("forum/<int:pk>/react", views.PostReactionView.as_view(), name="forum_react_post"),
    path(
        "forum/<int:pk>/reports/dismiss",
        views.PostDismissReportView.as_view(),
        name="forum_dismiss_reported_post",
    ),
    path(
        "forum/<int:pk>/remove",
        views.BaseEntryRemoveView.as_view(model=Post),
        name="forum_remove_post",
    ),
    path(
        "forum/<int:pk>/restore",
        views.BaseEntryRestoreView.as_view(model=Post),
        name="forum_restore_post",
    ),
    path("forum/replies/<int:pk>/report", views.ReplyReportView.as_view(), name="forum_report_reply"),
    path("forum/replies/<int:pk>/react", views.ReplyReactionView.as_view(), name="forum_react_reply"),
    path(
        "forum/replies/<int:pk>/reports/dismiss",
        views.ReplyDismissReportView.as_view(),
        name="forum_dismiss_reported_reply",
    ),
    path(
        "forum/replies/<int:pk>/remove",
        views.BaseEntryRemoveView.as_view(model=Reply),
        name="forum_remove_reply",
    ),
    path(
        "forum/replies/<int:pk>/restore",
        views.BaseEntryRestoreView.as_view(model=Reply),
        name="forum_restore_reply",
    ),
]
