import argparse
import json
import os
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

from release_gate.fake import BrokenFakeTarget, FakeTarget
from release_gate.gate import (
    EXIT_CODES,
    compare,
    incomplete,
    load_rules,
    validate_report,
)
from release_gate.runner import Dataset, evaluate, load_dataset, unique_object


def evaluate_groq(dataset: Dataset, args: argparse.Namespace) -> dict[str, object]:
    import httpx

    from release_gate.groq import (
        MAX_COMPLETION_TOKENS,
        MAX_INPUT_TOKENS,
        MODEL,
        REQUEST_INTERVAL,
        Budget,
        GroqTarget,
    )

    if not args.approve_provider_calls:
        raise ValueError("Run --estimate and obtain approval before supplying --approve-provider-calls")
    try:
        budget = Budget(Decimal(args.max_cost_usd))
    except (InvalidOperation, TypeError):
        raise ValueError("Set --max-cost-usd to the approved USD limit") from None
    key = os.getenv("GROQ_API_KEY", "").strip()
    if not key:
        raise ValueError("Set GROQ_API_KEY locally or in the reviewed CI environment")
    with httpx.Client(follow_redirects=False) as client:
        target = GroqTarget(client, key, budget, None if args.no_cache else args.cache_dir)
        report = evaluate(dataset, target, args.commit)
    report["provider"] = "groq"
    report["settings"] = {
        "cache_bypassed": args.no_cache, "request_interval_seconds": REQUEST_INTERVAL, "model": MODEL,
        "max_input_tokens": MAX_INPUT_TOKENS, "max_completion_tokens": MAX_COMPLETION_TOKENS,
    }
    report["spending"] = budget.report()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a synthetic triage dataset and optionally compare to a baseline.")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path, help="Write JSON to a new file instead of stdout")
    parser.add_argument("--commit", help="Commit SHA to record in the report")
    parser.add_argument("--baseline", type=Path, help="Reviewed JSON report to compare with")
    parser.add_argument("--rules", type=Path, help="YAML gate rules")
    parser.add_argument("--target", choices=("fake", "broken", "groq"), default="fake", help="Select the evaluation target")
    parser.add_argument("--estimate", action="store_true", help="Print the Groq spend ceiling without any network calls")
    parser.add_argument("--max-cost-usd", help="Approved per-run USD limit for provider calls")
    parser.add_argument("--approve-provider-calls", action="store_true", help="Confirm authorization for the stated budget")
    parser.add_argument("--cache-dir", type=Path, default=Path(".release-gate-cache"))
    parser.add_argument("--no-cache", action="store_true", help="Bypass both cache reads and writes")
    args = parser.parse_args()
    real = args.target == "groq"
    if (args.baseline is None) != (args.rules is None):
        parser.error("--baseline and --rules must be provided together")
    if not real and (args.estimate or args.approve_provider_calls or args.max_cost_usd is not None or args.no_cache):
        parser.error("Provider options require --target groq")
    report: dict[str, object] = {}
    exit_code = 0
    try:
        dataset = load_dataset(args.dataset)
        if args.estimate:
            from release_gate.groq import estimate

            report = estimate(len(dataset.cases))
            report["dataset_version"] = dataset.version
        else:
            rules = baseline = None
            if args.baseline is not None:
                rules = load_rules(args.rules)
                baseline_json = json.loads(args.baseline.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
                baseline = validate_report(dataset, baseline_json, "baseline")
                validate_baseline_target(baseline_json, real)
            if real:
                report = evaluate_groq(dataset, args)
            else:
                target = FakeTarget() if args.target == "fake" else BrokenFakeTarget()
                report = evaluate(dataset, target, args.commit)
            if baseline is not None and rules is not None:
                candidate = validate_report(dataset, report, "candidate")
                gate = compare(dataset, baseline, candidate, rules)
                report["gate"] = gate
                exit_code = EXIT_CODES[str(gate["decision"])]
            else:
                exit_code = 2 if report["status"] == "incomplete" else 0
    except (ValueError, OSError) as error:
        report["status"] = "incomplete"
        report["gate"] = incomplete(str(error))
        exit_code = EXIT_CODES["INCOMPLETE"]
    try:
        payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.output is None:
            sys.stdout.write(payload)
        else:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(payload)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return exit_code


def validate_baseline_target(report: object, real: bool) -> None:
    if not isinstance(report, dict) or report.get("simulated_outputs") is not (not real):
        raise ValueError("Fake and real reports require separate baselines")
    if real:
        from release_gate.groq import MODEL, PROVIDER

        if report.get("provider") != PROVIDER or report.get("model") != MODEL:
            raise ValueError("The real baseline must use the selected provider and model")


if __name__ == "__main__":
    raise SystemExit(main())
