"""Agent 1: maps, cleans and validates the upload. No LLM."""
from app.adapter import adapt
from app.analysis import DataError, prepare
from app.contracts import DataEngineerInput, DataEngineerOutput
from app.period import asked_month
from app.services.quality import quality_report


def data_engineer(inp: DataEngineerInput) -> DataEngineerOutput:
    if inp.raw is None:  # the caller already prepared the data
        return DataEngineerOutput(status="skipped")
    table, adapted = adapt(inp.raw, inp.mapping, inp.dayfirst, inp.last_month_complete)
    df, notes = prepare(table, {c: c for c in table.columns})
    notes = adapted + notes
    month = df["date"].dt.to_period("M")
    target = asked_month(inp.question, sorted(month.unique()))
    if target is not None:
        present = set(month)
        if target not in present or target - 1 not in present:
            raise DataError(f"Cannot analyse {target.strftime('%B %Y')}: the data needs that "
                            "month, complete, and the month before it.")
        if target < month.max():
            df = df[month <= target]
            notes.append(f"You asked about {target.strftime('%B %Y')}, so later months "
                         "are left out of this analysis.")
    facts = table.attrs
    totals = df.groupby(df["date"].dt.to_period("M"))["revenue"].sum().sort_index()
    if facts["daily"] and len(totals) > 1 and totals.iloc[-2] > 0:
        before, after = totals.iloc[-2], totals.iloc[-1]
        change = (after - before) / before
        per_day = (after / totals.index[-1].days_in_month) / (
            before / totals.index[-2].days_in_month) - 1
        if abs(change) >= 0.01 and abs(per_day) < abs(change) / 2:
            notes.append("Most of the revenue change comes from month length: per calendar "
                         f"day it changed by {per_day:+.1%}.")
    quality = quality_report(inp.raw, df, inp.mapping, facts["dropped"],
                             facts["duplicates"], notes)
    return DataEngineerOutput(df=df, notes=notes, quality=quality,
                              customers=facts["customers"], daily=facts["daily"])
