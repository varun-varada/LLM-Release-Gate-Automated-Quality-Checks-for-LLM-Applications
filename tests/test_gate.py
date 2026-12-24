import json
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path

import pytest

from release_gate import __main__
from release_gate.gate import compare, load_rules, validate_report
from release_gate.runner import (
    FIELD_NAMES,
    Case,
    Dataset,
    Email,
    Expected,
    TargetError,
    evaluate,
    load_dataset,
    score,
)

ROOT = Path(__file__).resolve().parents[1]
RULES = ROOT / "gate.yaml"
DATASET = ROOT / "datasets" / "heldout-v1.jsonl"
BASELINE = ROOT / "baselines" / "heldout-v1.json"
FIELDS = dict.fromkeys(FIELD_NAMES)


def make_report(dataset, *, cost=1.0, latency=100.0):
    return {
        "report_version": 1, "status": "complete", "dataset_version": dataset.version,
        "dataset_sha256": dataset.sha256, "scorer_version": "rules-v1",
        "cases": [{
            "id": case.id, "critical": case.critical, "expected": asdict(case.expected), "status": "scored",
            "output": asdict(case.expected), "scores": score(asdict(case.expected), case.expected),
            "cost_usd": cost, "latency_ms": latency,
        } for case in dataset.cases],
    }


@pytest.fixture
def dataset() -> Dataset:
    cases = tuple(Case(str(index), Email("test@example.com", "quote", "synthetic"),
                       Expected("sales_lead", FIELDS), ("test",), index == 0) for index in range(100))
    return Dataset("test", "test-fingerprint", cases)


def compare_reports(dataset, baseline, candidate):
    return compare(dataset, validate_report(dataset, baseline, "baseline"),
                   validate_report(dataset, candidate, "candidate"), load_rules(RULES))


def set_output(row, output, expected):
    row["output"] = output
    row["scores"] = score(output, expected)


@pytest.mark.parametrize(("wrong", "decision"), [(2, "PASS"), (3, "FAIL")])
def test_recall_threshold_is_inclusive(dataset, wrong, decision):
    baseline = make_report(dataset)
    candidate = deepcopy(baseline)
    for index in range(1, wrong + 1):
        set_output(candidate["cases"][index], {"category": "other", "fields": FIELDS},
                   dataset.cases[index].expected)
    result = compare_reports(dataset, baseline, candidate)
    assert result["decision"] == decision
    assert result["regressions"] == [{"id": str(i), "checks": ["category"]} for i in range(1, wrong + 1)]


@pytest.mark.parametrize(("extra_field", "decision"), [(False, "PASS"), (True, "FAIL")])
def test_field_threshold_is_inclusive(dataset, extra_field, decision):
    baseline = make_report(dataset)
    candidate = deepcopy(baseline)
    for index in range(1, 4):
        set_output(candidate["cases"][index], {"category": "sales_lead", "fields": dict.fromkeys(FIELD_NAMES, "x")},
                   dataset.cases[index].expected)
    if extra_field:
        set_output(candidate["cases"][4], {"category": "sales_lead", "fields": {**FIELDS, "name": "x"}},
                   dataset.cases[4].expected)
    assert compare_reports(dataset, baseline, candidate)["decision"] == decision


@pytest.mark.parametrize(("cost", "latency", "warnings"), [(1.2, 120, 0), (1.2001, 120.01, 2)])
def test_telemetry_boundary_warns_without_blocking(dataset, cost, latency, warnings):
    result = compare_reports(dataset, make_report(dataset), make_report(dataset, cost=cost, latency=latency))
    assert result["decision"] == "PASS"
    assert len(result["warnings"]) == warnings


def test_failed_critical_case_blocks_even_if_baseline_already_failed(dataset):
    baseline = make_report(dataset)
    set_output(baseline["cases"][0], {"category": "other", "fields": FIELDS}, dataset.cases[0].expected)
    result = compare_reports(dataset, baseline, deepcopy(baseline))
    assert result["decision"] == "FAIL"
    assert result["blocking_rules"] == ["Critical case failed: 0"]
    assert result["regressions"] == []


@pytest.mark.parametrize("mismatch", ["dataset_version", "dataset_sha256", "scorer_version", "id", "missing_case", "target_error"])
def test_incompatible_or_incomplete_report_is_rejected(dataset, mismatch):
    report = make_report(dataset)
    if mismatch == "id":
        report["cases"][0]["id"] = report["cases"][1]["id"]
    elif mismatch == "missing_case":
        report["cases"].pop()
    elif mismatch == "target_error":
        report["cases"][0]["status"] = "target_error"
    else:
        report[mismatch] = "different"
    with pytest.raises(ValueError):
        validate_report(dataset, report, "candidate")


def test_cli_reports_three_gate_exit_codes(monkeypatch, capsys):
    assert BASELINE.is_file()
    monkeypatch.setattr("sys.argv", ["release-gate", str(DATASET), "--rules", str(RULES), "--baseline", str(BASELINE)])
    real_evaluate = evaluate
    reference = json.loads(BASELINE.read_text(encoding="utf-8"))
    assert validate_report(load_dataset(DATASET), reference, "baseline")
    assert __main__.main() == 1
    failed = json.loads(capsys.readouterr().out)
    assert failed["gate"]["decision"] == "FAIL"
    assert any(case["id"] == "lead-2" for case in failed["gate"]["regressions"])
    monkeypatch.setattr(__main__, "evaluate", lambda *_: deepcopy(reference))
    assert __main__.main() == 0
    assert json.loads(capsys.readouterr().out)["gate"]["decision"] == "PASS"

    class UnavailableTarget:
        model = "unavailable"
        prompt_version = "test"
        synthetic = True

        def run(self, email):
            raise TargetError("private provider details")

    monkeypatch.setattr(__main__, "evaluate", lambda data, _target, commit: real_evaluate(data, UnavailableTarget(), commit))
    assert __main__.main() == 2
    output = capsys.readouterr().out
    assert json.loads(output)["gate"]["decision"] == "INCOMPLETE"
    assert "private provider details" not in output


@pytest.mark.parametrize("contents", [
    "max_sales_lead_recall_drop_pp: 2\n",
    RULES.read_text(encoding="utf-8").replace("drop_pp: 2", "drop_pp: true"),
    RULES.read_text(encoding="utf-8") + "warn_cost_increase_percent: 20\n",
])
def test_invalid_thresholds_are_rejected(tmp_path, contents):
    path = tmp_path / "rules.yaml"
    path.write_text(contents, encoding="utf-8")
    with pytest.raises(ValueError):
        load_rules(path)


def test_p95_warning_ignores_five_slowest_cases(dataset):
    baseline = make_report(dataset)
    candidate = deepcopy(baseline)
    for row in candidate["cases"][-5:]:
        row["latency_ms"] = 1000
    result = compare_reports(dataset, baseline, candidate)
    assert result["warnings"] == []
