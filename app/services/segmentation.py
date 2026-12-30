"""Customer lifecycle segments for the latest month. Only totals leave this module."""
import pandas as pd


def segment_customers(date: pd.Series, customer: pd.Series, revenue: pd.Series) -> dict | None:
    df = pd.DataFrame({"month": date.dt.to_period("M"),
                       "customer": customer.astype("string").str.strip(),
                       "revenue": revenue}).dropna()
    df = df[df["customer"] != ""]
    if df.empty or df["month"].nunique() < 2:
        return None
    last = df["month"].max()
    now = df[df["month"] == last].groupby("customer")["revenue"].sum()
    before = df[df["month"] == last - 1].groupby("customer")["revenue"].sum()
    earlier = set(df.loc[df["month"] < last, "customer"])
    returning = now[now.index.isin(earlier)]
    new = now[~now.index.isin(earlier)]
    lapsed = before[~before.index.isin(now.index)]
    totals = df.groupby("customer")["revenue"].sum().sort_values(ascending=False)
    top = totals.iloc[:max(1, -(-len(totals) // 5))]  # top fifth, rounded up
    return {
        "month": str(last), "customers": int(len(totals)),
        "segments": [
            {"segment": "new", "customers": int(len(new)), "revenue": float(new.sum())},
            {"segment": "returning", "customers": int(len(returning)),
             "revenue": float(returning.sum())},
            {"segment": "lapsed", "customers": int(len(lapsed)),
             "revenue": float(lapsed.sum())}],
        "top_fifth_share": round(float(top.sum() / totals.sum() * 100), 1)
        if totals.sum() > 0 else None,
    }
