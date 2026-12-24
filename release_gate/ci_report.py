import argparse
import html
import json
import sys
from pathlib import Path
from typing import Any

EXPECTED_DECISION = {"0": "PASS", "1": "FAIL", "2": "INCOMPLETE"}
METRICS = (
    ("sales_lead_recall", "Sales-lead recall", "%"),
    ("field_accuracy", "Field accuracy", "%"),
    ("cost_usd", "Run cost", " USD"),
    ("p95_latency_ms", "p95 latency", " ms"),
)
CASE_LIMIT = 100


def plain_text(value: object) -> str:
    escaped = html.escape(" ".join(str(value).split())[:300])
    return "".join(f"\\{char}" if char in "\\`*_[]()|!~" else char for char in escaped)


def metric_cell(value: object, unit: str, *, delta: bool = False) -> str:
    if type(value) not in (float, int) or not isinstance(value, (int, float)):
        return "—"
    if unit == "%":
        return f"{value:+.2f} pp" if delta else f"{value * 100:.2f}%"
    return (f"{value:+.4g}" if delta else f"{value:.4g}") + unit


def gate_summary(report: dict[str, Any]) -> str:
    gate = report["gate"]
    lines = [f"## LLM Release Gate: {gate['decision']}", "",
             f"Base policy commit: `{plain_text(report['policy_commit'])}`", "",
             "Synthetic dataset and fake target.", ""]
    metrics = gate.get("metrics", {})
    if metrics:
        lines.extend(["| Metric | Baseline | Candidate | Change |", "| --- | ---: | ---: | ---: |"])
        for key, label, unit in METRICS:
            metric = metrics.get(key, {})
            baseline, candidate = metric.get("baseline"), metric.get("candidate")
            change = None
            if unit == "%" and metric.get("drop_pp") is not None:
                change = -metric["drop_pp"]
            elif baseline is not None and candidate is not None:
                change = candidate - baseline
            lines.append(f"| {label} | {metric_cell(baseline, unit)} | {metric_cell(candidate, unit)}"
                         f" | {metric_cell(change, unit, delta=True)} |")
        lines.append("")
    for key, title in (("blocking_rules", "Blocking rules"), ("warnings", "Warnings")):
        if gate.get(key):
            lines.extend([f"### {title}", "", *(f"- {plain_text(rule)}" for rule in gate[key]), ""])
    regressions = {row["id"]: row["checks"] for row in gate.get("regressions", [])}
    failed_cases = []
    for case in report.get("cases", []):
        scores = case.get("scores")
        if case.get("status") != "scored" or not isinstance(scores, dict):
            failures = [case.get("status", "missing result")]
        else:
            failures = [key for key in ("schema_valid", "category_match") if scores.get(key) is not True]
            failures.extend(f"field:{key}" for key, matched in scores.get("field_matches", {}).items() if not matched)
        if failures:
            case_id = case["id"]
            failed_cases.append((case_id, case["critical"], failures, regressions.get(case_id, [])))
    lines.extend(["### Failed cases", ""])
    if failed_cases:
        lines.extend(["| Case | Critical | Failed checks | Regressed checks |", "| --- | --- | --- | --- |"])
        for case_id, critical, failures, worse in failed_cases[:CASE_LIMIT]:
            lines.append(f"| {plain_text(case_id)} | {'Yes' if critical else 'No'}"
                         f" | {plain_text(', '.join(failures))} | {plain_text(', '.join(worse)) or '—'} |")
        if len(failed_cases) > CASE_LIMIT:
            lines.extend(["", f"Showing {CASE_LIMIT} of {len(failed_cases)} failed cases."])
    else:
        lines.append("No failed case details in this report.")
    lines.extend(["", "Download `release-gate-report` from the workflow run for the JSON report.", ""])
    return "\n".join(lines)


def publish(candidate: Path, output: Path, gate_exit_code: str, policy_commit: str) -> int:
    try:
        report = json.loads(candidate.read_text(encoding="utf-8"))
        decision = EXPECTED_DECISION.get(gate_exit_code)
        if decision is None or report["gate"]["decision"] != decision:
            raise ValueError("Gate decision did not match process exit")
        report["policy_commit"] = policy_commit
        summary = gate_summary(report)
        serialized = json.dumps(report, indent=2, allow_nan=False) + "\n"
    except (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
        report = {"status": "incomplete", "policy_commit": policy_commit,
                  "gate": {"decision": "INCOMPLETE",
                           "blocking_rules": ["No valid gate report matched the evaluation exit code."],
                           "warnings": [], "regressions": []}}
        summary = gate_summary(report)
        serialized = json.dumps(report, indent=2) + "\n"
        exit_code = 2
    else:
        exit_code = 0
    output.write_text(serialized, encoding="utf-8")
    sys.stdout.write(summary)
    return exit_code


def main() -> int:
    parser = argparse.ArgumentParser(description="Publish a gate report and write its Markdown job summary.")
    parser.add_argument("--candidate", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--gate-exit-code", required=True)
    parser.add_argument("--policy-commit", required=True)
    args = parser.parse_args()
    return publish(args.candidate, args.output, args.gate_exit_code, args.policy_commit)


if __name__ == "__main__":
    raise SystemExit(main())
