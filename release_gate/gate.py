import math
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path

import yaml

from release_gate.runner import SCORER_VERSION, Dataset, Scores, score

EXIT_CODES = {"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}


@dataclass(frozen=True)
class Rules:
    max_sales_lead_recall_drop_pp: Fraction
    max_field_accuracy_drop_pp: Fraction
    warn_cost_increase_percent: Fraction
    warn_p95_latency_increase_percent: Fraction


@dataclass(frozen=True)
class ScoredCase:
    scores: Scores
    cost_usd: float | None
    latency_ms: float | None


def optional_number(value: object) -> float | None:
    if value is None:
        return None
    if type(value) not in (int, float) or not isinstance(value, (int, float)):
        raise ValueError("Expected a finite nonnegative number")
    try:
        number = float(value)
    except OverflowError:
        raise ValueError("Expected a finite nonnegative number") from None
    if not math.isfinite(number) or number < 0:
        raise ValueError("Expected a finite nonnegative number")
    return number


def load_rules(path: Path) -> Rules:
    keys = ("max_sales_lead_recall_drop_pp", "max_field_accuracy_drop_pp",
            "warn_cost_increase_percent", "warn_p95_latency_increase_percent")
    text = path.read_text(encoding="utf-8")
    try:
        document = yaml.compose(text, Loader=yaml.SafeLoader)
        if not isinstance(document, yaml.MappingNode) or len(document.value) != len(keys):
            raise ValueError("Expected one setting for each gate threshold")
        rules = yaml.safe_load(text)
    except yaml.YAMLError:
        raise ValueError("Invalid YAML gate rules") from None
    if not isinstance(rules, dict) or set(rules) != set(keys):
        raise ValueError("Unexpected or missing gate rules")
    values = [optional_number(rules[key]) for key in keys]
    if any(value is None or value > 100 for value in values[:2]) or None in values:
        raise ValueError("Thresholds must be nonnegative; percentage-point thresholds must be at most 100")
    return Rules(*(Fraction(str(value)) for value in values))


def validate_report(dataset: Dataset, report: object, source: str) -> dict[str, ScoredCase]:
    if not isinstance(report, dict):
        raise ValueError(f"{source}: invalid report")
    expected_metadata = {
        "report_version": 1, "dataset_version": dataset.version, "dataset_sha256": dataset.sha256,
        "scorer_version": SCORER_VERSION,
    }
    for key, expected in expected_metadata.items():
        if report.get(key) != expected:
            raise ValueError(f"{source}: mismatched {key}")
    if report.get("status") != "complete":
        raise ValueError(f"{source}: run incomplete (missing result or target error)")
    rows = report.get("cases")
    if not isinstance(rows, list):
        raise ValueError(f"{source}: missing case results")
    expected_cases = {case.id: case for case in dataset.cases}
    results: dict[str, ScoredCase] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError(f"{source}: invalid case result")
        case_id = row["id"]
        if case_id not in expected_cases or case_id in results:
            raise ValueError(f"{source}: unknown or duplicate case ID {case_id}")
        case = expected_cases[case_id]
        if row.get("status") != "scored" or "output" not in row:
            raise ValueError(f"{source}: missing result or target error for {case_id}")
        if row.get("critical") is not case.critical or row.get("expected") != asdict(case.expected):
            raise ValueError(f"{source}: case metadata differs for {case_id}")
        scores = score(row["output"], case.expected)
        if row.get("scores") != scores:
            raise ValueError(f"{source}: missing or inconsistent scores for {case_id}")
        if "cost_usd" not in row or "latency_ms" not in row:
            raise ValueError(f"{source}: missing telemetry fields for {case_id}")
        cost, latency = optional_number(row["cost_usd"]), optional_number(row["latency_ms"])
        results[case_id] = ScoredCase(scores, None, None) if row.get("cache_hit") is True else ScoredCase(scores, cost, latency)
    if results.keys() != expected_cases.keys():
        missing = ", ".join(sorted(expected_cases.keys() - results.keys()))
        raise ValueError(f"{source}: missing case IDs: {missing}")
    return results


def quality(dataset: Dataset, cases: dict[str, ScoredCase]) -> tuple[Fraction, Fraction]:
    leads = [cases[case.id].scores for case in dataset.cases if case.expected.category == "sales_lead"]
    actionable = [cases[case.id].scores for case in dataset.cases
                  if case.expected.category in {"sales_lead", "support"}]
    if not leads:
        raise ValueError("Dataset needs at least one sales-lead case for recall")
    fields = [matched for entry in actionable for matched in entry["field_matches"].values()]
    return Fraction(sum(entry["category_match"] for entry in leads), len(leads)), Fraction(sum(fields), len(fields))


def telemetry(cases: dict[str, ScoredCase]) -> tuple[Fraction | None, Fraction | None]:
    costs = [Fraction(str(case.cost_usd)) for case in cases.values() if case.cost_usd is not None]
    timings = sorted(Fraction(str(case.latency_ms)) for case in cases.values() if case.latency_ms is not None)
    total_cost = sum(costs, Fraction(0)) if len(costs) == len(cases) else None
    p95 = timings[math.ceil(Fraction(95, 100) * len(timings)) - 1] if len(timings) == len(cases) else None
    return total_cost, p95


def failed_checks(scores: Scores) -> set[str]:
    if not scores["schema_valid"]:
        return {"schema", "category", *(f"field:{key}" for key in scores["field_matches"])}
    failures = {f"field:{key}" for key, match in scores["field_matches"].items() if not match}
    if not scores["category_match"]:
        failures.add("category")
    return failures


def compare(dataset: Dataset, baseline: dict[str, ScoredCase], candidate: dict[str, ScoredCase],
            rules: Rules) -> dict[str, object]:
    blocking: list[str] = []
    warnings: list[str] = []
    regressions = []
    metrics: dict[str, dict[str, float | None]] = {}
    for case in dataset.cases:
        failed = failed_checks(candidate[case.id].scores)
        worse = failed - failed_checks(baseline[case.id].scores)
        if worse:
            regressions.append({"id": case.id, "checks": sorted(worse)})
        if case.critical and failed:
            blocking.append(f"Critical case failed: {case.id}")
    base_recall, base_fields = quality(dataset, baseline)
    recall, fields = quality(dataset, candidate)
    for name, before, after, threshold in (
        ("sales_lead_recall", base_recall, recall, rules.max_sales_lead_recall_drop_pp),
        ("field_accuracy", base_fields, fields, rules.max_field_accuracy_drop_pp),
    ):
        drop = (before - after) * 100
        metrics[name] = {"baseline": float(before), "candidate": float(after), "drop_pp": float(drop)}
        if drop > threshold:
            blocking.append(f"{name} dropped {float(drop):.4g} percentage points (limit {float(threshold):g})")
    base_cost, base_latency = telemetry(baseline)
    cost, latency = telemetry(candidate)
    for name, base_value, value, limit in (
        ("cost_usd", base_cost, cost, rules.warn_cost_increase_percent),
        ("p95_latency_ms", base_latency, latency, rules.warn_p95_latency_increase_percent),
    ):
        metrics[name] = {"baseline": float(base_value) if base_value is not None else None,
                         "candidate": float(value) if value is not None else None}
        if base_value is not None and value is not None and value > base_value * (1 + limit / 100):
            warnings.append(f"{name} increased by more than {float(limit):g}%")
    return {"decision": "FAIL" if blocking else "PASS", "blocking_rules": blocking, "warnings": warnings,
            "regressions": regressions, "metrics": metrics}


def incomplete(reason: str) -> dict[str, object]:
    return {"decision": "INCOMPLETE", "blocking_rules": [reason], "warnings": [], "regressions": []}
