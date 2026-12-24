# Roodini for PhotoCraft
# SPDX-License-Identifier: Apache-2.0
"""The guide as one page for the browser (web.py serves it at /help, bar.Bar.open_guide opens it at a section).

The guide is README.md beside this package: one text for GitHub, for the download and for F1, so it always fits the
version that runs. ``page`` turns the Markdown it uses into HTML: headings, paragraphs, lists, tables, pictures, links,
bold, italics and code. Its fixed addresses (<a id="help-remove"></a>) stay; a hint's section (howto.HINTS) is one of
them without the "help-". The page holds everything it shows and loads nothing, from the internet or from here."""

from __future__ import annotations

import base64
import hashlib
import html
import re
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path

from . import brand

PACKAGE = Path(__file__).resolve().parent
README = PACKAGE.parent / "README.md"
ONLINE = brand.INSTALL_GUIDE.partition("docs/")[0] + "photocraft/"  # the same files in the public repository
TITLE = "Roodini guide"
MISSING = "The guide is not on this computer."
READ_ONLINE = "Read it on GitHub"
PICTURES = {".jpg": "jpeg", ".png": "png"}

STYLE = """
:root{color-scheme:light dark;--bg:#fff;--ink:#1d272d;--soft:#5d6b73;--line:#dfe5e8;--card:#f4f7f8;--mint:#0b7a67;
 --flash:#c9f7ec}
@media(prefers-color-scheme:dark){:root{--bg:#12191d;--ink:#e6edf0;--soft:#9db0ba;--line:#2a363d;--card:#1a242a;
 --mint:#8af1dd;--flash:#1d5146}}
*{box-sizing:border-box}
html{scroll-padding-top:20px}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.6 "Segoe UI",system-ui,sans-serif;display:grid;
 grid-template-columns:250px minmax(0,1fr)}
nav{position:sticky;top:0;height:100vh;overflow:auto;padding:22px 14px;background:var(--card);
 border-right:1px solid var(--line);font-size:14px}
nav b{display:block;margin:18px 10px 4px;color:var(--soft);font-size:12px;letter-spacing:.03em}
nav a{display:block;padding:4px 10px;border-radius:6px;color:var(--ink);text-decoration:none}
nav a:hover{background:var(--line)}
nav a.here{background:var(--mint);color:var(--bg)}
nav p{margin:14px 10px;color:var(--soft)}
nav [hidden]{display:none}
nav input{width:100%;padding:7px 10px;border:1px solid var(--soft);border-radius:7px;background:var(--bg);
 color:var(--ink);font:inherit}
main{max-width:820px;padding:30px 44px 60vh}
h1{font-size:29px;margin:46px 0 8px;line-height:1.3}
h1:first-of-type{margin-top:0}
h2{font-size:23px;margin:46px 0 8px;padding-top:12px;border-top:1px solid var(--line);line-height:1.3}
h1+h2{margin-top:20px;border-top:0}
h3{font-size:18px;margin:30px 0 6px}
a{color:var(--mint)}
hr{display:none}
li{margin:4px 0}
img{max-width:100%;height:auto;border-radius:14px;display:block;margin:14px 0}
table{border-collapse:collapse;width:100%;margin:14px 0;font-size:15px}
th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}
th{color:var(--soft);font-weight:600;font-size:13px}
code{background:var(--card);padding:1px 5px;border-radius:4px;font-size:.9em}
pre{background:var(--card);padding:12px;border-radius:8px;overflow:auto}
.flash{animation:flash 2.2s ease-out}
@keyframes flash{0%,35%{background:var(--flash);box-shadow:0 0 0 8px var(--flash);border-radius:4px}
 100%{background:transparent;box-shadow:0 0 0 8px transparent}}
@media(max-width:860px){body{display:block}
 nav{position:static;height:auto;max-height:45vh;border-right:0;border-bottom:1px solid var(--line)}
 main{padding:22px 18px 60vh}}
@media(prefers-reduced-motion:reduce){.flash{animation:none;outline:3px solid var(--mint);outline-offset:6px}}
"""
SCRIPT = """
const find = document.querySelector('nav input'), none = document.querySelector('nav p');
const links = [...document.querySelectorAll('nav a')];
const places = links.map(a => document.getElementById(a.hash.slice(1)));
// The heading an address stands before.
function heading(place) {
  let h = place && (place.closest('p') || place);
  while (h && !/^H[1-3]$/.test(h.tagName)) h = h.nextElementSibling;
  return h;
}
// What each section of the list says, up to the heading of the next one.
const ends = new Set(places.map(heading));
const words = places.map(place => {
  let said = '', n = heading(place);
  do { said += ' ' + n.textContent; n = n.nextElementSibling; } while (n && !ends.has(n));
  return said.toLowerCase();
});
function here() {
  let now = 0;
  places.forEach((place, i) => { if (place.getBoundingClientRect().top < 140) now = i; });
  links.forEach((a, i) => a.classList.toggle('here', i === now));
}
function show() {
  const place = document.getElementById(location.hash.slice(1));
  let h = heading(place);
  if (h) {
    const next = h.nextElementSibling;
    if (h.tagName === 'H1' && next && next.tagName === 'H2') h = next;  // a part begins here: light its first section
    place.scrollIntoView();
    h.classList.remove('flash');
    void h.offsetWidth;  // so that it flashes again
    h.classList.add('flash');
  }
  here();
}
function filter() {
  const asked = find.value.trim().toLowerCase();
  links.forEach((a, i) => { a.hidden = !words[i].includes(asked); });
  document.querySelectorAll('nav b').forEach(b => {
    let n = b.nextElementSibling, any = false;
    while (n && n.tagName === 'A') { any = any || !n.hidden; n = n.nextElementSibling; }
    b.hidden = !any;
  });
  none.hidden = links.some(a => !a.hidden);
}
addEventListener('hashchange', show);
addEventListener('scroll', here, {passive: true});
addEventListener('load', show);
find.addEventListener('input', filter);
find.addEventListener('keydown', event => {
  const first = links.find(a => !a.hidden);
  if (event.key === 'Enter' && first) first.click();
  if (event.key === 'Escape') { find.value = ''; filter(); }
});
"""

# In a line, in this order: what is set aside goes back in at the end, so nothing in it is taken for something else.
ADDRESS = re.compile(r'<a id="([\w-]+)"></a>')
CODE = re.compile(r"`([^`]+)`")
PICTURE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
LINK = re.compile(r"\[((?:[^\[\]])*)\]\(([^)\s]+)\)")
BOLD = re.compile(r"\*\*(.+?)\*\*")
ITALIC = re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])")
HEADING = re.compile(r"(#{1,6}) (.+)")
ITEM = re.compile(r"( *)(\d+\.|-) (.+)")
RULE = re.compile(r"\|[ :|-]+\|")


def _inline(text: str) -> str:
    """One line of the guide as HTML. Everything in it that is not Markdown is escaped."""
    aside: list[str] = []

    def keep(piece: str) -> str:
        aside.append(piece)
        return f"\0{len(aside) - 1}\0"

    text = ADDRESS.sub(lambda m: keep(f'<a id="{m[1]}"></a>'), text.replace("\0", ""))
    text = CODE.sub(lambda m: keep(f"<code>{html.escape(m[1])}</code>"), text)
    text = PICTURE.sub(lambda m: keep(_picture(m[2], m[1])), text)
    text = LINK.sub(lambda m: _link(m[1], m[2], keep), text)
    text = BOLD.sub(r"<strong>\1</strong>", html.escape(text, quote=False))
    text = ITALIC.sub(r"<em>\1</em>", text)
    return re.sub("\0(\\d+)\0", lambda m: aside[int(m[1])], text)


def _link(words: str, address: str, keep: Callable[[str], str]) -> str:
    """A link in the page stays in it. Any other opens a tab of its own, which is not told where it was clicked. One to
    a file beside the guide leads to the same file on GitHub: the page has no files."""
    if address.startswith("#"):
        return keep(f'<a href="{html.escape(address)}">') + words + keep("</a>")
    if not re.match(r"https?://", address):
        if ":" in address:
            return words
        address = ONLINE + address
    return keep(f'<a href="{html.escape(address)}" target="_blank" rel="noopener noreferrer">') + words + keep("</a>")


def _picture(name: str, words: str) -> str:
    """A picture of this package, in the page itself; its words where it is not there. No other file is opened."""
    path = (README.parent / name).resolve()
    try:
        if not path.is_relative_to(PACKAGE) or path.suffix not in PICTURES:
            raise OSError(name)
        data = base64.b64encode(path.read_bytes()).decode()
    except OSError:
        return f"<em>{html.escape(words)}</em>"
    return f'<img alt="{html.escape(words)}" src="data:image/{PICTURES[path.suffix]};base64,{data}">'


def _items(lines: list[tuple[int, bool, str]]) -> str:
    """A list of any depth, from its lines as (indent, numbered, text)."""
    out: list[str] = []
    open_: list[tuple[int, str]] = []
    for indent, numbered, text in lines:
        while open_ and open_[-1][0] > indent:
            out.append(f"</li></{open_.pop()[1]}>")
        if open_ and open_[-1][0] == indent:
            out.append("</li>")
        else:
            open_.append((indent, "ol" if numbered else "ul"))
            out.append(f"<{open_[-1][1]}>")
        out.append(f"<li>{_inline(text)}")
    while open_:
        out.append(f"</li></{open_.pop()[1]}>")
    return "".join(out)


def _row(line: str, cell: str) -> str:
    cells = line.strip().strip("|").split("|")
    return "<tr>" + "".join(f"<{cell}>{_inline(text.strip())}</{cell}>" for text in cells) + "</tr>"


def body(text: str) -> str:
    """The guide's Markdown as HTML. Each paragraph, item and row is one line of it."""
    out, lines, i = [], text.split("\n"), 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("```"):
            end = next((j for j in range(i + 1, len(lines)) if lines[j].startswith("```")), len(lines))
            out.append("<pre>" + html.escape("\n".join(lines[i + 1:end])) + "</pre>")
            i = end
        elif found := HEADING.fullmatch(line):
            level = len(found[1])
            out.append(f"<h{level}>{_inline(found[2])}</h{level}>")
        elif line.startswith("|") and i + 1 < len(lines) and RULE.fullmatch(lines[i + 1]):
            end = next((j for j in range(i + 2, len(lines)) if not lines[j].startswith("|")), len(lines))
            rows = "".join(_row(row, "td") for row in lines[i + 2:end])
            out.append(f"<table>{_row(line, 'th')}{rows}</table>")
            i = end - 1
        elif ITEM.fullmatch(line):
            end = next((j for j in range(i, len(lines)) if not ITEM.fullmatch(lines[j])), len(lines))
            found = [ITEM.fullmatch(item) for item in lines[i:end]]
            out.append(_items([(len(m[1]), m[2] != "-", m[3]) for m in found]))
            i = end - 1
        elif line.strip() == "---":
            out.append("<hr>")
        elif line.strip():
            out.append(f"<p>{_inline(line.strip())}</p>")
        i += 1
    return "\n".join(out)


def contents(text: str) -> str:
    """The list beside the guide: every ## section that has an address, under its # part."""
    out, address = ["<b>Start here</b>"], ""
    for line in text.split("\n"):
        if found := re.search(r'<a id="(help-[\w-]+)"></a>', line):
            address = found[1]
        elif line.startswith("# ") and address == "help-top":
            address = ""
        elif line.startswith("# "):
            out.append(f"<b>{html.escape(line[2:])}</b>")
        elif line.startswith("## ") and address:
            out.append(f'<a href="#{address}">{html.escape(line[3:].partition(":")[0])}</a>')
            address = ""
    return "".join(out)


def _allowed(source: str) -> str:
    """What the browser may run or use as style: this very text, and nothing else that might get into the page."""
    return "'sha256-" + base64.b64encode(hashlib.sha256(source.encode()).digest()).decode() + "'"


def _document(shown: str, script: str = "") -> bytes:
    rules = (f"default-src 'none'; img-src data:; style-src {_allowed(STYLE)}; script-src {_allowed(script)}; "
             "base-uri 'none'; form-action 'none'")
    icon = base64.b64encode((PACKAGE / "static" / "joey.png").read_bytes()).decode()
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
            f'content="{rules}"><meta name="referrer" content="no-referrer"><meta name="viewport" '
            f'content="width=device-width"><title>{TITLE}</title><link rel="icon" href="data:image/png;base64,{icon}">'
            f"<style>{STYLE}</style></head><body>{shown}<script>{script}</script></body></html>").encode()


@lru_cache(maxsize=1)
def _built(text: str) -> bytes:
    nav = ('<nav aria-label="Contents"><input type="search" placeholder="Find in the guide" '
           f'aria-label="Find in the guide">{contents(text)}<p hidden>Nothing found.</p></nav>')
    return _document(f"{nav}<main>{body(text)}</main>", SCRIPT)


def page() -> bytes:
    """The guide's page, put together the first time it is asked for."""
    try:
        text = README.read_text("utf-8")
    except OSError:
        return _document(f'<main><h1>{TITLE}</h1><p>{MISSING}</p><p><a href="{ONLINE}README.md" target="_blank" '
                         f'rel="noopener noreferrer">{READ_ONLINE}</a></p></main>')
    return _built(text)
