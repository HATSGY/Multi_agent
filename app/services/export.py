"""CSV export that a spreadsheet will not execute."""
import csv
import io

COLUMNS = ("action", "priority", "confidence", "problem", "impact", "evidence",
           "expected_outcome", "risks", "verification", "sources")


def cell(value) -> str:
    text = "; ".join(map(str, value)) if isinstance(value, list) else str(value)
    # Excel and Sheets treat these first characters as the start of a formula
    return f"'{text}" if text.lstrip().startswith(("=", "+", "-", "@")) or \
        text.startswith(("\t", "\r")) else text


def recommendations_csv(items: list[dict], decision: str) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([*COLUMNS, "human_decision"])
    for item in items:
        writer.writerow([*(cell(item.get(c, "")) for c in COLUMNS), decision])
    return out.getvalue()
