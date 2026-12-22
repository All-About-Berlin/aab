from allauth.account.forms import (
    LoginForm as BaseLoginForm,
    ResetPasswordForm as BaseResetPasswordForm,
    ResetPasswordKeyForm as BaseResetPasswordKeyForm,
    SignupForm as BaseSignupForm,
)
from allauth.account.models import EmailAddress
from disposable_email_domains import blocklist
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordChangeForm as BasePasswordChangeForm

from forum.models import ForumAdminSettings, Post, Reply


class StripPlaceholdersMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():  # type: ignore[attr-defined]
            field.widget.attrs.pop("placeholder", None)


class LoginForm(StripPlaceholdersMixin, BaseLoginForm):
    pass


class SignupForm(StripPlaceholdersMixin, BaseSignupForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].help_text = "3 to 20 characters. Only letters, numbers, dots, dashes and underscores."
        self.fields["password2"].help_text = "At least 6 characters, but more is safer."

    def clean_email(self) -> str:
        email = super().clean_email()
        domain = email.rsplit("@", 1)[-1].lower()
        if domain in blocklist:
            raise forms.ValidationError("Do not use a temporary or disposable email addresses.")
        return email


class ResetPasswordForm(StripPlaceholdersMixin, BaseResetPasswordForm):
    pass


class ResetPasswordKeyForm(StripPlaceholdersMixin, BaseResetPasswordKeyForm):
    pass


class PasswordChangeForm(BasePasswordChangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].label = "Current password"
        self.fields["new_password2"].label = "Repeat new password"
        self.fields["new_password2"].help_text = ""


class ReplyForm(forms.ModelForm):
    follow_post = forms.BooleanField(required=False, initial=True)

    class Meta:
        model = Reply
        fields = ["body"]
        labels = {"body": "Message"}
        widgets = {
            "body": forms.Textarea(
                attrs={"rows": 6, "placeholder": "Remember to be kind, be helpful, and stay on topic."}
            )
        }


class PostForm(forms.ModelForm):
    follow_post = forms.BooleanField(required=False, initial=True)

    class Meta:
        model = Post
        fields = ["title", "category", "body"]
        labels = {"body": "Message"}
        widgets = {"body": forms.Textarea(attrs={"placeholder": ""})}


class SettingsForm(forms.ModelForm):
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


class AdminSettingsForm(forms.ModelForm):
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
