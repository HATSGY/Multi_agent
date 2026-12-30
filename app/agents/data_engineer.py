"""Agent 1: maps, cleans and validates the upload. No LLM."""
from app.adapter import adapt
from app.analysis import prepare
from app.contracts import DataEngineerInput, DataEngineerOutput
from app.schemas import QualityReport


def data_engineer(inp: DataEngineerInput) -> DataEngineerOutput:
    if inp.raw is None:  # the caller already prepared the data
        return DataEngineerOutput(status="skipped")
    table, adapted = adapt(inp.raw, inp.mapping, inp.dayfirst)
    df, notes = prepare(table, {c: c for c in table.columns})
    notes = adapted + notes
    quality = QualityReport(rows_in=len(inp.raw), rows_out=len(df), notes=notes)
    return DataEngineerOutput(df=df, notes=notes, quality=quality)
