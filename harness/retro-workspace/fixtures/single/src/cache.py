"""Response cache."""

_CACHE = {}


def warm(keys):
    for key in keys:
        _CACHE.setdefault(key, None)
