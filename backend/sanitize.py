"""Allowlist HTML sanitizer for stored chat rows (Python standard library only).

The front end keeps a conversation as the rendered rows (the bubble HTML) and shows them again with innerHTML, so the server
keeps only simple formatting: the tags and attributes the chat itself produces. Everything else is dropped: scripts, styles,
event handlers (onclick=…), links, images, forms, iframes, javascript: URLs. Text is always escaped again.
"""
import re
from html import escape
from html.parser import HTMLParser

ALLOWED_TAGS = {"div", "span", "b", "i", "em", "strong", "p", "br", "ul", "ol", "li", "small", "sup", "sub",
                "table", "thead", "tbody", "tr", "th", "td"}
VOID_TAGS = {"br"}
DROP_CONTENT = {"script", "style", "iframe", "object", "embed", "template", "noscript", "svg", "math", "textarea", "select", "button"}
ALLOWED_ATTRS = {"class", "title", "aria-hidden", "aria-label", "role", "data-l", "colspan", "rowspan", "scope", "style"}
# style is kept only for plain colours and spacing (the avatar colour, margin-top), never url() or expression()
STYLE_RE = re.compile(r"^(\s*(background|color|margin-top|margin-bottom)\s*:\s*(#[0-9a-fA-F]{3,8}|\d{1,3}px|[a-z]{3,20})\s*;?)+\s*$")
CLASS_RE = re.compile(r"^[\w -]{0,100}$")


class _Clean(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.open: list[str] = []
        self.skip = 0                                   # inside a tag whose content is dropped

    def handle_starttag(self, tag, attrs):
        if tag in DROP_CONTENT:
            self.skip += 1
            return
        if self.skip or tag not in ALLOWED_TAGS:
            return
        kept = []
        for k, v in attrs:
            v = v or ""
            if k not in ALLOWED_ATTRS or k.startswith("on"):
                continue
            if k == "style" and not STYLE_RE.match(v):
                continue
            if k == "class" and not CLASS_RE.match(v):
                continue
            if "javascript:" in v.lower():
                continue
            kept.append(f' {k}="{escape(v, quote=True)}"')
        self.out.append(f"<{tag}{''.join(kept)}>")
        if tag not in VOID_TAGS:
            self.open.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag in DROP_CONTENT:
            self.skip -= 1
        elif tag in self.open and tag not in VOID_TAGS and self.open[-1] == tag:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in DROP_CONTENT:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip or tag not in self.open:
            return
        while self.open:                                # close everything opened after it, so the output is well formed
            t = self.open.pop()
            self.out.append(f"</{t}>")
            if t == tag:
                break

    def handle_data(self, data):
        if not self.skip:
            self.out.append(escape(data, quote=False))


def clean_html(html: str, limit: int = 20000) -> str:
    p = _Clean()
    p.feed(str(html or "")[:limit])
    p.close()
    while p.open:
        p.out.append(f"</{p.open.pop()}>")
    return "".join(p.out)


def text_of(html: str) -> str:
    """The plain text of a row, for search (the avatar initials are left out, as rowText() does in the front end)."""
    html = re.sub(r'<div class="av[^"]*"[^>]*>.*?</div>', " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()
