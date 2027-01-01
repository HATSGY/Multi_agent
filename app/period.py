"""Finds a month named in the question."""
import re

import pandas as pd

NAMES = ("january", "february", "march", "april", "may", "june", "july", "august",
         "september", "october", "november", "december")
NAMED = re.compile(rf"\b({'|'.join(n for n in NAMES if n != 'may')})\b(?:\s+(\d{{4}}))?"
                   r"|\b(?:in|for|during|of)\s+(may)\b(?:\s+(\d{4}))?"
                   r"|\b(may)\s+(\d{4})\b|\b(\d{4})-(0[1-9]|1[0-2])\b", re.I)


def asked_month(question: str, months: list[pd.Period]) -> pd.Period | None:
    """The latest month named in the question; without a year, its latest occurrence."""
    found = []
    for m in NAMED.finditer(question):
        name = m[1] or m[3] or m[5]
        year = m[2] or m[4] or m[6] or m[7]
        number = NAMES.index(name.lower()) + 1 if name else int(m[8])
        if year:
            found.append(pd.Period(year=int(year), month=number, freq="M"))
        else:
            same = [p for p in months if p.month == number]
            latest = max(p.year for p in months)
            found.append(max(same) if same else pd.Period(year=latest, month=number, freq="M"))
    return max(found) if found else None
