"""Turns different sales files into the columns the analysis expects."""
import re

import pandas as pd

from app.analysis import MAX_ROWS, DataError, parse_dates, to_number

# first match wins; names are compared without spaces, case or punctuation
NAMES = {
    "date": "date invoicedate orderdate transactiondate salesdate billdate month",
    "region": "region country state zone territory market city store branch",
    "product": "product productname itemname item description productline category subcategory",
    "units": "units quantity qty unitssold quantityordered",
    "revenue": "revenue sales totalsales salesamount netsales totalamount amount total turnover",
    "price": "price unitprice priceperunit priceeach sellingprice rate",
    "cost": "cost totalcost cogs",
}


def guess(columns) -> dict:
    keys = {re.sub(r"[^a-z0-9]", "", str(c).lower()): c for c in columns}
    return {field: next((keys[n] for n in names.split() if n in keys), None)
            for field, names in NAMES.items()}


def read_file(file) -> pd.DataFrame:
    if file.name.lower().endswith("csv"):
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                file.seek(0)
                df = pd.read_csv(file, encoding=encoding, low_memory=False)
                if df.shape[1] == 1:  # probably ; or tab separated
                    file.seek(0)
                    df = pd.read_csv(file, encoding=encoding, sep=None, engine="python")
                return df
            except UnicodeDecodeError:
                continue
        raise DataError("Unknown text encoding")
    sheets = [s for s in pd.read_excel(file, sheet_name=None).values() if len(s)]
    if not sheets:
        raise DataError("The workbook is empty")
    # join yearly sheets that share the same columns; ignore other tabs
    return pd.concat([s for s in sheets if list(s.columns) == list(sheets[0].columns)],
                     ignore_index=True)


def day_first(col: pd.Series, default: bool = True) -> bool:
    parts = col.astype("string").str.extract(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]").dropna()
    if len(parts):
        first, second = parts[0].astype(int).max(), parts[1].astype(int).max()
        if first > 12:
            return True
        if second > 12:
            return False
    return default


def adapt(raw: pd.DataFrame, mapping: dict, dayfirst: bool) -> tuple[pd.DataFrame, list[str]]:
    chosen = {k: v for k, v in mapping.items() if v in raw.columns}
    if "date" not in chosen:
        raise DataError("Choose the date column")
    if "revenue" not in chosen and not {"units", "price"} <= set(chosen):
        raise DataError("Choose a sales amount column, or both quantity and price")
    if len(set(chosen.values())) != len(chosen):
        raise DataError("Each field needs its own column")
    if len(raw) > MAX_ROWS:
        raise DataError(f"File has more than {MAX_ROWS:,} rows")
    notes: list[str] = []
    repeats = int(raw.duplicated().sum())
    if repeats:
        notes.append(f"{repeats:,} identical rows found and kept; check them.")

    def number(field):
        return to_number(raw[chosen[field]])

    df = pd.DataFrame({"date": parse_dates(raw[chosen["date"]], dayfirst)})
    for field in ("region", "product"):
        if field in chosen:
            df[field] = raw[chosen[field]].astype("string").str.strip().fillna("Unknown")
        else:
            df[field] = "All"
            notes.append(f"No {field} column found, so there is no {field} breakdown.")
    if "units" in chosen:
        df["units"] = number("units")
    else:
        df["units"] = 1
        notes.append("No quantity column: each row counts as one unit, so ignore "
                     "volume, mix and price effects.")
    if "revenue" in chosen:
        df["revenue"] = number("revenue")
    else:
        df["revenue"] = df["units"] * number("price")
        notes.append("Revenue was calculated as quantity times price.")
    if "cost" in chosen:
        df["cost"] = number("cost")

    if "cost" in df and df["cost"].isna().any():
        notes.append(f"{int(df['cost'].isna().sum())} rows have no cost; profit is not reported.")
        df = df.drop(columns="cost")
    before = len(df)
    df = df.dropna()
    if len(df) < before:
        notes.append(f"Dropped {before - len(df):,} rows with missing or invalid values.")
    if df.empty:
        raise DataError("No valid rows. Check the column mapping and date format.")
    last = df["date"].max()
    month_end = last.normalize() + pd.offsets.MonthEnd(0)
    if (df["date"].dt.day == 1).all() or (month_end - last.normalize()).days <= 2:
        df.loc[df["date"] == last, "date"] = month_end
        notes.append(f"Treated {last:%B %Y} as a complete month; check that it is.")
    # one row per month, region and product keeps large files fast
    keys = [df["date"].dt.to_period("M").rename("month"), "region", "product"]
    how = {c: "max" if c == "date" else "sum" for c in df.columns
           if c not in ("region", "product")}
    return df.groupby(keys).agg(how).reset_index().drop(columns="month"), notes
