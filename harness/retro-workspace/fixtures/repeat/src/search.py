"""Search filters."""


def filter_by_status(items, status):
    return [i for i in items if i.get("status") == status]
