"""Synthetic sales files with a known planted event in the latest month."""
import numpy as np
import pandas as pd

REGIONS = ["North", "South", "West"]
PRODUCTS = ["Kettle", "Mixer", "Toaster"]
EFFECTS = [0.0, -0.15, -0.30, -0.60, 0.60]  # 0 means nothing happened


def make_case(seed: int) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    effect = EFFECTS[seed % len(EFFECTS)]
    noise = [0.01, 0.05, 0.10][seed // len(EFFECTS) % 3]
    months = pd.date_range("2025-01-31", periods=int(rng.integers(8, 19)), freq="ME")
    target = (str(rng.choice(REGIONS)), str(rng.choice(PRODUCTS)))
    base = {(r, p): (int(rng.integers(80, 200)), int(rng.integers(500, 3000)))
            for r in REGIONS for p in PRODUCTS}
    rows = []
    for month in months:
        for (region, product), (units, price) in base.items():
            sold = units * (1 + rng.normal(0, noise))
            if month == months[-1] and (region, product) == target:
                sold *= 1 + effect
            rows.append((month, region, product, round(sold), round(sold) * price))
    df = pd.DataFrame(rows, columns=["date", "region", "product", "units", "revenue"])
    return df, {"effect": effect, "noise": noise, "region": target[0], "product": target[1]}


def revenue_change(df: pd.DataFrame) -> float:
    """Ground truth in plain Python, independent of the code under test."""
    totals: dict = {}
    for date, revenue in zip(df["date"], df["revenue"]):
        totals[date] = totals.get(date, 0) + revenue
    last, previous = sorted(totals)[::-1][:2]
    return float(totals[last] - totals[previous])


def make_seasonal_case(seed: int) -> tuple[pd.DataFrame, dict]:
    """Three years with a December peak. Every second file plants a fall in the last December."""
    rng = np.random.default_rng(1000 + seed)
    months = pd.date_range("2024-01-31", periods=36, freq="ME")
    target = (str(rng.choice(REGIONS)), str(rng.choice(PRODUCTS)))
    effect = -0.4 if seed % 2 else 0.0
    base = {(r, p): (int(rng.integers(80, 200)), int(rng.integers(500, 3000)))
            for r in REGIONS for p in PRODUCTS}
    rows = []
    for month in months:
        season = 1.6 if month.month == 12 else 1.0
        for (region, product), (units, price) in base.items():
            sold = units * season * (1 + rng.normal(0, 0.05))
            if month == months[-1] and (region, product) == target:
                sold *= 1 + effect
            rows.append((month, region, product, round(sold), round(sold) * price))
    df = pd.DataFrame(rows, columns=["date", "region", "product", "units", "revenue"])
    return df, {"effect": effect, "region": target[0], "product": target[1]}
