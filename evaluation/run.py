"""Compare plain Python, one LLM call and the multi-agent workflow.

python -m evaluation.run              offline, free, 60 cases
python -m evaluation.run --live 3     also 3 cases against Gemini (uses quota)
"""
import argparse
import json
import os
import time

from dotenv import load_dotenv
from pydantic import BaseModel

from app.agents.anomaly import find_anomalies
from app.analysis import analyse
from app.core.config import cost
from app.graph import build
from app.llm import call_gemini
from evaluation.data import make_case, make_seasonal_case, revenue_change
from evaluation.reviewer import reviewer_scores

QUESTION = "Why did sales change?"
KEYS = ("GEMINI_API_KEY", "TAVILY_API_KEY")


class Answer(BaseModel):
    revenue_change: float
    region: str
    product: str
    recommendation: str


def single_llm(df) -> tuple[Answer, int]:
    table = df.assign(date=df["date"].dt.strftime("%Y-%m")).to_csv(index=False)
    prompt = ("From this monthly sales data give the total revenue change from the previous "
              "month to the latest, the region and product with the biggest fall, and one "
              f"recommendation.\n{table}")
    text, tokens = call_gemini(prompt, Answer)
    return Answer.model_validate_json(text), tokens


def score(change: float, region: str, product: str, df, truth) -> dict:
    out = {"numeric": abs(change - revenue_change(df)) < 1}
    if truth["effect"] <= -0.3:  # only a clear fall has one right driver
        out["driver"] = (region, product) == (truth["region"], truth["product"])
    return out


def from_facts(facts: dict, df, truth) -> dict:
    return score(facts["REV_CHANGE"]["raw"], facts.get("REG1", {}).get("name", ""),
                 facts.get("PROD1", {}).get("name", ""), df, truth)


def python_only(df, truth) -> dict:
    return from_facts(analyse(df), df, truth)


def one_call(df, truth) -> dict:
    answer, tokens = single_llm(df)
    return {**score(answer.revenue_change, answer.region, answer.product, df, truth),
            "tokens": tokens}


def multi_agent(df, truth) -> dict:
    result = build().invoke({"question": QUESTION, "df": df, "notes": []})
    cited = [e for r in result["strategy"].recommendations for e in r.evidence]
    return {**from_facts(result["facts"], df, truth), "tokens": result.get("tokens", 0),
            "approved": result["approved"], "valid_evidence": set(cited) <= set(result["facts"]),
            "used_gemini": result["mode"] == "Gemini"}


def run(arm, seeds, pause: float = 0) -> dict:
    rows, errors, start = [], 0, time.perf_counter()
    for seed in seeds:
        df, truth = make_case(seed)
        began = time.perf_counter()
        try:
            row = arm(df, truth)
        except Exception as e:  # quota or bad output counts as a failed case
            errors += 1
            print(f"  case {seed} failed: {type(e).__name__}")
            continue
        row["seconds"] = time.perf_counter() - began
        rows.append(row)
        time.sleep(pause)
    keys = sorted({k for r in rows for k in r})
    out = {"cases": len(seeds), "errors": errors}
    for k in keys:
        values = [r[k] for r in rows if k in r]
        out[k] = round(sum(values) / len(values), 3)  # booleans become rates
    out["cost_per_case"] = cost(out.get("tokens", 0))
    out["total_seconds"] = round(time.perf_counter() - start, 1)
    return out


def anomaly_scores(seeds, maker=make_case) -> dict:
    """Precision and recall on the planted segment, split by size of the event."""
    false_alarms, caught, total = 0, {}, {}
    for seed in seeds:
        df, truth = maker(seed)
        flagged = {a.segment for a in find_anomalies(df)}
        target = f"{truth['region']} / {truth['product']}"
        effect = truth["effect"]
        false_alarms += len(flagged - {target}) if effect else len(flagged)
        if effect:
            total[effect] = total.get(effect, 0) + 1
            caught[effect] = caught.get(effect, 0) + (target in flagged)
    hits = sum(caught.values())
    return {"precision": round(hits / (hits + false_alarms), 3) if hits else 0.0,
            "recall": round(hits / sum(total.values()), 3),
            "recall_by_effect": {f"{e:+.0%}": round(caught[e] / total[e], 2) for e in total},
            "false_alarms": false_alarms}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=int, default=60)
    parser.add_argument("--live", type=int, default=0)
    args = parser.parse_args()
    load_dotenv()
    saved = {k: os.environ.pop(k) for k in KEYS if k in os.environ}
    seeds = range(args.cases)
    report = {"python_only": run(python_only, seeds),
              "multi_agent_rules": run(multi_agent, seeds),
              "anomaly_detection": anomaly_scores(seeds),
              "seasonal_anomalies": anomaly_scores(range(20), make_seasonal_case),
              "reviewer": reviewer_scores()}
    if args.live:
        if "GEMINI_API_KEY" not in saved or not os.getenv("GEMINI_MODEL"):
            parser.error("--live needs GEMINI_API_KEY and GEMINI_MODEL in .env")
        os.environ["GEMINI_API_KEY"] = saved["GEMINI_API_KEY"]
        live = [s for s in seeds if make_case(s)[1]["effect"] <= -0.3][:args.live]
        report["live_single_llm"] = run(one_call, live, pause=15)
        report["live_multi_agent"] = run(multi_agent, live, pause=30)
    text = json.dumps(report, indent=2)
    print(text)
    with open("evaluation/results.json", "w") as f:
        f.write(text)


if __name__ == "__main__":
    main()
