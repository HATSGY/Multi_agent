"""One-month-ahead revenue forecast, chosen by rolling-origin backtest."""
import numpy as np
import pandas as pd

MIN_MONTHS = 6


def _trend(history: np.ndarray) -> float:
    recent = history[-12:]
    slope, intercept = np.polyfit(np.arange(len(recent)), recent, 1)
    return slope * len(recent) + intercept


MODELS = {
    "last value": lambda h: h[-1],  # the baseline any model has to beat
    "3-month average": lambda h: h[-3:].mean(),
    "linear trend": _trend,
}


def forecast(monthly: pd.Series) -> dict | None:
    values = monthly.to_numpy(dtype=float)
    if len(values) < MIN_MONTHS:
        return None
    models = dict(MODELS)
    if len(values) >= 24:
        models["same month last year"] = lambda h: h[-12]
    start = max(3, len(values) - 12, 12 if len(values) >= 24 else 0)
    actual = values[start:]
    scores = []
    maes: dict[str, float] = {}
    for name, model in models.items():
        # each prediction sees only earlier months, so nothing leaks from the future
        error = np.array([model(values[:i]) for i in range(start, len(values))]) - actual
        nonzero = actual != 0
        mape = np.mean(np.abs(error[nonzero] / actual[nonzero])) * 100 if nonzero.any() else None
        maes[name] = float(np.abs(error).mean())
        scores.append({"model": name, "MAE": maes[name],
                       "RMSE": float(np.sqrt((error ** 2).mean())),
                       "MAPE %": None if mape is None else float(mape)})
    best = min(maes, key=lambda name: round(maes[name], 2))
    return {"model": best, "next": max(0.0, float(models[best](values))),
            "scores": scores, "tested_months": len(actual)}
