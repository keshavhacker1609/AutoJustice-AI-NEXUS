from collections import Counter

import pytest

from evaluate import load, score
from services import category_model
from services.text_analysis import analyse, extract_entities, _extract_money


def test_category_model_trains():
    assert category_model.warm_up()


@pytest.mark.parametrize("split,category,risk,quality", [("dev", .94, .92, .96), ("holdout", .94, .94, .96), ("blind", .92, .90, .95), ("independent", .60, .70, .80)])
def test_accuracy_does_not_regress(split, category, risk, quality):
    c, errors = score(split)
    assert c["category"] / c["n"] >= category, errors
    assert c["risk"] / c["n"] >= risk, errors
    assert c["quality"] / c["n"] >= quality, errors
    assert c["real_rejected"] == 0, errors


def test_serious_complaints_are_never_graded_low():
    missed = [text for _, _, risk, _, text in load() if risk == "HIGH" and analyse(text).risk_level == "LOW"]
    assert missed == []


def test_training_data_excludes_measurement_sets():
    training = category_model.TRAINING_FILE.read_text(encoding="utf-8")
    assert not [t for s in ("final", "independent") for *_, t in load(s) if t in training]


@pytest.mark.parametrize("text,value,role", [
    ("Rs 45,000 was debited", 45000, "lost"), ("I invested 1.2 lakh", 120000, "lost"), ("₹2,10,000 निकाल लिए", 210000, "lost"),
    ("he is demanding Rs 30,000", 30000, "demanded"), ("I won a lottery of Rs 25 lakh", 2500000, "promised"), ("paid 11,500 advance", 11500, "lost")])
def test_amounts(text, value, role):
    money = _extract_money(text)
    assert [(m.value, m.role) for m in money] == [(value, role)]


@pytest.mark.parametrize("text", ["My number is 9876543210", "It happened in 2026", "The PIN code is 400001"])
def test_numbers_that_are_not_money(text):
    assert _extract_money(text) == []


def test_entities():
    e = extract_entities("Call +91 98765 43210, pay fraud.help@ybl or a@b.com, see https://x.example/a?b=1 and @bad_guy, UTR 412345678901 on 12 March 2026")
    assert e["contact_numbers"] == ["9876543210"]
    assert e["upi_ids"] == ["fraud.help@ybl"] and e["emails"] == ["a@b.com"]
    assert "@bad_guy" in e["handles"] and e["transaction_ids"] == ["412345678901"] and e["dates"] == ["12 March 2026"]


def test_words_inside_words_do_not_trigger_threats():
    r = analyse("I am a skilled worker and hackathon organiser. The occupied flat I booked on 3 March 2026 for Rs 9,000 does not exist.")
    assert "violent_threat" not in r.signals and r.risk_level == "MEDIUM"


def test_same_text_same_result():
    text = "Someone took Rs 20,000 from my account on 2 March 2026"
    assert Counter(str(analyse(text)) for _ in range(3)).most_common(1)[0][1] == 3


def test_no_struck_down_or_wrong_sections():
    from services import legal_reference as law
    every = " ".join(s for group in (*law.BASE_SECTIONS.values(), *law.SIGNAL_SECTIONS.values()) for s in group)
    assert "66A" not in every and "s.211" not in every and "s.94" not in every
