"""Markdown rendering tuned for a clean, article-like reading experience."""

import math
import re
from dataclasses import dataclass
from urllib.parse import urlsplit

import nh3
from markdown_it import MarkdownIt
from markdown_it.token import Token
from mdit_py_plugins.anchors import anchors_plugin

from app.content.models import Heading

WORDS_PER_MINUTE = 200
ALLOWED_LINK_SCHEMES = {"http", "https", "mailto"}

ALLOWED_TAGS = {
    "a", "blockquote", "br", "code", "em", "h1", "h2", "h3", "h4", "h5", "h6", "hr", "img",
    "li", "ol", "p", "pre", "s", "strong", "table", "tbody", "td", "th", "thead", "tr", "ul",
}  # fmt: skip
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title"},
    "img": {"src", "alt", "title", "loading"},
    "code": {"class"},
    "ol": {"start"},
    **{f"h{level}": {"id"} for level in range(1, 7)},
}

_markdown = (
    MarkdownIt("commonmark", {"html": False})
    .enable(["table", "strikethrough"])
    .use(anchors_plugin, max_level=6)
)


@dataclass(frozen=True)
class RenderedMarkdown:
    html: str
    text: str
    headings: list[Heading]
    reading_time_minutes: int


class MarkdownDocument:
    """Parsed Markdown whose images and links can be inspected before rendering."""

    def __init__(self, source: str) -> None:
        self._tokens = _markdown.parse(source)

    def _inline_tokens(self) -> list[Token]:
        return [child for token in self._tokens for child in token.children or []]

    @property
    def images(self) -> list[str]:
        return [str(t.attrs["src"]) for t in self._inline_tokens() if t.type == "image"]

    @property
    def invalid_links(self) -> list[str]:
        links = [str(t.attrs["href"]) for t in self._inline_tokens() if t.type == "link_open"]
        return [
            link
            for link in links
            if not link.startswith("#") and urlsplit(link).scheme not in ALLOWED_LINK_SCHEMES
        ]

    def render(self, image_urls: dict[str, str]) -> RenderedMarkdown:
        for token in self._inline_tokens():
            if token.type == "image":
                token.attrs["src"] = image_urls[str(token.attrs["src"])]
                token.attrs["loading"] = "lazy"

        html = nh3.clean(
            _markdown.renderer.render(self._tokens, _markdown.options, {}),
            tags=ALLOWED_TAGS,
            attributes=ALLOWED_ATTRIBUTES,
            url_schemes=ALLOWED_LINK_SCHEMES,
            link_rel="noopener noreferrer",
        )
        text = self._plain_text()
        words = len(re.findall(r"\w+", text))
        return RenderedMarkdown(
            html=html,
            text=text,
            headings=self._headings(),
            reading_time_minutes=max(1, math.ceil(words / WORDS_PER_MINUTE)),
        )

    def _headings(self) -> list[Heading]:
        return [
            Heading(
                id=str(token.attrs["id"]),
                text=_inline_text(self._tokens[index + 1]),
                level=int(token.tag[1:]),
            )
            for index, token in enumerate(self._tokens)
            if token.type == "heading_open"
        ]

    def _plain_text(self) -> str:
        parts = [
            _inline_text(token) if token.type == "inline" else token.content
            for token in self._tokens
            if token.type in {"inline", "fence", "code_block"}
        ]
        return "\n".join(parts)


def _inline_text(token: Token) -> str:
    return "".join(
        " " if child.type in {"softbreak", "hardbreak"} else child.content
        for child in token.children or []
        if child.type in {"text", "code_inline", "softbreak", "hardbreak"}
    )
