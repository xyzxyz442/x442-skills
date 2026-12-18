"""Billing report."""

from decimal import Decimal


def report_total(lines):
    return sum((Decimal(str(v)) for v in lines), Decimal("0"))
