import io

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.adapter import adapt, guess, read_file
from app.agents.anomaly import find_anomalies
from app.analysis import DataError
from app.graph import build
from app.services.analytics import year_on_year
from app.services.changepoint import change_point
from app.services.segmentation import segment_customers
from evaluation.data import make_seasonal_case


def months(values):
    index = pd.period_range("2024-01", periods=len(values), freq="M")
    return pd.Series(values, index=index, dtype=float)


def parquet(table: pa.Table) -> io.BytesIO:
    buffer = io.BytesIO()
    pq.write_table(table, buffer)
    buffer.seek(0)
    buffer.name = "sales.parquet"
    return buffer


def test_parquet_matches_csv():
    csv = pd.read_csv("data/sample.csv", parse_dates=["date"])
    back = read_file(parquet(pa.Table.from_pandas(csv)))
    a, _ = adapt(csv, guess(csv.columns), True)
    b, _ = adapt(back, guess(back.columns), True)
    pd.testing.assert_frame_equal(a, b, check_dtype=False)


def test_parquet_decimals_and_time_zones():
    from decimal import Decimal
    dates = pd.to_datetime(["2026-05-31", "2026-06-30"]).tz_localize("Asia/Kolkata")
    table = pa.table({"date": pa.array(dates),
                      "sales": pa.array([Decimal("1.200"), Decimal("3.500")])})
    raw = read_file(parquet(table))
    df, _ = adapt(raw, guess(raw.columns), True)
    assert df["revenue"].tolist() == [1.2, 3.5]
    assert df["date"].dt.month.tolist() == [5, 6]


@pytest.mark.parametrize("setting, value", [
    ("app.adapter.MAX_ROWS", 1), ("app.core.config.MAX_UNZIPPED_BYTES", 1)])
def test_parquet_limits(monkeypatch, setting, value):
    monkeypatch.setattr(setting, value)
    with pytest.raises(DataError):
        read_file(parquet(pa.table({"sales": [1, 2]})))


def test_nested_parquet_is_refused():
    with pytest.raises(DataError):
        read_file(parquet(pa.table({"tags": [["a"], ["b"]]})))


def test_year_on_year():
    assert year_on_year(months([100] * 12)) is None
    result = year_on_year(months([100] * 12 + [150]))
    assert result["change"] == 50 and result["pct"] == 50


def test_change_point_finds_a_step_only():
    step = change_point(months([100, 101, 99, 100, 100, 150, 151, 149, 150, 150]))
    assert step["month"] == "2024-06" and step["pct"] == pytest.approx(50, abs=1)
    assert change_point(months(np.arange(12) * 10 + 100)) is None  # trend
    assert change_point(months([100] * 9 + [300])) is None  # spike
    assert change_point(months([100] * 12)) is None


def test_customer_segments():
    date = pd.to_datetime(["2026-05-31"] * 2 + ["2026-06-30"] * 2)
    result = segment_customers(pd.Series(date), pd.Series(["a", "b", "a", "c"]),
                               pd.Series([10, 20, 30, 40]))
    got = {s["segment"]: (s["customers"], s["revenue"]) for s in result["segments"]}
    assert got == {"new": (1, 40), "returning": (1, 30), "lapsed": (1, 20)}
    assert result["top_fifth_share"] == 40


def customer_file():
    return pd.DataFrame({
        "date": ["2026-05-31", "2026-05-31", "2026-06-30", "2026-06-30", "2026-07-03"],
        "customer id": ["alice@x.com", None, "alice@x.com", "bob@x.com", "carol@x.com"],
        "sales": [10, 20, 30, 40, 50]})


def test_workflow_reports_quality_and_segments_without_identities(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    raw = customer_file()
    out = build().invoke({"question": "Why?", "raw": raw, "mapping": guess(raw.columns)})
    assert out["facts"]["REV_PREV"]["raw"] == 30  # a blank customer keeps the sale
    assert out["customers"]["month"] == "2026-06"  # the incomplete July is left out
    assert out["customers"]["customers"] == 2
    assert out["quality"].missing == {"customer id": 1}
    assert "## Data quality" in out["report"] and "@" not in out["report"]


def test_quality_penalties_are_listed():
    raw = pd.DataFrame({"date": ["2026-05-31", "2026-06-30", "2026-06-30", "bad"],
                        "sales": [10, 20, 20, 5]})
    out = build().invoke({"question": "Why?", "raw": raw, "mapping": guess(raw.columns)})
    q = out["quality"]
    assert (q.rows_dropped, q.duplicates) == (1, 1)
    assert q.score == round(100 - sum(q.penalties.values())) < 60


def test_seasonal_peak_is_not_an_anomaly_but_a_real_fall_is():
    calm, _ = make_seasonal_case(0)
    assert find_anomalies(calm) == []
    fallen, truth = make_seasonal_case(1)
    found = find_anomalies(fallen)
    assert [a.segment for a in found] == [f"{truth['region']} / {truth['product']}"]
    assert "adjusted for season" in found[0].reason
