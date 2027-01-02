import re
from pathlib import Path
from urllib.parse import urlparse
from xml.etree.ElementTree import Element

import markdown
import nh3
from dateutil.relativedelta import relativedelta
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
from markdown.treeprocessors import Treeprocessor

FRONTEND_OUTPUT_DIR = Path("/var/frontend-output")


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
SAFE_MARKDOWN_ATTRIBUTES = {"a": {"href", "rel"}}


def is_external_url(href: str) -> bool:
    parsed = urlparse(href)
    if not parsed.scheme or not parsed.netloc:
        return False
    return parsed.hostname not in settings.ALLOWED_HOSTS


def load_glossary_terms(tsv_path: Path) -> dict[str, str]:
    """Read the TSV file mapping German glossary terms to their URLs."""
    lines = tsv_path.read_text().splitlines()
    return dict(line.split("\t", 1) for line in lines if line.strip())


class LinkProcessor(Treeprocessor):
    """
    Makes external links nofollow.

    Adds domain to domainless absolute URLs.
    """

    def run(self, root):
        for el in root.iter("a"):
            href = el.get("href", "")
            if href.startswith("/"):
                el.set("href", settings.BASE_URL + href)
            if is_external_url(href):
                el.set("rel", "nofollow ugc noopener")


class LinkExtension(Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(LinkProcessor(md), "links", 15)


class GlossaryLinksProcessor(Treeprocessor):
    """
    Replaces the first mention of each glossary term with a link to the glossary
    page.
    """

    IGNORED_TAGS = {"a", "code", "pre"}

    def run(self, root: Element) -> None:
        terms_to_urls = load_glossary_terms(FRONTEND_OUTPUT_DIR / "glossary-terms.tsv")
        terms_sorted_by_length = sorted(terms_to_urls.keys(), key=len, reverse=True)
        all_terms_regex = re.compile(r"\b(" + "|".join(re.escape(term) for term in terms_sorted_by_length) + r")\b")

        # Only wrap the first occurrence of a term in a link
        already_linked_terms: set[str] = set()

        def highlight_glossary_terms_in_fragment(text: str) -> tuple[str, list[Element]]:
            """
            Replaces glossary terms in a plaintext fragment with glossary links.

            Returns the text before the first occurrence, then a list of <a> tags.
            The text between <a> tags is in the <a> tags' .tail attribute. ElementTree
            is weird like that.
            """
            a_tags: list[Element] = []
            text_before_first_link = text
            previous_match_end = 0
            for term_match in all_terms_regex.finditer(text):
                term = term_match.group()
                if term in already_linked_terms:
                    continue
                already_linked_terms.add(term)

                if a_tags:
                    a_tags[-1].tail = text[previous_match_end : term_match.start()]
                else:
                    text_before_first_link = text[: term_match.start()]

                a_tag = Element("a", {"href": terms_to_urls[term]})
                a_tag.text = term
                a_tags.append(a_tag)
                previous_match_end = term_match.end()
            if a_tags:
                a_tags[-1].tail = text[previous_match_end:]
            return text_before_first_link, a_tags

        def highlight_glossary_terms(element: Element) -> None:
            if element.tag in self.IGNORED_TAGS:
                return

            if element.text:
                element.text, a_tags = highlight_glossary_terms_in_fragment(element.text)
                for position, a_tag in enumerate(a_tags):
                    element.insert(position, a_tag)

            for child in list(element):
                highlight_glossary_terms(child)
                if child.tail:
                    child.tail, a_tags = highlight_glossary_terms_in_fragment(child.tail)
                    child_position = list(element).index(child)
                    for offset, a_tag in enumerate(a_tags):
                        element.insert(child_position + 1 + offset, a_tag)

        highlight_glossary_terms(root)


class GlossaryLinksExtension(Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(GlossaryLinksProcessor(md), "glossary_links", 20)


def make_safe_markdown():
    """
    Reuse the Markdown instance between safe_markdown calls to save on initialization cost.
    """
    markdown_instance = markdown.Markdown(
        extensions=[
            "fenced_code",
            "nl2br",
            "sane_lists",
            "tables",
            LinkExtension(),
            GlossaryLinksExtension(),
        ],
    )

    def safe_markdown(value: str) -> str:
        if not value:
            return mark_safe("")

        markdown_instance.reset()
        html = markdown_instance.convert(value)
        cleaned = nh3.clean(
            html,
            tags=SAFE_MARKDOWN_TAGS,
            attributes=SAFE_MARKDOWN_ATTRIBUTES,
            link_rel=None,
        )
        return mark_safe(cleaned)

    return safe_markdown


def short_datetime(value, show_time=False):
    """Shows the time for today's dates when `show_time` is set, otherwise the date.
    The year is dropped for dates within the past 9 months."""
    if value is None:
        return ""
    local = timezone.localtime(value)
    today = timezone.localdate()
    if show_time and local.date() == today:
        return local.strftime("%H:%M")
    if local.date() >= today - relativedelta(months=9):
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
    frontend_loader = PrefixLoader({"forum": FrontendLayoutLoader(str(FRONTEND_OUTPUT_DIR / "forum"))})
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
            "safe_markdown": make_safe_markdown(),  # Reuses Markdown instance across safe_markdown calls
            "short_datetime": short_datetime,
            "date": defaultfilters.date,
            "pluralize": defaultfilters.pluralize,
            "timesince": defaultfilters.timesince_filter,
            "linebreaks": defaultfilters.linebreaks_filter,
            "linebreaksbr": defaultfilters.linebreaksbr,
            "escapejs": defaultfilters.escapejs_filter,
            "default_if_none": defaultfilters.default_if_none,
            "yesno": defaultfilters.yesno,
            "add": defaultfilters.add,
            "intcomma": humanize.intcomma,
        }
    )
    return env
