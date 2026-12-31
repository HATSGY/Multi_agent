"""Fails CI when a change makes measured quality worse than the committed results."""
import json
import logging

from app.core.logs import JsonFormatter
from app.graph import RUN_ID
from evaluation.data import make_case, make_seasonal_case
from evaluation.reviewer import reviewer_scores
from evaluation.run import anomaly_scores

with open("evaluation/results.json") as file:
    BASELINE = json.load(file)


def test_anomaly_detection_has_not_regressed():
    for name, seeds, maker in (("anomaly_detection", range(60), make_case),
                               ("seasonal_anomalies", range(20), make_seasonal_case)):
        now = anomaly_scores(seeds, maker)
        for metric in ("precision", "recall"):
            assert now[metric] >= BASELINE[name][metric], f"{name} {metric} fell"


def test_reviewer_has_not_regressed():
    now, before = reviewer_scores(), BASELINE["reviewer"]
    assert now["catch_rate"] >= before["catch_rate"]
    assert now["false_rejection_rate"] <= before["false_rejection_rate"]


def test_log_lines_are_json_without_error_messages():
    token = RUN_ID.set("9")
    try:
        raise ValueError("private row")
    except ValueError as error:
        record = logging.LogRecord("ops", 40, "", 0, "failed %s", ("here",),
                                   (ValueError, error, None))
    line = json.loads(JsonFormatter().format(record))
    RUN_ID.reset(token)
    assert (line["run_id"], line["message"], line["error"]) == ("9", "failed here", "ValueError")
    assert "private row" not in json.dumps(line)
