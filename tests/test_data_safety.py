"""Inputs that used to produce wrong figures without any warning."""
import io

import pandas as pd
import pytest

from app.adapter import adapt, ambiguous_dates, guess, read_file
from app.analysis import DataError, to_number


@pytest.mark.parametrize("values", [["1.200", "3.500"], ["$100", "€100"]])
def test_unclear_money_is_refused(values):
    with pytest.raises(DataError):
        to_number(pd.Series(values, name="revenue"))


def test_bracketed_amounts_are_negative():
    assert to_number(pd.Series(["(500)", "Rs. 1,200"])).tolist() == [-500, 1200]


def test_semicolon_file_keeps_number_text():
    file = io.BytesIO(b"date;sales\n2026-05-31;1.200\n2026-06-30;3.500\n")
    file.name = "eu.csv"
    with pytest.raises(DataError):
        to_number(read_file(file)["sales"])


@pytest.mark.parametrize("cost, kept", [(30, False), (3000, True)])
def test_unit_cost_is_not_summed_as_total_cost(cost, kept):
    raw = pd.DataFrame({"date": ["2026-05-31", "2026-06-30"], "quantity": [100, 100],
                        "price": [50, 50], "cost": [cost, cost]})
    table, _ = adapt(raw, guess(raw.columns), True)
    assert ("cost" in table) is kept


@pytest.mark.parametrize("dates, unclear", [
    (["06/07/2026", "07/07/2026"], True), (["31/07/2026", "01/08/2026"], False),
    (["2026-06-07"], False)])
def test_ambiguous_dates(dates, unclear):
    assert ambiguous_dates(pd.Series(dates)) is unclear
