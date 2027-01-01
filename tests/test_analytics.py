import numpy as np
import pandas as pd

from app.agents.anomaly import find_anomalies
from app.services.analytics import analyse_history, monthly_revenue, seasonality, trend
from app.services.forecasting import forecast


def series(values):
    return pd.Series(values, index=pd.period_range("2023-01", periods=len(values), freq="M"),
                     dtype=float)


def test_forecast_picks_trend_on_a_straight_line():
    f = forecast(series(np.arange(10) * 10 + 100))
    assert f["model"] == "linear trend" and abs(f["next"] - 200) < 1e-6


def test_short_history():
    assert forecast(series([1, 2, 3])) is None
    assert "needs 24" in seasonality(series([1, 2, 3]))


def test_seasonality_and_seasonal_forecast():
    values = series(([100] * 11 + [200]) * 3)
    assert "December" in seasonality(values)
    assert forecast(values)["model"] == "same month last year"


def test_trend_and_missing_months():
    assert "falling" in trend(series([100, 90, 80, 70]))
    df = pd.DataFrame({"date": pd.to_datetime(["2026-01-31", "2026-03-31"]), "revenue": [1, 1]})
    assert monthly_revenue(df).isna().tolist() == [False, True, False]


def test_missing_months_are_not_read_as_zero_sales():
    dates = pd.date_range("2025-01-31", periods=12, freq="ME").delete([2, 3])
    df = pd.DataFrame({"date": dates, "revenue": 1000.0, "units": 10,
                       "region": "N", "product": "K"})
    out = analyse_history(df)
    assert "flat" in out["trend"] and "No data for 2 month(s)" in out["trend"]
    assert out["forecast"]["next"] == 1000
    assert all(score["MAE"] < 1e-6 for score in out["forecast"]["scores"])
    assert find_anomalies(df) == []
