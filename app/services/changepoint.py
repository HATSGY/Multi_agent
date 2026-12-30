"""One lasting step in monthly revenue, as opposed to a steady trend or a single spike."""
import numpy as np
import pandas as pd

MIN_MONTHS = 8
MIN_SIDE = 3


def _sse(values: np.ndarray) -> float:
    return float(((values - values.mean()) ** 2).sum())


def change_point(monthly: pd.Series) -> dict | None:
    values = monthly.to_numpy(dtype=float)
    n = len(values)
    if n < MIN_MONTHS:
        return None
    k = min(range(MIN_SIDE, n - MIN_SIDE + 1),
            key=lambda i: _sse(values[:i]) + _sse(values[i:]))
    before, after = values[:k], values[k:]
    step = _sse(before) + _sse(after)
    x = np.arange(n)
    line = float(((values - np.polyval(np.polyfit(x, values, 1), x)) ** 2).sum())
    shift = after.mean() - before.mean()
    spread = np.sqrt(step / (n - 2))
    # a step must be large, explain the data, and fit clearly better than a straight line
    if (before.mean() <= 0 or abs(shift) < max(3 * spread, 0.1 * before.mean())
            or step > 0.4 * _sse(values) or step > 0.5 * line):
        return None
    return {"month": str(monthly.index[k]), "before": float(before.mean()),
            "after": float(after.mean()), "pct": float(shift / before.mean() * 100)}
