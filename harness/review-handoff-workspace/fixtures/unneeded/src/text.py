"""Small text helpers."""

import re

_RUN = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Return text in lowercase with each run of other characters turned into one dash.

    The dash is stripped from both ends.
    """
    return _RUN.sub("-", text.lower()).strip("-")
