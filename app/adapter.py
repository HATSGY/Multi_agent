"""Turns different sales files into the columns the analysis expects."""
import re

import pandas as pd

from app.analysis import MAX_ROWS, DataError, clean, parse_dates, to_number
from app.core import config
from app.services.segmentation import segment_customers

# first match wins; names are compared without spaces, case or punctuation
NAMES = {
    "date": "date invoicedate orderdate transactiondate salesdate billdate month",
    "region": "region country state zone territory market city store branch",
    "product": "product productname itemname item description productline category subcategory",
    "units": "units quantity qty unitssold quantityordered",
    "revenue": "revenue sales totalsales salesamount netsales totalamount amount total turnover",
    "price": "price unitprice priceperunit priceeach sellingprice rate",
    "cost": "cost totalcost cogs",
    "customer": "customer customerid customername clientid client clientname buyer",
}


def guess(columns) -> dict:
    keys = {re.sub(r"[^a-z0-9]", "", str(c).lower()): c for c in columns}
    return {field: next((keys[n] for n in names.split() if n in keys), None)
            for field, names in NAMES.items()}


def read_parquet(file) -> pd.DataFrame:
    import pyarrow as pa
    import pyarrow.parquet as pq

    parquet = pq.ParquetFile(file)
    meta = parquet.metadata
    if meta.num_rows > MAX_ROWS:
        raise DataError(f"File has more than {MAX_ROWS:,} rows")
    # a small file can unpack to gigabytes, so check the declared size first
    size = sum(meta.row_group(i).total_byte_size for i in range(meta.num_row_groups))
    if size > config.MAX_UNZIPPED_BYTES:
        raise DataError("Parquet file is too large when unpacked")
    if any(pa.types.is_nested(f.type) for f in parquet.schema_arrow):
        raise DataError("Nested Parquet columns are not supported; export a flat table")
    table = parquet.read()
    for i, field in enumerate(table.schema):
        if pa.types.is_decimal(field.type):  # text such as 1.200 would look ambiguous
            table = table.set_column(i, field.name, table.column(i).cast(pa.float64()))
    return table.to_pandas(date_as_object=False, ignore_metadata=True)


def check_text(file):
    """A .csv name proves nothing: refuse binary content."""
    file.seek(0)
    head = file.read()
    file.seek(0)
    if head.startswith((b"PK\x03\x04", b"%PDF", b"\x89PNG", b"MZ", b"\x7fELF")) or b"\0" in head:
        raise DataError("This is not a text CSV file (save UTF-16 files as UTF-8)")


def read_file(file) -> pd.DataFrame:
    if file.name.lower().endswith(".parquet"):
        return read_parquet(file)
    if file.name.lower().endswith("csv"):
        check_text(file)
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                file.seek(0)
                df = pd.read_csv(file, encoding=encoding, low_memory=False)
                if df.shape[1] == 1:  # probably ; or tab separated
                    file.seek(0)
                    # keep text, so to_number can judge 1.200 instead of pandas
                    df = pd.read_csv(file, encoding=encoding, sep=None, engine="python",
                                     dtype="string")
                return df
            except UnicodeDecodeError:
                continue
        raise DataError("Unknown text encoding")
    return join_sheets(pd.read_excel(file, sheet_name=None))


def join_sheets(book: dict) -> pd.DataFrame:
    """Joins sheets with the same columns, ignoring case and spaces; reports the rest."""
    used: list[pd.DataFrame] = []
    names: dict[str, str] = {}
    notes: list[str] = []

    def key(column):
        return " ".join(str(column).split()).casefold()

    for title, sheet in book.items():
        if not len(sheet):
            notes.append(f"Skipped sheet {clean(str(title))!r}: it has no rows.")
            continue
        keys = [key(c) for c in sheet.columns]
        if not used:
            names = dict(zip(keys, sheet.columns))
        if len(set(keys)) != len(keys) and used:
            notes.append(f"Skipped sheet {clean(str(title))!r}: two columns have the same name.")
        elif set(keys) != set(names):
            notes.append(f"Skipped sheet {clean(str(title))!r}: its columns differ from "
                         "the first sheet with data.")
        else:
            if used:
                sheet = sheet.rename(columns={c: names[key(c)] for c in sheet.columns})
            used.append(sheet)
    if not used:
        raise DataError("The workbook is empty")
    joined = pd.concat(used, ignore_index=True)
    joined.attrs = {"notes": notes}
    return joined


def day_first(col: pd.Series, default: bool = True) -> bool:
    parts = col.astype("string").str.extract(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]").dropna()
    if len(parts):
        first, second = parts[0].astype(int).max(), parts[1].astype(int).max()
        if first > 12:
            return True
        if second > 12:
            return False
    return default


def ambiguous_dates(col: pd.Series) -> bool:
    """True when 06/07/2026 style values fit both day-first and month-first."""
    if pd.api.types.is_datetime64_any_dtype(col):
        return False
    parts = col.astype("string").str.extract(r"^\s*(\d{1,2})[/.-](\d{1,2})[/.-]").dropna()
    if not len(parts):
        return False
    first, second = parts[0].astype(int), parts[1].astype(int)
    return bool(first.max() <= 12 and second.max() <= 12 and (first != second).any())


def merge_names(col: pd.Series) -> pd.Series:
    """'North', 'north ' and 'NORTH' are one name, shown in its commonest spelling."""
    # characters that could form links or HTML are stripped before names are compared
    text = col.astype("string").fillna("Unknown").map(lambda v: clean(v)[:60] or None,
                                                      na_action="ignore").astype("string")
    key = text.str.casefold()
    shown = text.groupby(key).agg(lambda names: names.value_counts().index[0])
    return key.map(shown).astype("string")


def adapt(raw: pd.DataFrame, mapping: dict, dayfirst: bool,
          last_month_complete: bool = False) -> tuple[pd.DataFrame, list[str]]:
    chosen = {k: v for k, v in mapping.items() if v in raw.columns}
    if "date" not in chosen:
        raise DataError("Choose the date column")
    if "revenue" not in chosen and not {"units", "price"} <= set(chosen):
        raise DataError("Choose a sales amount column, or both quantity and price")
    if len(set(chosen.values())) != len(chosen):
        raise DataError("Each field needs its own column")
    if len(raw) > MAX_ROWS:
        raise DataError(f"File has more than {MAX_ROWS:,} rows")
    notes: list[str] = list(raw.attrs.get("notes", []))
    repeats = int(raw.duplicated().sum())
    if repeats:
        notes.append(f"{repeats:,} identical rows found and kept; check them.")

    def number(field):
        return to_number(raw[chosen[field]])

    df = pd.DataFrame({"date": parse_dates(raw[chosen["date"]], dayfirst)})
    for field in ("region", "product"):
        if field in chosen:
            df[field] = merge_names(raw[chosen[field]])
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
    # kept aside: a blank customer must not remove a sale from the figures
    buyers = raw[chosen["customer"]] if "customer" in chosen else None

    if "cost" in df and "units" in chosen:
        # a row total below the price of one item, on multi-item rows, is a unit cost
        many = df[(df["units"] >= 5) & (df["revenue"] > 0) & (df["cost"] > 0)]
        if len(many) and (many["cost"] <= many["revenue"] / many["units"]).mean() > 0.9:
            notes.append("The cost column looks like cost per item, so profit is not "
                         "reported. Map a column holding the total cost of each row.")
            df = df.drop(columns="cost")
    if "cost" in df and df["cost"].isna().any():
        notes.append(f"{int(df['cost'].isna().sum())} rows have no cost; profit is not reported.")
        df = df.drop(columns="cost")
    before = len(df)
    df = df.dropna()
    dropped = before - len(df)
    if dropped:
        notes.append(f"Dropped {dropped:,} rows with missing or invalid values.")
    if df.empty:
        raise DataError("No valid rows. Check the column mapping and date format.")
    last = df["date"].max()
    monthly = (df["date"].dt.day == 1).all()  # one row per month, dated on the 1st
    if not last.is_month_end and (monthly or last_month_complete):
        df.loc[df["date"] == last, "date"] = last.normalize() + pd.offsets.MonthEnd(0)
        notes.append(f"Treated {last:%B %Y} as a complete month "
                     + ("(monthly data)." if monthly else "as you confirmed."))
    daily = not monthly and df["date"].dt.normalize().groupby(
        df["date"].dt.to_period("M")).nunique().median() >= 15
    last = df["date"].max()
    if not last.is_month_end:
        df = df[df["date"] < last.normalize().replace(day=1)]
        notes.append(f"Excluded {last:%B %Y}: data stops before month end. "
                     "If the month is complete, confirm that and run again.")
    if df["date"].dt.to_period("M").nunique() < 2:
        raise DataError("Need at least two complete months")
    if "cost" not in df:
        notes.append("No cost column, so profit is not reported.")
    customers = None
    if buyers is not None:
        customers = segment_customers(df["date"], buyers.loc[df.index], df["revenue"])
        notes.append("Customer segments use this file only: 'new' means not seen earlier in it.")
    # one row per month, region and product keeps large files fast
    keys = [df["date"].dt.to_period("M").rename("month"), "region", "product"]
    how = {c: "max" if c == "date" else "sum" for c in df.columns
           if c not in ("region", "product")}
    out = df.groupby(keys).agg(how).reset_index().drop(columns="month")
    out.attrs = {"dropped": dropped, "duplicates": repeats, "customers": customers,
                 "daily": bool(daily)}
    return out, notes
