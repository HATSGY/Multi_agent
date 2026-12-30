"""Agent 3: compares each region and product with its own history. No LLM.

A robust z-score (median and MAD) is used because a few past spikes barely move it,
and it works on short monthly histories where Isolation Forest would not.
"""
import pandas as pd

from app.contracts import AnomalyInput, AnomalyOutput
from app.schemas import Anomaly

MIN_HISTORY = 4


def find_anomalies(df: pd.DataFrame) -> list[Anomaly]:
    month = df["date"].dt.to_period("M")
    months = pd.period_range(month.min(), month.max(), freq="M")
    table = df.pivot_table(index=month, columns=["region", "product"], values="revenue",
                           aggfunc="sum").reindex(months)
    found = []
    for (region, product), series in table.items():
        first = series.first_valid_index()
        if first is None:
            continue
        series = series.loc[first:].fillna(0)  # no sales after launch counts as zero
        history, latest = series.iloc[:-1], series.iloc[-1]
        typical = history.median()
        if len(history) < MIN_HISTORY or typical <= 0:
            continue
        mad = (history - typical).abs().median()
        scale = max(1.4826 * mad, 0.05 * typical)  # floor for near-constant history
        score = (latest - typical) / scale
        if abs(score) >= 3.5:
            found.append(Anomaly(
                segment=f"{region} / {product}"[:60], latest=latest, typical=typical,
                score=round(score, 1), severity="high" if abs(score) >= 6 else "medium",
                reason=f"{latest:,.0f} against a typical {typical:,.0f} "
                       f"over {len(history)} months"))
    return sorted(found, key=lambda a: -abs(a.score))[:5]


def anomaly(inp: AnomalyInput) -> AnomalyOutput:
    df = inp.df
    if df["date"].dt.to_period("M").nunique() <= MIN_HISTORY:
        return AnomalyOutput(status="skipped", anomalies=[])
    found = find_anomalies(df)
    facts = dict(inp.facts)
    for i, a in enumerate(found, 1):
        facts[f"ANOM{i}"] = {
            "label": f"Unusual revenue ({a.severity}), {a.segment!r}".replace("|", "/"),
            "value": f"{(a.latest - a.typical) / a.typical * 100:+.1f}%",
            "raw": float(a.latest - a.typical), "name": a.segment}
    return AnomalyOutput(facts=facts, anomalies=found)
