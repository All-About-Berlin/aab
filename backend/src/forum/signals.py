from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver

from forum.models import Reply


@receiver(post_save, sender=Reply)
def bump_post_modification_date(sender, instance, **kwargs):
    instance.post.save()  # Trigger a change on the parent post


@receiver(user_logged_in)
def record_last_login_ip(sender, request, user, **kwargs):
    user.last_login_ip = request.META.get("HTTP_X_REAL_IP")
    user.save(update_fields=["last_login_ip"])
