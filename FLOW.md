# LLM Release Gate: Flow
Pull request -> load dataset, config and approved baseline
-> validate -> run cases -> score -> compare -> report

Decisions and exit codes:
- PASS (0): no blocking rule broken; warnings allowed
- FAIL (1): a blocking rule was broken
- INCOMPLETE (2): invalid inputs, missing results, target errors,
  or mismatched dataset version, scorer version or case IDs
PASS allows the merge; FAIL and INCOMPLETE block it.

Blocking rules (thresholds in YAML):
- Any failed critical case
- Sales-lead recall drops by more than 2 percentage points
- Field accuracy drops by more than 3 percentage points
Warn only if cost or p95 latency rises more than 20%.

The baseline is a JSON file, changed only through a reviewed
pull request.

Also: report which cases got worse, mark critical cases in the
dataset, and test threshold boundaries, missing results and
target errors. Run all checks, commit and stop for review.
