import pandas as pd

from app.adapter import adapt, day_first, guess
from app.analysis import analyse


def test_different_column_names_work():
    raw = pd.DataFrame({"InvoiceDate": ["2026-05-03", "2026-06-30"], "Country": ["UK", "UK"],
                        "Description": ["Lamp", "Lamp"], "Quantity": [10, 4],
                        "Price": [2.5, 2.5]})
    df, notes = adapt(raw, guess(raw.columns), True)
    assert analyse(df)["REV_CHANGE"]["raw"] == -15


def test_only_date_and_amount():
    raw = pd.DataFrame({"Order Date": ["01/05/2026", "01/06/2026"], "Sales": ["1,000", "800"]})
    df, _ = adapt(raw, guess(raw.columns), True)
    assert analyse(df)["REV_CHANGE"]["raw"] == -200


def test_us_dates_detected():
    assert day_first(pd.Series(["05/31/2026"])) is False
