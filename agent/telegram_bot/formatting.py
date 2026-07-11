"""
Convert Claude's markdown output to Telegram-safe HTML.

Telegram's HTML parse mode is far more forgiving than its Markdown
modes: only a handful of tags are allowed, and everything else just
needs escaping. This converts the common markdown Claude produces
(code blocks, inline code, bold, headers, links, bullets) and escapes
the rest.
"""

import html
import re


def format_telegram_html(text: str) -> str:
    """Markdown -> Telegram HTML. Never raises; worst case the output is
    escaped plain text."""
    try:
        return _convert(text)
    except Exception:
        return html.escape(text, quote=False)


def _convert(text: str) -> str:
    # A truncated message can cut a code fence in half — close it so the
    # block still renders as code instead of leaking raw backticks
    if text.count("```") % 2 == 1:
        text += "\n```"

    # Stash code before escaping/transforming (placeholders use \x00,
    # which never occurs in Telegram messages)
    blocks: list[str] = []

    def stash_block(match: re.Match) -> str:
        blocks.append(match.group(2))
        return f"\x00B{len(blocks) - 1}\x00"

    text = re.sub(r"```([^\n`]*)\n?(.*?)```", stash_block, text, flags=re.S)

    inlines: list[str] = []

    def stash_inline(match: re.Match) -> str:
        inlines.append(match.group(1))
        return f"\x00I{len(inlines) - 1}\x00"

    text = re.sub(r"`([^`\n]+)`", stash_inline, text)

    text = html.escape(text, quote=False)

    # **bold** / __bold__
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text, flags=re.S)
    text = re.sub(r"__(.+?)__", r"<b>\1</b>", text, flags=re.S)
    # *italic* (single asterisk, not touching stray * in prose)
    text = re.sub(r"(?<![\w*])\*(?!\s)([^*\n]+?)(?<!\s)\*(?![\w*])", r"<i>\1</i>", text)
    # headers -> bold lines
    text = re.sub(r"^#{1,6}\s+(.+)$", r"<b>\1</b>", text, flags=re.M)
    # [text](url)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^\s)]+)\)", r'<a href="\2">\1</a>', text
    )
    # bullets
    text = re.sub(r"^(\s*)[-*]\s+", r"\1• ", text, flags=re.M)

    for i, code in enumerate(inlines):
        text = text.replace(
            f"\x00I{i}\x00", f"<code>{html.escape(code, quote=False)}</code>"
        )
    for i, code in enumerate(blocks):
        text = text.replace(
            f"\x00B{i}\x00", f"<pre>{html.escape(code.rstrip(), quote=False)}</pre>"
        )
    return text
