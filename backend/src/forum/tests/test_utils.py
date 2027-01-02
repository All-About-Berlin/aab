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
