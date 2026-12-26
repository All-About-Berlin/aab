from allauth.account.models import EmailAddress
from allauth.account.signals import email_confirmed
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.template.loader import render_to_string

from forms.utils import send_email
from forum.models import ForumAdminSettings, Reply
from forum.views import get_cloudflare_ip_country_code, get_list_unsubscribe_headers


@receiver(post_save, sender=Reply)
def bump_post_modification_date(sender, instance, **kwargs):
    instance.post.save()  # Trigger a change on the parent post


@receiver(user_logged_in)
def record_last_login_ip(sender, request, user, **kwargs):
    user.last_login_ip = request.META.get("HTTP_X_REAL_IP")
    user.last_login_ip_location = get_cloudflare_ip_country_code(request)
    user.save(update_fields=["last_login_ip", "last_login_ip_location"])


@receiver(email_confirmed)
def send_launch_mode_thank_you_email(sender, request, email_address: EmailAddress, **kwargs) -> None:
    if not ForumAdminSettings.load().launch_mode:
        return

    # Do not send on email *change* confirmations
    is_signup_confirmation = EmailAddress.objects.filter(user=email_address.user, verified=True).count() == 1
    if not is_signup_confirmation:
        return

    subject = render_to_string("forum/email/launch_thank_you_subject.txt").strip()
    body = render_to_string("forum/email/launch_thank_you_message.html", {"user": email_address.user})
    send_email(
        recipients=[email_address.email],
        subject=subject,
        body=body,
        headers=get_list_unsubscribe_headers(email_address.user),
    )
