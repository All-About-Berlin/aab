from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from forum.models import User


@admin.register(User)
class ForumUserAdmin(UserAdmin):
    list_display = UserAdmin.list_display + ("date_joined", "last_login")
    ordering = ("-date_joined",)
