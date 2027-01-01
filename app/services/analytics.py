"""Trend, seasonality, performance and correlation. Plain pandas, no LLM."""
import numpy as np
import pandas as pd

from app.schemas import Analytics
from app.services.changepoint import change_point
from app.services.forecasting import forecast


def monthly_revenue(df: pd.DataFrame) -> pd.Series:
    total = df.groupby(df["date"].dt.to_period("M"))["revenue"].sum()
    # a month with no rows is unknown, not a month with no sales, so it stays empty
    return total.reindex(pd.period_range(total.index.min(), total.index.max()))


def since_last_gap(monthly: pd.Series) -> pd.Series:
    """The unbroken run of months that ends with the latest one."""
    gaps = np.flatnonzero(monthly.isna().to_numpy())
    return monthly.iloc[gaps[-1] + 1:] if len(gaps) else monthly


def gap_note(monthly: pd.Series) -> str:
    missing = [str(m) for m in monthly[monthly.isna()].index]
    if not missing:
        return ""
    shown = ", ".join(missing[:6]) + (" and others" if len(missing) > 6 else "")
    return (f" No data for {len(missing)} month(s): {shown}. "
            "They are left out, not counted as zero.")


def trend(monthly: pd.Series) -> str:
    recent = monthly.iloc[-12:]
    known = recent.notna().to_numpy()
    if known.sum() < 4 or recent.mean() <= 0:
        return "Not enough history for a trend."
    # x keeps each month's real position, so a gap still counts as elapsed time
    slope = np.polyfit(np.flatnonzero(known), recent.to_numpy(float)[known], 1)[0]
    percent = slope / recent.mean() * 100
    word = "rising" if percent > 1 else "falling" if percent < -1 else "flat"
    return f"Revenue is {word}: {percent:+.1f}% a month over {known.sum()} months of data."


def seasonality(monthly: pd.Series) -> str:
    if monthly.count() < 24:
        return f"Seasonality needs 24 months of data; this file has {monthly.count()}."
    detrended = monthly / monthly.rolling(12, center=True, min_periods=12).mean()
    index = detrended.groupby(detrended.index.month).mean().dropna()
    if index.empty:
        return "Seasonality could not be estimated."
    month = {i: pd.Timestamp(2000, i, 1).month_name() for i in (index.idxmax(), index.idxmin())}
    return (f"Strongest month is {month[index.idxmax()]} ({index.max():.2f}x trend), "
            f"weakest {month[index.idxmin()]} ({index.min():.2f}x).")


def performance(df: pd.DataFrame, by: str) -> list[dict]:
    """Latest month against the one before, with each group's share."""
    month = df["date"].dt.to_period("M")
    last = month.max()
    now = df[month == last].groupby(by)["revenue"].sum()
    before = df[month == last - 1].groupby(by)["revenue"].sum()
    names = now.index.union(before.index)
    now, before = now.reindex(names, fill_value=0), before.reindex(names, fill_value=0)
    return [{by: n, "revenue": float(now[n]),
             "share %": round(float(now[n] / now.sum() * 100), 1) if now.sum() else 0.0,
             "change": float(now[n] - before[n])}
            for n in now.sort_values(ascending=False).index]


def price_volume_correlation(df: pd.DataFrame) -> list[str]:
    """Correlates month-to-month changes, so a shared trend does not fake a link."""
    if "units" not in df:
        return []
    lines = []
    for product, group in df.groupby("product"):
        m = group.groupby(group["date"].dt.to_period("M"))[["units", "revenue"]].sum()
        m = m[m["units"] > 0]
        changes = pd.DataFrame({"price": m["revenue"] / m["units"],
                                "units": m["units"]}).pct_change().dropna()
        if len(changes) < 8 or (changes.std() < 1e-9).any():
            continue
        r = changes["price"].corr(changes["units"])
        if abs(r) >= 0.6:
            lines.append(f"{product}: price and units moved "
                         f"{'together' if r > 0 else 'in opposite directions'} (r = {r:.2f}, "
                         f"{len(changes)} changes). This is not proof of cause.")
    return lines[:5]


def year_on_year(monthly: pd.Series) -> dict | None:
    if len(monthly) < 13 or pd.isna(monthly.iloc[-13]):
        return None
    current, past = float(monthly.iloc[-1]), float(monthly.iloc[-13])
    return {"month": str(monthly.index[-1]), "compared_with": str(monthly.index[-13]),
            "current": current, "previous": past, "change": current - past,
            "pct": (current - past) / past * 100 if past > 0 else None}


def analyse_history(df: pd.DataFrame) -> Analytics:
    monthly = monthly_revenue(df)
    totals = df.groupby(df["date"].dt.to_period("M"))[
        [c for c in ("revenue", "cost") if c in df]].sum()
    series = [{"month": str(m), "revenue": float(r["revenue"]),
               **({"profit": float(r["revenue"] - r["cost"])} if "cost" in totals else {})}
              for m, r in totals.iterrows()]
    recent = since_last_gap(monthly)  # forecast and step detection need unbroken months
    return {"monthly": series, "trend": trend(monthly) + gap_note(monthly), "seasonality": seasonality(monthly),
            "forecast": forecast(recent),
            "regions": performance(df, "region"), "products": performance(df, "product"),
            "correlations": price_volume_correlation(df),
            "year_on_year": year_on_year(monthly), "change_point": change_point(recent)}


def report_lines(a: Analytics) -> list[str]:
    lines = ["", "## Trends and forecast", "", f"- {a['trend']}", f"- {a['seasonality']}"]
    f = a["forecast"]
    if f:
        mae = next(s["MAE"] for s in f["scores"] if s["model"] == f["model"])
        lines.append(f"- Next month, all revenue: about {f['next']:,.0f} ({f['model']}). "
                     f"Backtest MAE {mae:,.0f} over {f['tested_months']} months. The model was "
                     "picked on those months, so expect real error to be higher.")
    else:
        lines.append("- Forecast needs at least 6 unbroken months of data.")
    yoy = a["year_on_year"]
    if yoy:
        percent = "" if yoy["pct"] is None else f" ({yoy['pct']:+.1f}%)"
        lines.append(f"- Year on year, {yoy['month']} against {yoy['compared_with']}: "
                     f"{yoy['change']:+,.0f}{percent}.")
    shift = a["change_point"]
    if shift:
        lines.append(f"- Lasting shift from {shift['month']}: average monthly revenue moved "
                     f"{shift['pct']:+.1f}%. This does not say why.")
    return lines + [f"- {c}" for c in a["correlations"]]
