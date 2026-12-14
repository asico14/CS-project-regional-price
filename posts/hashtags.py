"""Building the hashtag line of a post."""
import re

from core.text import normalize_hashtag


def build_hashtags(rubric_tag: str, city_tags=(), extra: str = "") -> list[str]:
    """
    Rubric hashtag first, then city hashtags, then the operator's extra hashtags.

    * every tag is normalised ("Qo'qon" -> "#qoqon");
    * duplicates are removed (the first occurrence wins, order is kept);
    * `extra` is free text: tags may be separated by spaces, commas or new lines.
    """
    extra_tags = [t for t in re.split(r"[\s,;]+", extra or "") if t]
    result = []
    for raw in [rubric_tag, *city_tags, *extra_tags]:
        tag = normalize_hashtag(raw)
        if tag and tag not in result:
            result.append(tag)
    return result
