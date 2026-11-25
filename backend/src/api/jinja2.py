"""Jinja2 environment for the Django Jinja2 template backend.

Sets StrictUndefined so template bugs raise instead of silently rendering as
empty strings, and registers the filters and globals the templates need.
"""

import re
from urllib.parse import urlparse
from xml.etree.ElementTree import Element

import markdown
import nh3
from django.conf import settings
from django.contrib.humanize.templatetags import humanize
from django.contrib.staticfiles.storage import staticfiles_storage
from django.template import defaultfilters
from django.template.backends.jinja2 import Jinja2
from django.urls import reverse
from django.utils import timezone
from django.utils.safestring import mark_safe
from jinja2 import ChoiceLoader, Environment, FileSystemLoader, PrefixLoader, StrictUndefined
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor

from forum.models import MENTION_REGEX


class Jinja2Templates(Jinja2):
    """Look for templates in each app's `templates/` directory (Django's convention)."""

    app_dirname = "templates"


SAFE_MARKDOWN_TAGS = {
    "a",
    "blockquote",
    "br",
    "code",
    "em",
    # "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "hr",
    "img",
    "li",
    "ol",
    "p",
    "pre",
    "strong",
    "ul",
    "table",
    "th",
    "tr",
    "td",
}
SAFE_MARKDOWN_ATTRIBUTES = {"a": {"href", "rel"}, "img": {"alt", "src"}}


class MentionProcessor(InlineProcessor):
    """
    Highlights username mentions
    """

    def __init__(self, pattern: str, usernames: frozenset[str]):
        super().__init__(pattern)
        self.usernames = usernames

    def handleMatch(self, m: re.Match, data: str) -> tuple[Element | None, int | None, int | None]:
        username = m.group(1)
        if username not in self.usernames:
            return None, None, None
        element = Element("a")
        element.set("href", reverse("forum_user", args=[username]))
        element.text = f"@{username}"
        return element, m.start(0), m.end(0)


class MentionHighlightingExtension(Extension):
    def __init__(self, usernames_to_highlight: frozenset[str]):
        super().__init__()
        self.usernames_to_highlight = usernames_to_highlight

    def extendMarkdown(self, md: markdown.Markdown) -> None:
        md.inlinePatterns.register(MentionProcessor(MENTION_REGEX, self.usernames_to_highlight), "forum_mention", 70)


def is_external_href(href: str) -> bool:
    parsed = urlparse(href)
    if not parsed.scheme or not parsed.netloc:
        return False
    return parsed.hostname not in settings.ALLOWED_HOSTS


def add_external_link_rel(html: str) -> str:
    def replace(match):
        attrs = match.group(1)
        if "rel=" in attrs:
            return match.group(0)
        href_match = re.search(r'href="([^"]*)"', attrs)
        if not href_match or not is_external_href(href_match.group(1)):
            return match.group(0)
        return f'<a{attrs} rel="nofollow ugc noopener">'

    return re.sub(r"<a\b([^>]*)>", replace, html)


def safe_markdown(value: str, usernames_to_highlight: frozenset[str]) -> str:
    if not value:
        return mark_safe("")

    html = markdown.markdown(
        value,
        extensions=[
            "fenced_code",
            "nl2br",
            "sane_lists",
            "tables",
            MentionHighlightingExtension(usernames_to_highlight=usernames_to_highlight),
        ],
    )
    cleaned = nh3.clean(
        html,
        tags=SAFE_MARKDOWN_TAGS,
        attributes=SAFE_MARKDOWN_ATTRIBUTES,
        link_rel=None,
    )
    return mark_safe(add_external_link_rel(cleaned))


def short_datetime(value):
    """Time if today, drop year if this year, otherwise full date."""
    if value is None:
        return ""
    local = timezone.localtime(value)
    today = timezone.localdate()
    if local.date() == today:
        return local.strftime("%b %-d, %H:%M")
    if local.year == today.year:
        return local.strftime("%b %-d")
    return local.strftime("%b %-d, %Y")


def url(name, *args, **kwargs):
    """Wraps `reverse` so templates can call `url('name', arg1, arg2)` positionally."""
    return reverse(name, args=args, kwargs=kwargs)


STYLE_BLOCK_RE = re.compile(r"(<style[^>]*>)(.*?)(</style>)", re.DOTALL)


class FrontendLayoutLoader(FileSystemLoader):
    """Loads the Ursus-generated forum layout, wrapping its inline CSS in
    `{% raw %}` so `{#…}` selectors aren't parsed as Jinja2 comments."""

    def get_source(self, environment, template):
        source, filename, uptodate = super().get_source(environment, template)
        source = STYLE_BLOCK_RE.sub(r"\1{% raw %}\2{% endraw %}\3", source)
        return source, filename, uptodate


def environment(**options):
    options["undefined"] = StrictUndefined
    # `forum/layout.html` lives in Ursus output; scope the loader so unrelated
    # files there (404.html, about.html, etc.) can't be picked up as templates.
    app_loader = options.pop("loader")
    frontend_loader = PrefixLoader({"forum": FrontendLayoutLoader("/var/frontend-output/forum")})
    options["loader"] = ChoiceLoader([app_loader, frontend_loader])
    env = Environment(**options)
    env.globals.update(
        {
            "url": url,
            "static": staticfiles_storage.url,
            "SITE_URL": settings.BASE_URL,
        }
    )
    env.filters.update(
        {
            "safe_markdown": safe_markdown,
            "short_datetime": short_datetime,
            "date": defaultfilters.date,
            "pluralize": defaultfilters.pluralize,
            "timesince": defaultfilters.timesince_filter,
            "linebreaks": defaultfilters.linebreaks_filter,
            "linebreaksbr": defaultfilters.linebreaksbr,
            "escapejs": defaultfilters.escapejs_filter,
            "default": defaultfilters.default,
            "default_if_none": defaultfilters.default_if_none,
            "yesno": defaultfilters.yesno,
            "add": defaultfilters.add,
            "intcomma": humanize.intcomma,
        }
    )
    return env
