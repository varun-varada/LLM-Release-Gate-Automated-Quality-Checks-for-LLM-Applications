import argparse
import json
import sys
from pathlib import Path

from release_gate.fake import FakeTarget
from release_gate.runner import evaluate, load_dataset


def main() -> int:
    parser = argparse.ArgumentParser(description="Score a synthetic triage dataset with the fake target.")
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--output", type=Path, help="Write JSON to a new file instead of stdout")
    parser.add_argument("--commit", help="Commit SHA to record in the report")
    args = parser.parse_args()
    try:
        report = evaluate(load_dataset(args.dataset), FakeTarget(), args.commit)
        payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.output is None:
            sys.stdout.write(payload)
        else:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(payload)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    return 2 if report["status"] == "incomplete" else 0


if __name__ == "__main__":
    raise SystemExit(main())
