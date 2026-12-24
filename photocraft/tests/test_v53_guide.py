# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""0.53, the guide opens inside: Roodini's own page server shows README.md as one page, at the section asked for,
without the internet. The server of these tests answers on this computer only, and no browser is opened."""

import base64
import hashlib
import http.client
import re
import sys
import tempfile
import threading
import unittest
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from roodini_photocraft import guide, web  # noqa: E402
from roodini_photocraft.howto import HINTS  # noqa: E402

TOPICS = {topic for _title, _text, _picture, topic in HINTS.values()} | {"top"}


class Page(HTMLParser):
    """What a browser would find in a page: its tags with their attributes, and the text between them."""

    def __init__(self, page):
        super().__init__()
        self.tags, self.text, self.sources, self._open = [], [], {}, ""
        self.feed(page.decode("utf-8"))

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self._open = tag

    def handle_endtag(self, _tag):
        self._open = ""

    def handle_data(self, data):
        if self._open in ("style", "script"):
            self.sources[self._open] = self.sources.get(self._open, "") + data
        else:
            self.text.append(data)

    def every(self, tag):
        return [attrs for name, attrs in self.tags if name == tag]


class ThePage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = guide.page()
        cls.page = Page(cls.raw)
        cls.ids = [attrs["id"] for _tag, attrs in cls.page.tags if "id" in attrs]

    def test_every_topic_opens(self):
        text = self.raw.decode("utf-8")
        for topic in TOPICS:
            with self.subTest(topic):
                self.assertEqual(self.ids.count("help-" + topic), 1)
                after = text[text.index(f'<a id="help-{topic}"></a>'):]
                # A heading follows at once: the page lights it up. Nothing but addresses may stand between.
                self.assertRegex(after, r'^(<a id="[\w-]+"></a>)+(</p>)?\s*<h[123]>')

    def test_every_link_inside_leads_somewhere(self):
        inside = [attrs["href"][1:] for attrs in self.page.every("a") if attrs.get("href", "").startswith("#")]
        self.assertGreater(len(inside), 60)
        self.assertEqual(set(inside) - set(self.ids), set())

    def test_the_list_beside_it_has_every_section(self):
        readme = guide.README.read_text("utf-8")
        found = guide.contents(readme)
        self.assertEqual(len(re.findall(r'<a href="#help-', found)), len(re.findall(r"^## ", readme, re.M)) - 2)
        # The two without an address of the help: Read more, and the license.
        for heading in ("Start here", "Every tool", "Settings and services", "Help"):
            self.assertIn(f"<b>{heading}</b>", found)
        self.assertLess(found.index("#help-select"), found.index("#help-remove"))

    def test_asks_nothing_from_the_internet(self):
        for tag, attrs in self.page.tags:
            self.assertFalse(any(name.startswith("on") or name == "style" for name in attrs), (tag, attrs))
            if "src" in attrs:
                self.assertTrue(attrs["src"].startswith("data:image/"), attrs["src"][:80])
        self.assertTrue(all(attrs["href"].startswith("data:image/") for attrs in self.page.every("link")))
        self.assertFalse({tag for tag, _attrs in self.page.tags} & {"iframe", "object", "embed", "base", "form"})
        sources = self.page.sources
        self.assertNotRegex(sources["style"], r"url\(|@import")
        self.assertNotRegex(sources["script"], r"fetch|XMLHttp|WebSocket|import|https?:|innerHTML|eval")
        # And the browser is told so: only this very style and script, only pictures in the page itself.
        (policy,) = [attrs["content"] for attrs in self.page.every("meta") if attrs.get("http-equiv")]
        self.assertIn("default-src 'none'; img-src data:;", policy)
        for part, source in sources.items():
            digest = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
            self.assertIn(f"{part}-src 'sha256-{digest}'", policy)

    def test_a_link_out_opens_a_tab_that_is_not_told_from_where(self):
        out = [attrs for attrs in self.page.every("a") if not attrs.get("href", "#").startswith("#")]
        self.assertGreater(len(out), 10)
        for attrs in out:
            self.assertTrue(attrs["href"].startswith("https://"), attrs)
            self.assertEqual((attrs["target"], attrs["rel"]), ("_blank", "noopener noreferrer"))
        self.assertIn({"name": "referrer", "content": "no-referrer"}, self.page.every("meta"))
        links = {attrs["href"] for attrs in out}
        self.assertIn(guide.ONLINE + "CHANGELOG.md", links)  # beside the guide on GitHub: the page has no files

    def test_all_of_its_markdown_is_understood(self):
        text = "".join(self.page.text)
        for mark in ("**", "](", "```", "| --", "<a ", "\0", "#help-"):
            self.assertNotIn(mark, text)
        self.assertNotRegex(text, r"(?m)^(#{1,6} |- |\| |\d+\. )")
        readme = guide.README.read_text("utf-8")
        self.assertEqual(len(self.page.every("img")), readme.count("!["))
        self.assertEqual(len(self.page.every("h2")), len(re.findall(r"^## ", readme, re.M)))
        self.assertEqual(len(self.page.every("tr")),
                         sum(1 for line in readme.split("\n") if line.startswith("|") and not re.match(r"\|[ :|-]+\|$",
                                                                                                       line)))

    def test_built_once(self):
        self.assertIs(guide.page(), self.raw)


class ItsText(unittest.TestCase):
    def test_html_in_the_text_is_shown_not_run(self):
        evil = "<script>alert(1)</script> <img src=x onerror=alert(1)> & <b>"
        shown = ("&lt;script&gt;alert(1)&lt;/script&gt; &lt;img src=x onerror=alert(1)&gt; &amp; &lt;b&gt;")
        for text in (evil, "# " + evil, "- " + evil, f"**{evil}**", f"[{evil}](#here)"):
            with self.subTest(text):
                self.assertIn(shown, guide.body(text))
                self.assertNotRegex(guide.body(text), r"<(script|img|b)\b")
        self.assertIn(shown, guide.body(f"| a |\n| --- |\n| {evil} |"))
        self.assertIn(shown, guide.body(f"```\n{evil}\n```"))
        self.assertIn(f"<code>{shown}</code>", guide.body(f"`{evil}`"))
        self.assertIn(shown, guide.contents(f'<a id="help-x"></a>\n\n## {evil}'))

    def test_no_other_kind_of_address(self):
        for address in ("javascript:alert", "JavaScript:alert", "data:text/html,x", "file:///C:/x", "vbscript:x"):
            self.assertEqual(guide.body(f"[here]({address})"), "<p>here</p>")
        self.assertIn('href="https://a.b/?x=1&amp;y=&quot;"', guide.body('[here](https://a.b/?x=1&y=")'))

    def test_only_pictures_of_the_package(self):
        with tempfile.TemporaryDirectory() as folder:
            outside = Path(folder) / "outside.jpg"
            outside.write_bytes(b"private")
            for name in (outside.as_posix(), "../../outside.jpg", "roodini_photocraft/../../outside.jpg", "missing.png",
                         "roodini_photocraft/howto.py", "roodini_photocraft/static/index.html"):
                with self.subTest(name):
                    self.assertEqual(guide.body(f"![A <picture>]({name})"), "<p><em>A &lt;picture&gt;</em></p>")
        self.assertIn('<img alt="Joey" src="data:image/png;base64,',
                      guide.body("![Joey](roodini_photocraft/static/joey.png)"))

    def test_the_kinds_of_line(self):
        self.assertEqual(guide.body("1. One\n2. Two\n   - a\n   - b\n3. Three"),
                         "<ol><li>One</li><li>Two<ul><li>a</li><li>b</li></ul></li><li>Three</li></ol>")
        self.assertEqual(guide.body("| A | B |\n| --- | --- |\n| *a* | **b** |\n\n---\n\nEnd."),
                         "<table><tr><th>A</th><th>B</th></tr><tr><td><em>a</em></td><td><strong>b</strong></td></tr>"
                         "</table>\n<hr>\n<p>End.</p>")
        self.assertEqual(guide.body("2000 * 3 * 4 is `a*b*c` and **[more](#x)**"),
                         '<p>2000 * 3 * 4 is <code>a*b*c</code> and <strong><a href="#x">more</a></strong></p>')

    def test_a_missing_readme_says_so(self):
        with patch.object(guide, "README", ROOT / "nowhere" / "README.md"):
            page = Page(guide.page())
        said = " ".join(page.text)
        self.assertIn("The guide is not on this computer.", said)
        self.assertEqual([attrs["href"] for attrs in page.every("a")], [guide.ONLINE + "README.md"])
        self.assertIn("img-src data:", [attrs.get("content", "") for attrs in page.every("meta")][1])


class TheServer(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(SimpleNamespace(key="the-key")))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def get(self, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        self.addCleanup(connection.close)
        connection.request("GET", path, headers=headers or {})
        answer = connection.getresponse()
        return answer.status, answer.getheader("Content-Type"), answer.read()

    def test_needs_the_key(self):
        for path in ("/help", "/help?key=", "/help?key=another"):
            status, _kind, body = self.get(path)
            self.assertEqual(status, 403, path)
            self.assertNotIn(b"Roodini works", body)
        self.assertEqual(self.get("/help?key=the-key"), (200, "text/html; charset=utf-8", guide.page()))


class TheWay(unittest.TestCase):
    """Bar.open_guide, with the real bars over test_canvas_bar's stand-in editor."""

    def setUp(self):
        try:
            import test_canvas_bar as canvas
        except unittest.SkipTest:
            self.skipTest("Tk not installed")
        from roodini_photocraft import bar as bar_module

        self.fixture = canvas.CanvasTests()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.bar = self.fixture.bar
        self.bar.page_url = "http://127.0.0.1:7878/?key=abc-DEF_1"
        self.opened = []
        self.done = threading.Event()

        def browser(*args):
            self.opened.append((*args, threading.current_thread() is threading.main_thread()))
            self.done.set()

        for patched in (patch.object(bar_module.webbrowser, "open", side_effect=browser),
                        patch.dict("os.environ", {"ROODINI_NO_BROWSER": "", "OPENFILL_NO_BROWSER": ""})):
            patched.start()
            self.addCleanup(patched.stop)

    def tearDown(self):
        del self.bar, self.fixture

    def test_opens_while_results_wait(self):
        for busy, topic in ((False, "results"), (True, "remove-shadows")):
            self.fixture._waiting_results()
            self.fixture.service.busy.return_value = busy
            self.done.clear()
            self.bar.open_guide(topic)
            self.assertTrue(self.done.wait(5))
        self.assertEqual(self.opened, [
            ("http://127.0.0.1:7878/help?key=abc-DEF_1#help-results", 2, False),  # a new tab, not on Tk's thread
            ("http://127.0.0.1:7878/help?key=abc-DEF_1#help-remove-shadows", 2, False)])

    def test_at_its_top(self):
        self.bar.open_guide()
        self.assertTrue(self.done.wait(5))
        self.assertTrue(self.opened[0][0].endswith("#help-top"))

    def test_never_a_browser_where_none_is_wanted(self):
        with patch.dict("os.environ", {"ROODINI_NO_BROWSER": "1"}):
            self.bar.open_guide("edit")
        self.bar.page_url = ""  # no page: a Bar made without its server
        self.bar.open_guide("edit")
        self.assertFalse(self.done.wait(0.2))


if __name__ == "__main__":
    unittest.main()
