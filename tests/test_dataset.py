"""The eval dataset is part of the contract — validate its shape."""

import json
from pathlib import Path

DATASET = Path(__file__).resolve().parents[1] / "evals" / "dataset.jsonl"


def load_items():
    return [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_dataset_parses_and_has_items():
    items = load_items()
    assert len(items) >= 10


def test_every_item_is_a_well_formed_question():
    for item in load_items():
        assert isinstance(item["id"], str) and item["id"]
        assert isinstance(item["question"], str) and item["question"].endswith("?")


def test_in_scope_items_have_reference_and_targets():
    in_scope = [i for i in load_items() if not i.get("expected_abstention")]
    assert in_scope
    for item in in_scope:
        assert isinstance(item["reference_answer"], str) and len(item["reference_answer"]) > 40
        assert isinstance(item["must_retrieve"], list) and item["must_retrieve"]


def test_dataset_includes_out_of_scope_abstention_items():
    oos = [i for i in load_items() if i.get("expected_abstention")]
    # The guardrail can only be measured if there are unanswerable questions.
    assert len(oos) >= 3
    for item in oos:
        assert item["expected_abstention"] is True


def test_ids_are_unique():
    ids = [item["id"] for item in load_items()]
    assert len(ids) == len(set(ids))
