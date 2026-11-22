from allauth.account.adapter import DefaultAccountAdapter
from allauth.account.models import EmailAddress
from django.template.loader import render_to_string

from forms.utils import send_email


class ForumAccountAdapter(DefaultAccountAdapter):
    def send_mail(self, template_prefix, email, context):
        subject = render_to_string(f"{template_prefix}_subject.txt", context).strip()
        body = render_to_string(f"{template_prefix}_message.html", context)
        send_email(recipients=[email], subject=subject, body=body)

    def get_email_verification_redirect_url(self, email_address: EmailAddress) -> str:
        if self.request.session.pop("forum_email_change_pending", False):
            return "/forum/settings"
        return super().get_email_verification_redirect_url(email_address)
