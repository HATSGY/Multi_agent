"""Agent 3: compares each region and product with its own history. No LLM.

A robust z-score (median and MAD) is used because a few past spikes barely move it,
and it works on short monthly histories where Isolation Forest would not.
"""
import pandas as pd

from app.contracts import AnomalyInput, AnomalyOutput
from app.schemas import Anomaly

MIN_HISTORY = 4
SEASONAL_HISTORY = 24


def seasonal_factors(table: pd.DataFrame) -> pd.Series:
    """One factor per month from total revenue, never using the month being judged."""
    past = table.sum(axis=1, min_count=1).iloc[:-1]
    flat = pd.Series(1.0, index=table.index)
    if len(past) < SEASONAL_HISTORY:
        return flat
    # 2x12 moving average: centred on the month itself, so a trend does not skew it
    level = past.rolling(12).mean().rolling(2).mean().shift(-6)
    ratio = (past / level).replace([float("inf"), float("-inf")], float("nan")).dropna()
    by_month = ratio.groupby(ratio.index.month).median()
    if len(by_month) < 12 or (by_month <= 0).any():
        return flat
    return pd.Series([by_month[m.month] for m in table.index], index=table.index)


def find_anomalies(df: pd.DataFrame) -> list[Anomaly]:
    month = df["date"].dt.to_period("M")
    months = pd.period_range(month.min(), month.max(), freq="M")
    table = df.pivot_table(index=month, columns=["region", "product"], values="revenue",
                           aggfunc="sum").reindex(months)
    factors = seasonal_factors(table)
    gaps = table.index[table.isna().all(axis=1)]  # months absent from the whole file
    adjusted = bool((factors != 1).any())
    segments = []
    for (region, product), series in table.items():
        first = series.first_valid_index()
        if first is None:
            continue
        series = series.loc[first:].fillna(0)  # no sales after launch counts as zero
        series = series.drop(gaps, errors="ignore")
        actual, factor = series.iloc[-1], factors.iloc[-1]
        series = series / factors.loc[series.index]
        history, latest = series.iloc[:-1], series.iloc[-1]
        typical = history.median()
        if len(history) < MIN_HISTORY or typical <= 0:
            continue
        spread = (history - typical).abs() / typical
        segments.append((region, product, history, latest, typical, actual, factor, spread))
    # a short history gives a poor noise estimate, so blend it with all segments'
    pooled = pd.concat([s[-1] for s in segments]).median() if segments else 0.0
    found = []
    for region, product, history, latest, typical, actual, factor, spread in segments:
        noise = (spread.median() + pooled) / 2
        scale = typical * max(1.4826 * noise, 0.03)  # floor for near-constant history
        score = (latest - typical) / scale
        if abs(score) >= 4:
            found.append(Anomaly(
                segment=f"{region} / {product}"[:60], latest=actual,
                typical=typical * factor,
                score=round(score, 1), severity="high" if abs(score) >= 7 else "medium",
                reason=f"{actual:,.0f} against a typical {typical * factor:,.0f} "
                       f"over {len(history)} months"
                       + (" (adjusted for season)" if adjusted else "")))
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
