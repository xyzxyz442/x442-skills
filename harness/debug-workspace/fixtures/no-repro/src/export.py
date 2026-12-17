"""Export the rows of the orders table to a list of dicts."""

import os


def export_rows(url: str) -> list[dict]:
    """Return every row of the orders table from the database at `url`.

    Needs a database that accepts connections at `url`. Production and staging set
    DATABASE_URL. This fixture has no database.
    """
    import psycopg  # the driver is not installed here either

    rows = []
    with psycopg.connect(url) as conn:
        with conn.cursor(row_factory=psycopg.rows.dict_row) as cur:
            cur.execute("SELECT * FROM orders ORDER BY id")
            rows.extend(cur.fetchall())
    return rows


def main() -> None:
    print(len(export_rows(os.environ["DATABASE_URL"])))


if __name__ == "__main__":
    main()
