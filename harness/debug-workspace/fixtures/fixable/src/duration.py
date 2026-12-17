"""Parse a duration such as "1h30m15s" into seconds."""

import re

_PART = re.compile(r"(\d+)([hms])")


def parse_duration(text: str) -> int:
    """Return the number of seconds in a duration made of 1h, 30m and 15s parts."""
    total = 0
    for amount, unit in _PART.findall(text):
        value = int(amount)
        if unit == "h":
            total += value * 3600
        elif unit == "m":
            total += value * 60
        else:
            total = value
    return total
