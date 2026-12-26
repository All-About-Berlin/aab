from typing import Callable

from django.contrib.auth import logout
from django.http import HttpRequest, HttpResponse


class LogoutBannedUserMiddleware:
    """
    Log out banned users when they try to use the website
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not request.user.is_active:
            logout(request)
        return self.get_response(request)


class SetRealClientIpMiddleware:
    """
    Copy X-Real-IP to REMOTE_ADDR so allauth rate limits have the correct IP
    """

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        x_real_ip = request.META.get("HTTP_X_REAL_IP")
        if x_real_ip:
            request.META["REMOTE_ADDR"] = x_real_ip
        return self.get_response(request)
