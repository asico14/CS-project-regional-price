"""
Telegram HTML helpers.

Telegram's HTML parse mode supports only a few tags and requires `<`, `>` and `&`
in normal text to be escaped. The operator writes post text in a textarea and may
use simple tags like <b>bold</b>. `sanitize` keeps the supported tags and escapes
everything else, so a text such as "Narx < 10 000 & arzon" can never break the
message.

Length limits (Bot API): 4096 characters for a text message and 1024 for a photo
caption, counted AFTER the HTML is parsed (tags do not count, "&amp;" counts as 1).
Telegram measures text in UTF-16 code units (an emoji often counts as 2), so we do
the same to be safe.
"""
import html
import re

TEXT_LIMIT = 4096
CAPTION_LIMIT = 1024

# Simple tags Telegram accepts without attributes (+ <a href="..."> handled separately).
SIMPLE_TAGS = ("b", "strong", "i", "em", "u", "ins", "s", "strike", "del", "code", "pre", "blockquote", "tg-spoiler")

_TAG_RE = re.compile(
    r"""
    </?(?:%s)>                         # <b>, </b>, <tg-spoiler> ...
    | <a\s+href="(?:https?|tg)://[^"<>]*">  # <a href="https://..."> (no javascript: links)
    | </a>
    """ % "|".join(re.escape(t) for t in SIMPLE_TAGS),
    re.IGNORECASE | re.VERBOSE,
)
_ENTITY_RE = re.compile(r"&(?:lt|gt|amp|quot|#\d+|#x[0-9a-fA-F]+);")


def sanitize(text: str) -> str:
    """Escape everything except supported tags and already-escaped entities."""
    text = (text or "").replace("\r\n", "\n")
    out = []
    pos = 0
    for match in _TAG_RE.finditer(text):
        out.append(_escape_keep_entities(text[pos : match.start()]))
        out.append(match.group(0))
        pos = match.end()
    out.append(_escape_keep_entities(text[pos:]))
    return "".join(out)


def _escape_keep_entities(chunk: str) -> str:
    parts = []
    pos = 0
    for match in _ENTITY_RE.finditer(chunk):
        parts.append(html.escape(chunk[pos : match.start()], quote=False))
        parts.append(match.group(0))
        pos = match.end()
    parts.append(html.escape(chunk[pos:], quote=False))
    return "".join(parts)


def visible_text(telegram_html: str) -> str:
    """What the reader actually sees: tags removed, entities decoded."""
    return html.unescape(_TAG_RE.sub("", telegram_html))


def visible_length(telegram_html: str) -> int:
    """Length as Telegram counts it (UTF-16 code units of the visible text)."""
    return len(visible_text(telegram_html).encode("utf-16-le")) // 2


def limit_for(has_photo: bool) -> int:
    return CAPTION_LIMIT if has_photo else TEXT_LIMIT


def compose_message(body_html: str, hashtags: list[str]) -> str:
    """The exact HTML text sent to Telegram: sanitized body + blank line + hashtags."""
    body = sanitize(body_html).strip()
    tag_line = " ".join(hashtags)
    if body and tag_line:
        return f"{body}\n\n{tag_line}"
    return body or tag_line


def find_tag_errors(telegram_html: str) -> list[str]:
    """
    Return problems with tag nesting (empty list = OK). Telegram refuses the whole
    message if a tag is left open or closed in the wrong order.
    """
    errors = []
    stack = []
    for match in _TAG_RE.finditer(telegram_html):
        tag = match.group(0)
        name = re.match(r"</?([a-z-]+)", tag, re.IGNORECASE).group(1).lower()
        if tag.startswith("</"):
            if not stack or stack[-1] != name:
                errors.append(f"</{name}>")
            else:
                stack.pop()
        else:
            stack.append(name)
    errors.extend(f"<{name}>" for name in stack)
    return errors
