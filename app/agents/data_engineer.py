"""Agent 1: maps, cleans and validates the upload. No LLM."""
from app.adapter import adapt
from app.analysis import prepare
from app.schemas import QualityReport


def data_engineer(state) -> dict:
    if "raw" not in state:  # the caller already prepared the data
        return {"status": "skipped"}
    table, adapted = adapt(state["raw"], state["mapping"], state.get("dayfirst", True))
    df, notes = prepare(table, {c: c for c in table.columns})
    notes = adapted + notes
    quality = QualityReport(rows_in=len(state["raw"]), rows_out=len(df), notes=notes)
    return {"df": df, "notes": notes, "quality": quality}
