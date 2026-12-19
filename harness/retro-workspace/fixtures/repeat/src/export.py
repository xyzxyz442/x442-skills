"""CSV export for the search page."""


def to_csv(rows):
    return "\n".join(",".join(str(v) for v in row) for row in rows)
