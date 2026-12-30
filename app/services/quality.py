"""A transparent data-quality score: 100 minus listed penalties. A guide, not a standard."""
import pandas as pd

from app.schemas import QualityReport


def quality_report(raw: pd.DataFrame, clean: pd.DataFrame, mapping: dict,
                   dropped: int, duplicates: int, notes: list[str]) -> QualityReport:
    used = {field: column for field, column in mapping.items() if column in raw.columns}
    missing = {column: int(raw[column].isna().sum()) for column in used.values()}
    total = max(len(raw), 1)
    months = int(clean["date"].dt.to_period("M").nunique())
    absent = [f for f in ("region", "product", "units") if f not in used]
    if "cost" not in clean:
        absent.append("cost")
    penalties = {
        "unusable rows": round(100 * dropped / total, 1),
        "repeated rows": round(50 * duplicates / total, 1),
        "missing fields": 5.0 * len(absent),
        "under a year of history": 10.0 if months < 12 else 0.0,
    }
    return QualityReport(
        rows_in=len(raw), rows_out=len(clean), notes=notes, rows_dropped=dropped,
        duplicates=duplicates, missing={k: v for k, v in missing.items() if v},
        penalties={k: v for k, v in penalties.items() if v},
        score=max(0, round(100 - sum(penalties.values()))))
