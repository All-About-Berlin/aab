import time
from datetime import timedelta

from allauth.account import app_settings as allauth_account_settings
from allauth.account.forms import (
    LoginForm as BaseLoginForm,
    ResetPasswordForm as BaseResetPasswordForm,
    ResetPasswordKeyForm as BaseResetPasswordKeyForm,
    SignupForm as BaseSignupForm,
)
from allauth.account.models import EmailAddress
from disposable_email_domains import blocklist
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm as BasePasswordChangeForm
from django.core import signing
from django.forms.utils import ErrorDict

from forum.models import (
    BODY_MAX_LENGTH,
    BODY_MIN_LENGTH,
    TITLE_MAX_LENGTH,
    TITLE_MIN_LENGTH,
    ForumAdminSettings,
    Post,
    Reply,
)
from forum.validators import USERNAME_MAX_LENGTH, USERNAME_MIN_LENGTH, USERNAME_REGEX


class StripPlaceholdersMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():  # type: ignore[attr-defined]
            field.widget.attrs.pop("placeholder", None)


class MinimumSubmissionTimeMixin:
    """
    Rejects forms that are submitted too fast
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if settings.MINIMUM_FORM_SUBMISSION_TIME is None:
            return
        self.fields["form_rendered_at"] = forms.CharField(  # type: ignore[attr-defined]
            widget=forms.HiddenInput(),
            required=False,
            initial=signing.dumps(time.time()),
        )

    def full_clean(self) -> None:
        # Check submission time early, because some forms have really slow clean()
        # methods (e.g. because of password hashing)

        if (
            self.is_bound  # type: ignore[attr-defined]
            and settings.MINIMUM_FORM_SUBMISSION_TIME is not None
            and self.was_submitted_too_fast()
        ):
            self._errors = ErrorDict(renderer=self.renderer)  # type: ignore[attr-defined]
            self.cleaned_data = {}

            # Deliberately vague errors. Don't tell bots how to get past this test
            self.add_error(None, "An error occured. Please try again.")
            return
        super().full_clean()  # type: ignore[misc]

    def was_submitted_too_fast(self) -> bool:
        token = self.data.get("form_rendered_at", "")  # type: ignore[attr-defined]
        try:
            rendered_at = signing.loads(token)
        except signing.BadSignature:
            return True
        return timedelta(seconds=time.time() - rendered_at) < settings.MINIMUM_FORM_SUBMISSION_TIME


class LoginForm(MinimumSubmissionTimeMixin, StripPlaceholdersMixin, BaseLoginForm):
    pass


class SignupForm(MinimumSubmissionTimeMixin, StripPlaceholdersMixin, BaseSignupForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        password_min_length = allauth_account_settings.PASSWORD_MIN_LENGTH
        self.fields["username"].widget.attrs.update(
            {"minlength": USERNAME_MIN_LENGTH, "maxlength": USERNAME_MAX_LENGTH, "pattern": USERNAME_REGEX},
        )
        self.fields["password1"].widget.attrs["minlength"] = password_min_length
        self.fields["password2"].widget.attrs["minlength"] = password_min_length
        self.fields["username"].help_text = (
            f"{USERNAME_MIN_LENGTH} to {USERNAME_MAX_LENGTH} characters. "
            "Only letters, numbers, dots, dashes and underscores."
        )
        self.fields["password2"].help_text = f"At least {password_min_length} characters, but more is safer."

    def clean_email(self) -> str:
        email = super().clean_email()
        domain = email.rsplit("@", 1)[-1].lower()
        if domain in blocklist:
            raise forms.ValidationError("Do not use a temporary or disposable email addresses.")
        return email


class ResetPasswordForm(MinimumSubmissionTimeMixin, StripPlaceholdersMixin, BaseResetPasswordForm):
    pass


class ResetPasswordKeyForm(MinimumSubmissionTimeMixin, StripPlaceholdersMixin, BaseResetPasswordKeyForm):
    pass


class PasswordChangeForm(MinimumSubmissionTimeMixin, BasePasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Current password"
        self.fields["new_password2"].label = "Repeat new password"
        self.fields["new_password2"].help_text = ""


BODY_WIDGET_ATTRS = {"minlength": BODY_MIN_LENGTH, "maxlength": BODY_MAX_LENGTH}


class ReplyForm(MinimumSubmissionTimeMixin, forms.ModelForm):
    follow_post = forms.BooleanField(required=False, initial=True)

    class Meta:
        model = Reply
        fields = ["body", "parent_reply"]
        labels = {"body": "Message"}
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 6, "placeholder": "Be kind, be helpful, and stay on topic.", **BODY_WIDGET_ATTRS},
            ),
            "parent_reply": forms.HiddenInput(),
        }


class PostForm(MinimumSubmissionTimeMixin, forms.ModelForm):
    follow_post = forms.BooleanField(required=False, initial=True)

    class Meta:
        model = Post
        fields = ["title", "category", "body"]
        labels = {"body": "Message"}
        widgets = {"body": forms.Textarea(attrs={"placeholder": "", **BODY_WIDGET_ATTRS})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs.update({"minlength": TITLE_MIN_LENGTH, "maxlength": TITLE_MAX_LENGTH})
        self.fields["category"].choices = sorted(self.fields["category"].choices, key=lambda choice: str(choice[1]))


class SettingsForm(MinimumSubmissionTimeMixin, forms.ModelForm):
    email = forms.EmailField(required=True)

    class Meta:
        model = get_user_model()
        fields = ["email_notifications"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        pending = EmailAddress.objects.filter(user=self.instance, verified=False).order_by("pk").last()
        self.fields["email"].initial = pending.email if pending else self.instance.email

    def clean_email(self) -> str:
        email = self.cleaned_data["email"].lower()
        if email == self.instance.email.lower():
            return email
        if EmailAddress.objects.filter(email__iexact=email, verified=True).exclude(user=self.instance).exists():
            raise forms.ValidationError("This email is already in use.")
        return email


class UserFlairForm(MinimumSubmissionTimeMixin, forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ["full_name", "flair", "flair_url", "description"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class AdminSettingsForm(MinimumSubmissionTimeMixin, forms.ModelForm):
    class Meta:
        model = ForumAdminSettings
        fields = [
            "launch_mode",
            "disable_signup",
            "disable_posting",
            "disable_replying",
            "readonly_new_users",
            "disable_email_digests",
        ]
        labels = {
            "launch_mode": "Enable launch mode",
            "disable_signup": "Disable account creation",
            "disable_posting": "Disable posting for everyone",
            "disable_replying": "Disable replying for everyone",
            "readonly_new_users": "Disable posting and replying for accounts under a day old",
            "disable_email_digests": "Only send email digests to moderators",
        }
