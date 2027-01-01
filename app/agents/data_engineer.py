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
    quality = quality_report(inp.raw, df, inp.mapping, facts["dropped"],
                             facts["duplicates"], notes)
    return DataEngineerOutput(df=df, notes=notes, quality=quality,
                              customers=facts["customers"])
