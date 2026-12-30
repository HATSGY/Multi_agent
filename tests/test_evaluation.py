from evaluation.data import make_case, revenue_change
from evaluation.run import anomaly_scores, python_only, run


def test_cases_are_repeatable_and_planted():
    a, truth = make_case(3)
    assert a.equals(make_case(3)[0]) and truth["effect"] == -0.6
    assert revenue_change(a) != 0


def test_offline_floor():
    assert run(python_only, range(15))["numeric"] == 1
    assert anomaly_scores(range(15))["recall"] > 0.3
