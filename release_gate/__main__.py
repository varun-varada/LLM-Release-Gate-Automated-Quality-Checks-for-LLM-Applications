import argparse
import json
import sys
from pathlib import Path

from release_gate.fake import BrokenFakeTarget, FakeTarget
from release_gate.gate import (
    EXIT_CODES,
    compare,
    incomplete,
    load_rules,
    validate_report,
)
from release_gate.runner import evaluate, load_dataset, unique_object


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a synthetic triage dataset with the fake target.")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path, help="Write JSON to a new file instead of stdout")
    parser.add_argument("--commit", help="Commit SHA to record in the report")
    parser.add_argument("--baseline", type=Path, help="Reviewed JSON report to compare with")
    parser.add_argument("--rules", type=Path, help="YAML gate rules")
    parser.add_argument("--target", choices=("fake", "broken"), default="fake", help="Select the fake target variant")
    args = parser.parse_args()
    if (args.baseline is None) != (args.rules is None):
        parser.error("--baseline and --rules must be provided together")
    report: dict[str, object] = {}
    exit_code = 0
    target = FakeTarget() if args.target == "fake" else BrokenFakeTarget()
    try:
        dataset = load_dataset(args.dataset)
        if args.baseline is not None:
            rules = load_rules(args.rules)
            baseline_json = json.loads(args.baseline.read_text(encoding="utf-8"), object_pairs_hook=unique_object)
            baseline = validate_report(dataset, baseline_json, "baseline")
            report = evaluate(dataset, target, args.commit)
            candidate = validate_report(dataset, report, "candidate")
            gate = compare(dataset, baseline, candidate, rules)
            report["gate"] = gate
            exit_code = EXIT_CODES[str(gate["decision"])]
        else:
            report = evaluate(dataset, target, args.commit)
            exit_code = 2 if report["status"] == "incomplete" else 0
    except (ValueError, OSError) as error:
        if args.baseline is None:
            parser.error(str(error))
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


if __name__ == "__main__":
    raise SystemExit(main())
