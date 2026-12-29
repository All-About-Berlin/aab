from datetime import date, timedelta
from pathlib import Path
import os
import sys

IS_RUNNING_TESTS = len(sys.argv) > 1 and sys.argv[1] == "test"


BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["SECRET_KEY"]

BUTTONDOWN_API_KEY = os.environ.get("BUTTONDOWN_API_KEY")
MAILGUN_API_KEY = os.environ.get("MAILGUN_API_KEY")
DEBUG = bool(int(os.environ.get("DEBUG", "0")))
DEBUG_EMAILS = DEBUG  # Print emails instead of sending them

# When set to a (start_date, end_date) tuple, CustomerNotification emails sent
# on or between those dates use the "Vacation" variant of the template.
SEAMUS_VACATION: tuple | None = (date(2026, 8, 8), date(2026, 8, 18))

RESULTS_PER_PAGE = 20

ssl_domain = os.environ.get("DOMAIN", "localhost")
services_domain = os.environ.get("SERVICES_DOMAIN", "services.localhost")

ALLOWED_HOSTS = [ssl_domain, services_domain]
CSRF_TRUSTED_ORIGINS = [f"https://{ssl_domain}", f"https://{services_domain}"]
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

INSTALLED_APPS = [
    "django.contrib.humanize",
    "management.apps.CustomAdminConfig",  # Replaces django.contrib.admin
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.messages",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "forum.apps.ForumConfig",  # Listed before allauth so forum's templates override allauth's defaults
    "allauth",
    "allauth.account",
    "forms.apps.FormsConfig",
    "insurance.apps.InsuranceConfig",
    "management.apps.ManagementConfig",
    "search.apps.SearchConfig",
]

MEILI_URL = "http://search:7700"
MEILI_MASTER_KEY = SECRET_KEY

MIDDLEWARE = [
    "forum.middleware.SetRealClientIpMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "forum.middleware.LogoutBannedUserMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "allauth.account.middleware.AccountMiddleware",
]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

ACCOUNT_SIGNUP_FIELDS = ["email*", "username*", "password1*", "password2*"]
ACCOUNT_DEFAULT_HTTP_PROTOCOL = "https"
ACCOUNT_EMAIL_VERIFICATION = "mandatory"
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
ACCOUNT_CHANGE_EMAIL = True
ACCOUNT_LOGIN_ON_EMAIL_CONFIRMATION = True
ACCOUNT_CONFIRM_EMAIL_ON_GET = False
ACCOUNT_LOGOUT_ON_GET = True
ACCOUNT_SESSION_REMEMBER = True
ACCOUNT_USERNAME_VALIDATORS = "forum.validators.username_validators"
ACCOUNT_ADAPTER = "forum.adapters.ForumAccountAdapter"
ACCOUNT_FORMS = {
    "login": "forum.forms.LoginForm",
    "signup": "forum.forms.SignupForm",
    "reset_password": "forum.forms.ResetPasswordForm",
    "reset_password_from_key": "forum.forms.ResetPasswordKeyForm",
}
LOGIN_URL = "/forum/login"
LOGIN_REDIRECT_URL = "/forum"
LOGOUT_REDIRECT_URL = "/forum"
ACCOUNT_SIGNUP_REDIRECT_URL = "/forum"
ACCOUNT_EMAIL_CONFIRMATION_AUTHENTICATED_REDIRECT_URL = "/forum"

FORUM_POSTS_PER_USER_PER_DAY = 5
FORUM_POSTS_PER_NEW_USER_PER_HOUR = 1
FORUM_POSTS_PER_NEW_USER_PER_DAY = 2
FORUM_POSTS_PER_IP_PER_DAY = 5
FORUM_REPLIES_PER_USER_PER_DAY = 30
FORUM_REPLIES_PER_IP_PER_DAY = 30
FORUM_REPLIES_PER_NEW_USER_PER_HOUR = 5
FORUM_SIGNUPS_PER_IP_PER_HOUR = 3
FORUM_SIGNUPS_PER_IP_PER_DAY = 5
FORUM_REPORTS_PER_USER_PER_DAY = 10
FORUM_REACTIONS_PER_USER_PER_DAY = 30

MINIMUM_FORM_SUBMISSION_TIME = timedelta(milliseconds=1500)

AUTH_USER_MODEL = "forum.User"

ROOT_URLCONF = "api.urls"
APPEND_SLASH = True


WSGI_APPLICATION = "api.wsgi.application"

DATABASE_BACKUPS_DIR = Path("/var/db-backups")
DATABASE_BACKUPS_COPY_DIR = Path("/var/db-backups-copy") if os.environ.get("DB_BACKUPS_COPY_PATH") else None
DATABASE_PATH = Path("/var/db/api.db")
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATABASE_PATH,
        "OPTIONS": {
            # WAL lets readers run while a writer is active. NORMAL skips the fsync
            # on each commit; it is safe under WAL. The cache holds 20 MB of pages
            # per connection. mmap lets SQLite read 128 MB of the file directly from
            # the OS page cache. MEMORY keeps temp tables in RAM.
            "init_command": (
                "PRAGMA journal_mode = WAL;"
                "PRAGMA synchronous = NORMAL;"
                "PRAGMA cache_size = -20000;"
                "PRAGMA mmap_size = 134217728;"
                "PRAGMA temp_store = MEMORY;"
            ),
        },
    }
}

admin_template_loaders = ["api.template_loaders.AdminOnlyLoader"]
if not DEBUG:
    admin_template_loaders = [("django.template.loaders.cached.Loader", admin_template_loaders)]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "OPTIONS": {
            "loaders": admin_template_loaders,
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
    {
        "BACKEND": "api.jinja2.Jinja2Templates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "environment": "api.jinja2.environment",
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

BASE_URL = f"https://{os.environ.get('DOMAIN', 'localhost')}"
STATIC_ROOT = Path("/var/www/api/staticfiles")
STATIC_URL = "/admin/static/"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "default": {"format": "%(asctime)s %(levelname)s [%(name)s:%(lineno)d] %(message)s"},
    },
    "handlers": {
        "console": {
            "level": "CRITICAL" if IS_RUNNING_TESTS else "INFO",
            "class": "logging.StreamHandler",
            "formatter": "default",
        },
    },
    "loggers": {
        "": {
            "handlers": ["console"],
            "level": "CRITICAL" if IS_RUNNING_TESTS else "INFO",
            "propagate": True,
        },
        "django.request": {
            "level": "ERROR",
        },
        "gunicorn": {
            "handlers": ["console"],
            "level": "INFO",
            "propagate": True,
        },
    },
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": "/var/cache/forum",
        "TIMEOUT": 60 * 60 * 24 * 7,
    },
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "rest_framework.authentication.BasicAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "forms.views.exception_handler",
    "DEFAULT_PAGINATION_CLASS": "api.pagination.PageNumberPagination",
    "PAGE_SIZE": RESULTS_PER_PAGE,
}

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Europe/Berlin"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
