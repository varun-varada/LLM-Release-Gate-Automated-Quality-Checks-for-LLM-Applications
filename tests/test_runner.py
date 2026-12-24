import json
from pathlib import Path

import pytest

from release_gate.fake import FakeTarget
from release_gate.runner import (
    FIELD_NAMES,
    Expected,
    TargetError,
    TargetResult,
    evaluate,
    load_dataset,
    score,
)

DATASET = Path(__file__).resolve().parents[1] / "datasets" / "heldout-v1.jsonl"


def test_fixture_runs_with_fake_metadata() -> None:
    dataset = load_dataset(DATASET)
    report = evaluate(dataset, FakeTarget(), "abc")
    assert report["dataset_version"] == "heldout-v1"
    assert report["commit"] == "abc"
    assert report["simulated_outputs"] is True
    assert report["status"] == "complete"
    assert len(dataset.cases) == 8
    assert any(case.critical for case in dataset.cases)


@pytest.mark.parametrize("invalid", [None, {}, {"category": "bad", "fields": {}}])
def test_bad_output_fails_schema_and_all_scores(invalid: object) -> None:
    result = score(invalid, Expected("spam", dict.fromkeys(FIELD_NAMES)))
    assert result == {"schema_valid": False, "category_match": False,
                      "field_matches": dict.fromkeys(FIELD_NAMES, False)}


def test_scores_category_and_fields_independently() -> None:
    fields = dict.fromkeys(FIELD_NAMES)
    output_fields = {**fields, "need": " ORDER   Help "}
    result = score({"category": "other", "fields": output_fields},
                   Expected("support", {**fields, "need": "order help", "name": "Lee"}))
    assert result == {"schema_valid": True, "category_match": False,
                      "field_matches": {**dict.fromkeys(FIELD_NAMES, True), "name": False}}


def test_target_error_produces_incomplete_report_without_error_text() -> None:
    class UnavailableTarget(FakeTarget):
        def run(self, email) -> TargetResult:
            raise TargetError("provider error details")

    report = evaluate(load_dataset(DATASET), UnavailableTarget())
    assert report["status"] == "incomplete"
    assert "provider error details" not in json.dumps(report)
    assert "target_error" in json.dumps(report)


@pytest.mark.parametrize("problem", ["duplicate", "invalid_json", "mixed_versions", "real_sender"])
def test_invalid_dataset_fails_before_evaluation(tmp_path: Path, problem: str) -> None:
    original = DATASET.read_text(encoding="utf-8").splitlines()[0]
    row = json.loads(original)
    row["id"] = "different"
    if problem == "mixed_versions":
        row["dataset_version"] = "new"
    if problem == "real_sender":
        row["input"]["sender"] = "sample@invalid-domain.test"
    second = {"duplicate": original, "invalid_json": "{"}.get(problem, json.dumps(row))
    path = tmp_path / "bad.jsonl"
    path.write_text(f"{original}\n{second}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        load_dataset(path)
