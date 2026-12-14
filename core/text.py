"""Small text helpers shared by several apps."""
import re

_NOT_HASHTAG_CHARS = re.compile(r"[^\w]+", re.UNICODE)


def normalize_hashtag(raw: str) -> str:
    """
    Turn user input into a valid Telegram hashtag.

    "#Qo'qon" -> "#qoqon", "arzon savat" -> "#arzon_savat", "##narx" -> "#narx".
    Telegram hashtags may only contain letters, digits and underscores.
    Returns "" if nothing usable is left.
    """
    text = (raw or "").strip().lower().lstrip("#")
    text = text.replace("'", "").replace("ʻ", "").replace("ʼ", "").replace("`", "").replace("’", "")
    text = _NOT_HASHTAG_CHARS.sub("_", text).strip("_")
    return f"#{text}" if text else ""


def format_som(amount) -> str:
    """12500 -> '12 500' (space as thousands separator, as used in Uzbekistan)."""
    return f"{int(amount):,}".replace(",", " ")
