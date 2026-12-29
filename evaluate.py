"""Compare the pipeline with a single LLM call on planted problems.

Usage: python evaluate.py [cases]. The baseline runs only with Gemini configured.
"""
import json
import os
import random
import sys
import time

import pandas as pd
from pydantic import BaseModel

from app.analysis import OPTIONAL, REQUIRED, prepare
from app.graph import build
from app.llm import call_gemini


class Answer(BaseModel):
    revenue_change: float
    worst_region: str
    worst_product: str


def make_case(seed: int):
    rng = random.Random(seed)
    regions = ["North", "South", "East", "West", "Central"]
    products = ["Kettle", "Mixer", "Iron", "Toaster", "Fan", "Heater"]
    bad = (rng.choice(regions), rng.choice(products))
    rows = []
    for month in ("2026-05-31", "2026-06-30"):
        for r in regions:
            for i, p in enumerate(products):
                units = rng.randint(95, 105)
                if month.startswith("2026-06") and (r, p) == bad:
                    units = rng.randint(20, 40)
                price = 1000 
                rows.append((month, r, p, units, units * price, units * price * 0.7))
    df = pd.DataFrame(rows, columns=REQUIRED + OPTIONAL)
    total = df.groupby("date").revenue.sum()
    return df, Answer(revenue_change=total.iloc[1] - total.iloc[0],
                      worst_region=bad[0], worst_product=bad[1])


def score(got: Answer, truth: Answer) -> int:
    return (int(abs(got.revenue_change - truth.revenue_change) < 1)
            + int(got.worst_region.lower() == truth.worst_region.lower())
            + int(got.worst_product.lower() == truth.worst_product.lower()))


def pipeline(df):
    data, notes = prepare(df, {c: c for c in df.columns})
    r = build().invoke({"question": "Why did revenue fall?", "df": data, "notes": notes})
    f = r["facts"]
    answer = Answer(revenue_change=f["REV_CHANGE"]["raw"],
                    worst_region=f["REG1"]["name"], worst_product=f["PROD1"]["name"])
    return answer, r.get("tokens", 0)


def baseline(df):
    text, tokens = call_gemini(
        "From this sales data give the revenue change from May to June (June minus May), "
        "and the region and product with the largest revenue fall.\n" + df.to_csv(index=False),
        Answer)
    return Answer.model_validate_json(text), tokens


def main(cases: int = 10):
    systems = {"pipeline": pipeline}
    if os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL"):
        systems["single_llm"] = baseline
    results = {}
    for name, run in systems.items():
        correct = failed = tokens = 0
        start = time.perf_counter()
        for seed in range(cases):
            df, truth = make_case(seed)
            try:
                answer, used = run(df)
                correct += score(answer, truth)
                tokens += used
            except Exception as e:
                failed += 1
                print(f"{name} case {seed}: {type(e).__name__}", file=sys.stderr)
        results[name] = {"correct": f"{correct}/{cases * 3}", "failed_cases": failed,
                         "seconds": round(time.perf_counter() - start, 2), "tokens": tokens}
    print(json.dumps(results, indent=2))
    return results


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 10)