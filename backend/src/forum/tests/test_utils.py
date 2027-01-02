import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from api.jinja2 import make_safe_markdown
from forum.management.commands.send_forum_email_digests import get_digest_email_subject


@override_settings(
    ALLOWED_HOSTS=["allaboutberlin.com", "services.allaboutberlin.com"],
    BASE_URL="https://allaboutberlin.com",
)
class SafeMarkdownTests(SimpleTestCase):
    cases = [
        ("", ""),
        ("Paragraph one.\n\nParagraph two.", "<p>Paragraph one.</p>\n<p>Paragraph two.</p>"),
        (
            "**bold**, *italic*, `code`",
            "<p><strong>bold</strong>, <em>italic</em>, <code>code</code></p>",
        ),
        ("- one\n- two", "<ul>\n<li>one</li>\n<li>two</li>\n</ul>"),
        ("1. first\n2. second", "<ol>\n<li>first</li>\n<li>second</li>\n</ol>"),
        ("> quoted line", "<blockquote>\n<p>quoted line</p>\n</blockquote>"),
        ("```\nline one\nline two\n```", "<pre><code>line one\nline two\n</code></pre>"),
        ("![caption](/images/foo.png)", "<p></p>"),
        (
            "[external](https://example.com/page)",
            '<p><a href="https://example.com/page" rel="nofollow ugc noopener">external</a></p>',
        ),
        (
            "[guide](/guides/foo)",
            '<p><a href="https://allaboutberlin.com/guides/foo">guide</a></p>',
        ),
        (
            "[home](https://allaboutberlin.com/guides/foo)",
            '<p><a href="https://allaboutberlin.com/guides/foo">home</a></p>',
        ),
        (
            "[services](https://services.allaboutberlin.com/x)",
            '<p><a href="https://services.allaboutberlin.com/x">services</a></p>',
        ),
        ("hello <script>alert(1)</script> world", "<p>hello  world</p>"),
        (
            '<a href="https://example.com" onclick="steal()">x</a>',
            '<p><a href="https://example.com">x</a></p>',
        ),
        ('<iframe src="https://evil.example.com"></iframe>', ""),
        ("[click](javascript:alert(1))", "<p><a>click</a></p>"),
    ]

    def setUp(self):
        self.safe_markdown = make_safe_markdown()

    def test_safe_markdown(self):
        for markdown, expected in self.cases:
            with self.subTest(markdown=markdown):
                self.assertEqual(self.safe_markdown(markdown), expected)


@override_settings(
    ALLOWED_HOSTS=["allaboutberlin.com"],
    BASE_URL="https://allaboutberlin.com",
)
class GlossaryHighlightingTests(SimpleTestCase):
    def setUp(self):
        frontend_output_dir = tempfile.TemporaryDirectory()
        self.addCleanup(frontend_output_dir.cleanup)
        Path(frontend_output_dir.name, "glossary-terms.tsv").write_text(
            "Mehrweg\thttps://allaboutberlin.com/glossary/Mehrweg\n"
            "ALG I\thttps://allaboutberlin.com/glossary/ALG-I\n"
            "ALG II\thttps://allaboutberlin.com/glossary/ALG-II\n"
            "Pfändungsschutzkonto\thttps://allaboutberlin.com/glossary/Pfandungsschutzkonto\n"
            "Au pair Visum\thttps://allaboutberlin.com/glossary/Au-pair-visa\n"
            "Aktivierungs- und Vermittlungsgutschein\thttps://allaboutberlin.com/glossary/AVGS\n"
        )
        patcher = patch("api.jinja2.FRONTEND_OUTPUT_DIR", Path(frontend_output_dir.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.safe_markdown = make_safe_markdown()

    def test_only_first_occurrence_is_linked(self):
        self.assertEqual(
            self.safe_markdown("Mehrweg is great. Mehrweg is nice."),
            '<p><a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> is great. Mehrweg is nice.</p>',
        )

    def test_term_inside_anchor_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("See [the **Mehrweg** guide](https://allaboutberlin.com/guide). Mehrweg bottles."),
            '<p>See <a href="https://allaboutberlin.com/guide">the <strong>Mehrweg</strong> guide</a>.'
            ' <a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> bottles.</p>',
        )

    def test_term_in_markdown_url_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("See [this page](https://example.com/Mehrweg). Mehrweg bottles."),
            '<p>See <a href="https://example.com/Mehrweg" rel="nofollow ugc noopener">this page</a>.'
            ' <a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> bottles.</p>',
        )

    def test_term_in_autolink_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("See <https://example.com/Mehrweg>. Mehrweg bottles."),
            '<p>See <a href="https://example.com/Mehrweg" rel="nofollow ugc noopener">https://example.com/Mehrweg</a>.'
            ' <a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> bottles.</p>',
        )

    def test_term_in_image_is_ignored(self):
        self.assertEqual(
            self.safe_markdown('![Mehrweg alt](https://example.com/Mehrweg-src "Mehrweg title") and Mehrweg after.'),
            '<p> and <a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> after.</p>',
        )

    def test_term_as_part_of_longer_word_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("Mehrwegs are common in Germany."),
            "<p>Mehrwegs are common in Germany.</p>",
        )

    def test_term_at_start_of_string_is_linked(self):
        self.assertEqual(
            self.safe_markdown("Mehrweg bottles are common."),
            '<p><a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> bottles are common.</p>',
        )

    def test_term_in_bold_inside_nested_list(self):
        self.assertEqual(
            self.safe_markdown("- outer item\n    - **Mehrweg** inner item"),
            "<ul>\n<li>outer item<ul>\n"
            '<li><strong><a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a></strong> inner item</li>\n'
            "</ul>\n</li>\n</ul>",
        )

    def test_term_inside_code_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("Use `Mehrweg` bottles. Mehrweg is good."),
            "<p>Use <code>Mehrweg</code> bottles."
            ' <a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> is good.</p>',
        )

    def test_term_inside_pre_is_ignored(self):
        self.assertEqual(
            self.safe_markdown("```\nMehrweg\n```\n\nMehrweg bottles."),
            "<pre><code>Mehrweg\n</code></pre>\n"
            '<p><a href="https://allaboutberlin.com/glossary/Mehrweg">Mehrweg</a> bottles.</p>',
        )

    def test_longer_similar_term_wins(self):
        self.assertEqual(
            self.safe_markdown("ALG II and ALG I are different."),
            '<p><a href="https://allaboutberlin.com/glossary/ALG-II">ALG II</a>'
            ' and <a href="https://allaboutberlin.com/glossary/ALG-I">ALG I</a> are different.</p>',
        )

    def test_term_with_umlauts(self):
        self.assertEqual(
            self.safe_markdown("What is a Pfändungsschutzkonto?"),
            '<p>What is a <a href="https://allaboutberlin.com/glossary/Pfandungsschutzkonto">Pfändungsschutzkonto</a>?</p>',
        )

    def test_term_with_spaces(self):
        self.assertEqual(
            self.safe_markdown("I need an Au pair Visum."),
            '<p>I need an <a href="https://allaboutberlin.com/glossary/Au-pair-visa">Au pair Visum</a>.</p>',
        )

    def test_term_with_hyphen(self):
        self.assertEqual(
            self.safe_markdown("What is an Aktivierungs- und Vermittlungsgutschein?"),
            '<p>What is an <a href="https://allaboutberlin.com/glossary/AVGS">Aktivierungs- und Vermittlungsgutschein</a>?</p>',
        )


class DigestEmailSubjectTests(SimpleTestCase):
    cases = [
        (3, 4, "Recently on the All About Berlin forum: 3 replies, 4 posts"),
        (1, 1, "Recently on the All About Berlin forum: 1 reply, 1 post"),
        (2, 0, "Recently on the All About Berlin forum: 2 replies"),
        (0, 5, "Recently on the All About Berlin forum: 5 posts"),
    ]

    def test_digest_email_subject(self):
        for reply_count, post_count, expected in self.cases:
            with self.subTest(reply_count=reply_count, post_count=post_count):
                self.assertEqual(get_digest_email_subject(reply_count, post_count), expected)
