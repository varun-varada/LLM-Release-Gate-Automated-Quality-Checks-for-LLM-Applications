import json
from pathlib import Path

import pytest
import yaml

from release_gate.ci_report import publish

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(("code", "decision"), [("0", "PASS"), ("1", "FAIL"), ("2", "INCOMPLETE")])
def test_valid_gate_report_is_retained(tmp_path: Path, capsys: pytest.CaptureFixture[str], code: str,
                                       decision: str) -> None:
    candidate = tmp_path / "candidate.json"
    output = tmp_path / "report.json"
    candidate.write_text(json.dumps({
        "gate": {"decision": decision, "warnings": [], "blocking_rules": [], "regressions": []},
    }), encoding="utf-8")
    assert publish(candidate, output, code, "abc123") == 0
    published = json.loads(output.read_text(encoding="utf-8"))
    assert published["gate"]["decision"] == decision
    assert published["policy_commit"] == "abc123"
    assert f"LLM Release Gate: {decision}" in capsys.readouterr().out


@pytest.mark.parametrize("report", [None, "not JSON", '{"gate":{"decision":"PASS"}}'])
def test_missing_or_untrustworthy_report_is_incomplete(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                        report: str | None) -> None:
    candidate = tmp_path / "candidate.json"
    output = tmp_path / "report.json"
    if report is not None:
        candidate.write_text(report, encoding="utf-8")
    assert publish(candidate, output, "1", "abc123") == 2
    assert json.loads(output.read_text(encoding="utf-8"))["gate"]["decision"] == "INCOMPLETE"
    assert "LLM Release Gate: INCOMPLETE" in capsys.readouterr().out


def test_summary_contains_deltas_and_failed_cases_as_text(tmp_path: Path,
                                                         capsys: pytest.CaptureFixture[str]) -> None:
    case_id = "<div>|lead-2"
    candidate = tmp_path / "candidate.json"
    output = tmp_path / "report.json"
    candidate.write_text(json.dumps({
        "gate": {"decision": "FAIL", "blocking_rules": ["Critical case failed"], "warnings": [],
                 "metrics": {"sales_lead_recall": {"baseline": 1.0, "candidate": 0.5, "drop_pp": 50}},
                 "regressions": [{"id": case_id, "checks": ["category"]}]},
        "cases": [{"id": case_id, "critical": True, "status": "scored", "output": "<secret model output>",
                   "scores": {"schema_valid": True, "category_match": False, "field_matches": {"email": False}}},
                  {"id": "provider-case", "critical": False, "status": "target_error"}],
    }), encoding="utf-8")
    assert publish(candidate, output, "1", "abc123") == 0
    summary = capsys.readouterr().out
    assert "| Sales-lead recall | 100.00% | 50.00% | -50.00 pp |" in summary
    assert "&lt;div&gt;\\|lead-2 | Yes | category\\_match, field:email | category" in summary
    assert "provider-case | No | target\\_error" in summary
    assert "<secret model output>" not in summary


def test_workflow_uses_base_policy_and_preserves_failed_artifacts() -> None:
    workflow_file = ROOT / ".github" / "workflows" / "release-gate.yml"
    text = workflow_file.read_text(encoding="utf-8")
    workflow = yaml.safe_load(text)
    assert set(workflow["on"]) == {"pull_request"}
    assert workflow["permissions"] == {"contents": "read"}
    assert "secrets." not in text
    job = workflow["jobs"]["release-gate"]
    assert job["name"] == "LLM Release Gate"
    steps = job["steps"]
    checkouts = [step for step in steps if step.get("uses", "").startswith("actions/checkout@")]
    assert len(checkouts) == 2
    assert all(step["with"]["persist-credentials"] is False for step in checkouts)
    base_checkout = next(step for step in checkouts if step["with"]["path"] == "base-policy")
    assert base_checkout["with"]["ref"] == "${{ github.event.pull_request.base.sha }}"
    gate = next(step for step in steps if step.get("id") == "gate")
    assert "--baseline ../base-policy/baselines/heldout-v1.json" in gate["run"]
    assert "--rules ../base-policy/gate.yaml" in gate["run"]
    assert "--target fake" in gate["run"]
    assert 'exit "$gate_exit"' in gate["run"]
    for name in ("Write pull request job summary", "Upload gate report"):
        assert next(step for step in steps if step["name"] == name)["if"] == "${{ always() }}"
