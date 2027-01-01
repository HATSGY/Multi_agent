"""Deterministic analysis. Every number in a report comes from here."""
import re

import pandas as pd

REQUIRED = ["date", "region", "product", "units", "revenue"]
OPTIONAL = ["cost"]
MAX_ROWS = 200_000
MONEY = r"(?i)rs\.?|inr|[₹$€£\s]"


class DataError(ValueError):
    pass


def clean(text: str) -> str:
    """Strip characters that could form links, images or HTML in a report."""
    return " ".join(re.sub(r"[\[\]<>`]", "", text).split())


def to_number(col: pd.Series) -> pd.Series:
    """Parse money text, reading 1.200,50 style columns correctly."""
    if pd.api.types.is_numeric_dtype(col):
        return col
    raw = col.astype("string")
    marks = {"rupee": r"(?i)₹|\brs\b|\binr\b", "dollar": r"\$", "euro": "€", "pound": "£"}
    if sum(bool(raw.str.contains(m, na=False).any()) for m in marks.values()) > 1:
        raise DataError(f"Column {col.name!r} mixes currencies; convert it to one first")
    text = raw.str.replace(MONEY, "", regex=True)
    text = text.str.replace(r"^\((.+)\)$", r"-\1", regex=True)  # (500) means -500
    european = text.str.contains(r",\d{1,2}$|\.\d{3}\.|\.\d{3},", na=False).any()
    english = text.str.contains(r"\.\d{1,2}$|,\d{3},|,\d{3}\.", na=False).any()
    if european and english:
        raise DataError(f"Column {col.name!r} mixes 1,200.50 and 1.200,50 number styles")
    dotted = text[text.str.contains(".", regex=False, na=False)]
    if not european and not english and len(dotted) and dotted.str.fullmatch(
            r"-?[1-9]\d{0,2}\.\d{3}").all():
        raise DataError(f"Column {col.name!r} is ambiguous: 1.200 could mean 1.2 or 1200. "
                        "Export it without thousands separators")
    if european:
        text = text.str.replace(".", "", regex=False).str.replace(",", ".", regex=False)
    else:
        text = text.str.replace(",", "", regex=False)
    return pd.to_numeric(text, errors="coerce")


def prepare(raw: pd.DataFrame, mapping: dict[str, str],
            dayfirst: bool = False) -> tuple[pd.DataFrame, list[str]]:
    if len(raw) > MAX_ROWS:
        raise DataError(f"File has more than {MAX_ROWS:,} rows")
    missing = [c for c in REQUIRED if mapping.get(c) not in raw.columns]
    if missing:
        raise DataError(f"Map these columns: {', '.join(missing)}")
    cols = {mapping[c]: c for c in REQUIRED + OPTIONAL if mapping.get(c) in raw.columns}
    if len(cols) != len([c for c in REQUIRED + OPTIONAL if mapping.get(c) in raw.columns]):
        raise DataError("Each field needs its own column")
    df = raw[list(cols)].rename(columns=cols).copy()
    notes = []
    df["date"] = parse_dates(df["date"], dayfirst)
    for c in ("units", "revenue", "cost"):
        if c in df:
            df[c] = to_number(df[c])
    for c in ("region", "product"):
        df[c] = df[c].map(lambda v: clean(str(v))[:60] or None, na_action="ignore")
    before = len(df)
    if "cost" in df and df["cost"].isna().any():
        notes.append(f"{int(df['cost'].isna().sum())} rows have no cost; profit is not reported.")
        df = df.drop(columns="cost")
    df = df.dropna()
    if before - len(df):
        notes.append(f"Dropped {before - len(df)} rows with missing or invalid values.")
    if df.duplicated().any():
        notes.append(f"{int(df.duplicated().sum())} identical rows found and kept; check them.")
    if df.empty:
        raise DataError("No valid rows")
    last = df["date"].max()
    if not last.is_month_end:
        df = df[df["date"] < last.normalize().replace(day=1)]
        notes.append(f"Excluded {last:%B %Y}: data stops before month end. "
                     "If the month is complete, confirm that and run again.")
    if df["date"].dt.to_period("M").nunique() < 2:
        raise DataError("Need at least two complete months")
    if "cost" not in df:
        notes.append("No cost column, so profit is not reported.")
    return df, notes


def parse_dates(col: pd.Series, dayfirst: bool) -> pd.Series:
    if isinstance(col.dtype, pd.DatetimeTZDtype):
        return col.dt.tz_localize(None)  # keep the local calendar date
    if pd.api.types.is_datetime64_any_dtype(col):
        return col
    text = col.astype("string").str.strip()
    iso = text.str.match(r"\d{4}-").fillna(False).astype(bool)
    out = pd.Series(pd.NaT, index=col.index, dtype="datetime64[ns]")
    for mask, first in ((iso, False), (~iso, dayfirst)):
        if mask.any():
            out[mask] = pd.to_datetime(text[mask], errors="coerce", format="mixed",
                                       dayfirst=first)
    return out


def analyse(df: pd.DataFrame) -> dict[str, dict]:
    """Return facts keyed by ID: {label, value (display string), raw}."""
    month = df["date"].dt.to_period("M")
    prev, cur = sorted(month.unique())[-2:]
    if (cur - prev).n != 1:
        raise DataError("The last two months in the data are not consecutive")
    a, b = df[month == prev], df[month == cur]
    facts: dict[str, dict] = {}

    def add(key, label, raw, pct=False, name=""):
        value = f"{raw:+.1f}%" if pct else f"{raw:,.2f}"
        facts[key] = {"label": label, "value": value, "raw": float(raw), "name": name}

    r0, r1 = a["revenue"].sum(), b["revenue"].sum()
    add("REV_PREV", f"Revenue {prev}", r0)
    add("REV_CUR", f"Revenue {cur}", r1)
    add("REV_CHANGE", "Revenue change", r1 - r0)
    if r0 > 0:
        add("REV_PCT", "Revenue change percent", (r1 - r0) / r0 * 100, pct=True)
    if "cost" in df:
        add("PROFIT_PREV", f"Profit {prev}", r0 - a["cost"].sum())
        add("PROFIT_CUR", f"Profit {cur}", r1 - b["cost"].sum())

    # Volume / mix / price on products sold (positive units) in both months
    p = a.groupby("product")[["units", "revenue"]].sum()
    c = b.groupby("product")[["units", "revenue"]].sum()
    common = p[p.units > 0].index.intersection(c[c.units > 0].index)
    p0, c1 = p.loc[common], c.loc[common]
    if len(common):
        price0, price1 = p0.revenue / p0.units, c1.revenue / c1.units
        avg0 = p0.revenue.sum() / p0.units.sum()
        volume = (c1.units.sum() - p0.units.sum()) * avg0
        mix = (c1.units * price0).sum() - c1.units.sum() * avg0
        price = (c1.units * (price1 - price0)).sum()
        add("VOLUME", "Effect of units sold", volume)
        add("MIX", "Effect of product mix", mix)
        add("PRICE", "Effect of average selling price", price)
        add("OTHER", "Effect of new, dropped or returned-only products",
            (r1 - r0) - volume - mix - price)

    for dim, tag in (("region", "REG"), ("product", "PROD")):
        if set(df[dim]) == {"All"}:  # the file has no such column
            continue
        delta = b.groupby(dim)["revenue"].sum().sub(
            a.groupby(dim)["revenue"].sum(), fill_value=0).sort_values()
        for i, (name, d) in enumerate(delta[delta < 0].head(3).items(), 1):
            add(f"{tag}{i}", f"Revenue change, {dim} {str(name)[:40]!r}", d, name=str(name)[:40])
        if len(delta) and delta.iloc[-1] > 0:
            name = str(delta.index[-1])[:40]
            add(f"{tag}_UP1", f"Revenue change, {dim} {name!r}", delta.iloc[-1], name=name)
    return facts


def per_day(df: pd.DataFrame) -> dict[str, dict]:
    """Daily data only, so that a shorter month is not read as weaker sales."""
    month = df["date"].dt.to_period("M")
    prev, cur = sorted(month.unique())[-2:]
    d0 = df.loc[month == prev, "revenue"].sum() / prev.days_in_month
    d1 = df.loc[month == cur, "revenue"].sum() / cur.days_in_month
    rows = [("REV_DAY_PREV", f"Revenue per calendar day {prev}", d0, f"{d0:,.2f}"),
            ("REV_DAY_CUR", f"Revenue per calendar day {cur}", d1, f"{d1:,.2f}")]
    if d0 > 0:
        pct = (d1 - d0) / d0 * 100
        rows.append(("REV_DAY_PCT", "Change in revenue per calendar day", pct, f"{pct:+.1f}%"))
    return {key: {"label": label, "value": value, "raw": float(raw), "name": ""}
            for key, label, raw, value in rows}
