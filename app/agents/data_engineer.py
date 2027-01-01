"""Agent 1: maps, cleans and validates the upload. No LLM."""
from app.adapter import adapt
from app.analysis import prepare
from app.contracts import DataEngineerInput, DataEngineerOutput
from app.services.quality import quality_report


def data_engineer(inp: DataEngineerInput) -> DataEngineerOutput:
    if inp.raw is None:  # the caller already prepared the data
        return DataEngineerOutput(status="skipped")
    table, adapted = adapt(inp.raw, inp.mapping, inp.dayfirst, inp.last_month_complete)
    df, notes = prepare(table, {c: c for c in table.columns})
    notes = adapted + notes
    facts = table.attrs
    quality = quality_report(inp.raw, df, inp.mapping, facts["dropped"],
                             facts["duplicates"], notes)
    return DataEngineerOutput(df=df, notes=notes, quality=quality,
                              customers=facts["customers"])
