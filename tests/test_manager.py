from app.manager import focus_facts

FACTS = {"REV_CHANGE": 1, "REG1": 2, "PROD1": 3, "PROFIT_CUR": 4}


def test_single_topic_narrows_facts():
    focus, facts = focus_facts("Which region fell?", FACTS)
    assert focus == "region" and set(facts) == {"REV_CHANGE", "REG1"}


def test_unclear_question_keeps_everything():
    assert focus_facts("Which product and region fell?", FACTS) == ("overall", FACTS)
    assert focus_facts("Why?", FACTS) == ("overall", FACTS)


def test_missing_data_keeps_everything():
    assert focus_facts("How is profit?", {"REV_CHANGE": 1})[0] == "overall"