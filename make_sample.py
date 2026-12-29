"""Synthetic data with a planted problem: South sales of Kettle drop in June."""
import pandas as pd

rows = []
for m in range(1, 7):
    for region in ("North", "South"):
        for product, price, cost in (("Kettle", 1200, 800), ("Mixer", 3000, 2100)):
            units = 40 if (m, region, product) == (6, "South", "Kettle") else 100
            rows.append((pd.Timestamp(2026, m, 1) + pd.offsets.MonthEnd(0), region,
                         product, units, units * price, units * cost))
pd.DataFrame(rows, columns=["date", "region", "product", "units", "revenue", "cost"]).to_csv(
    "data/sample.csv", index=False)
