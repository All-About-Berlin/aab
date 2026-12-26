from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress, EmailConfirmation
from django.contrib import messages
from django.http import HttpRequest
from django.shortcuts import redirect
from django.template.loader import render_to_string
from django.urls import reverse

from forms.utils import send_email
from forum.models import ForumAdminSettings
from forum.views import get_cloudflare_ip_country_code


class ForumAccountAdapter(DefaultAccountAdapter):
    def is_open_for_signup(self, request: HttpRequest) -> bool:
        return not ForumAdminSettings.load().disable_signup

    def save_user(self, request, user, form, commit=True):
        user.signup_ip = request.META.get("HTTP_X_REAL_IP")
        user.signup_ip_location = get_cloudflare_ip_country_code(request)
        return super().save_user(request, user, form, commit=commit)

    def get_email_confirmation_url(self, request: HttpRequest, emailconfirmation: EmailConfirmation) -> str:
        """
        Applies to both verifying a new account email, and verifying an email change
        """
        email_address = emailconfirmation.email_address
        is_email_change = (
            EmailAddress.objects.filter(user=email_address.user, verified=True).exclude(pk=email_address.pk).exists()
        )
        url_name = "account_confirm_email_change" if is_email_change else "verify_account"
        return request.build_absolute_uri(reverse(url_name, args=[emailconfirmation.key]))

    def send_mail(self, template_prefix, email, context):
        subject = render_to_string(f"{template_prefix}_subject.txt", context).strip()
        body = render_to_string(f"{template_prefix}_message.html", context)
        send_email(recipients=[email], subject=subject, body=body, allow_tracking=False)

    def send_account_already_exists_mail(self, email: str) -> None:
        return

    def get_email_verification_redirect_url(self, email_address: EmailAddress) -> str:
        if self.request.session.pop("forum_email_change_pending", False):
            return "/forum/settings"
        return super().get_email_verification_redirect_url(email_address)

    def respond_user_inactive(self, request, user):
        messages.error(request, "This account has been banned.")
        return redirect("account_login")

    def add_message(self, request, level, message_template, message_context=None, extra_tags=""):
        suppressed_messages = {
            "account/messages/logged_in.txt",
            "account/messages/logged_out.txt",
        }
        if message_template in suppressed_messages:
            return
        super().add_message(request, level, message_template, message_context, extra_tags)
