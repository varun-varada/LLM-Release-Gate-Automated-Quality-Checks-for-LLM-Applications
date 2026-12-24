import hashlib
import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol, TypedDict, cast

CATEGORIES = ("sales_lead", "support", "spam", "other")
FIELD_NAMES = ("name", "company", "email", "need", "urgency")
SCORER_VERSION = "rules-v1"


@dataclass(frozen=True)
class Email:
    sender: str
    subject: str
    body: str


@dataclass(frozen=True)
class Expected:
    category: str
    fields: dict[str, str | None]


@dataclass(frozen=True)
class Case:
    id: str
    input: Email
    expected: Expected
    tags: tuple[str, ...]
    critical: bool


@dataclass(frozen=True)
class Dataset:
    version: str
    sha256: str
    cases: tuple[Case, ...]


@dataclass(frozen=True)
class Attempt:
    outcome: str
    latency_ms: float
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    http_status: int | None = None
    cached_input_tokens: int | None = None


@dataclass(frozen=True)
class TargetResult:
    output: object
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_usd: float | None = None
    attempts: tuple[Attempt, ...] = ()
    cache_hit: bool = False
    model_revision: str | None = None


class TargetError(Exception):
    """The target could not return a result."""

    def __init__(self, message: str, *, code: str = "target_error", attempts: tuple[Attempt, ...] = ()) -> None:
        super().__init__(message)
        self.code = code
        self.attempts = attempts


class Target(Protocol):
    model: str
    prompt_version: str
    synthetic: bool

    def run(self, email: Email) -> TargetResult: ...


def object_keys(value: object, keys: set[str]) -> dict[str, object]:
    if not isinstance(value, dict) or set(value) != keys:
        raise ValueError(f"Expected keys: {', '.join(sorted(keys))}")
    return cast(dict[str, object], value)


def nonempty(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Expected a nonempty string")
    return value


def parse_output(value: object) -> Expected:
    result = object_keys(value, {"category", "fields"})
    category = nonempty(result["category"])
    if category not in CATEGORIES:
        raise ValueError("Unknown category")
    fields = object_keys(result["fields"], set(FIELD_NAMES))
    parsed_fields = {key: nonempty(item) if item is not None else None for key, item in fields.items()}
    return Expected(category, parsed_fields)


def parse_case(value: object) -> tuple[str, Case]:
    row = object_keys(value, {"dataset_version", "id", "input", "expected", "tags", "critical"})
    data = object_keys(row["input"], {"sender", "subject", "body"})
    email = Email(nonempty(data["sender"]), nonempty(data["subject"]), nonempty(data["body"]))
    if email.sender.count("@") != 1 or email.sender.rsplit("@", 1)[1] not in {
        "example.com", "example.net", "example.org",
    }:
        raise ValueError("Synthetic senders must use reserved example domains")
    tags = row["tags"]
    if not isinstance(tags, list) or not tags:
        raise ValueError("Expected at least one tag")
    normalized_tags = tuple(nonempty(tag) for tag in tags)
    if len(set(normalized_tags)) != len(normalized_tags):
        raise ValueError("Duplicate tag")
    critical = row["critical"]
    if not isinstance(critical, bool):
        raise ValueError("Critical flag must be a boolean")
    case = Case(nonempty(row["id"]), email, parse_output(row["expected"]), normalized_tags, critical)
    return nonempty(row["dataset_version"]), case


def unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def load_dataset(path: Path) -> Dataset:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    cases: dict[str, Case] = {}
    versions: set[str] = set()
    for line_number, line in enumerate(raw.decode("utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            version, case = parse_case(json.loads(line, object_pairs_hook=unique_object))
            if case.id in cases:
                raise ValueError("Duplicate case ID")
        except ValueError as error:
            raise ValueError(f"{path}:{line_number}: {error}") from None
        versions.add(version)
        cases[case.id] = case
    if len(versions) != 1:
        raise ValueError("Dataset must contain cases from exactly one version")
    return Dataset(versions.pop(), hashlib.sha256(raw).hexdigest(), tuple(cases.values()))


def normalized(value: str | None) -> str | None:
    return " ".join(value.split()).casefold() if value is not None else None


class Scores(TypedDict):
    schema_valid: bool
    category_match: bool
    field_matches: dict[str, bool]


def score(output: object, expected: Expected) -> Scores:
    try:
        actual = parse_output(output)
    except ValueError:
        return {"schema_valid": False, "category_match": False,
                "field_matches": dict.fromkeys(FIELD_NAMES, False)}
    return {
        "schema_valid": True,
        "category_match": actual.category == expected.category,
        "field_matches": {
            name: normalized(actual.fields[name]) == normalized(expected.fields[name]) for name in FIELD_NAMES
        },
    }


def evaluate_case(case: Case, target: Target) -> dict[str, object]:
    started = time.perf_counter()
    metadata: dict[str, object] = {
        "id": case.id, "critical": case.critical, "tags": case.tags, "expected": asdict(case.expected),
    }
    try:
        result = target.run(case.input)
    except TargetError as error:
        return {**metadata, "status": "target_error", "output": None, "scores": None, "error_code": error.code,
                "attempts": [asdict(attempt) for attempt in error.attempts],
                "latency_ms": (time.perf_counter() - started) * 1000}
    return {
        **metadata, "status": "scored", **asdict(result), "scores": score(result.output, case.expected),
        "latency_ms": (time.perf_counter() - started) * 1000,
    }


def evaluate(dataset: Dataset, target: Target, commit: str | None = None) -> dict[str, object]:
    cases = [evaluate_case(case, target) for case in dataset.cases]
    complete = all(row["status"] == "scored" for row in cases)
    return {
        "report_version": 1, "commit": commit, "dataset_version": dataset.version,
        "dataset_sha256": dataset.sha256, "dataset_synthetic": True,
        "model": target.model, "prompt_version": target.prompt_version,
        "scorer_version": SCORER_VERSION, "simulated_outputs": target.synthetic,
        "status": "complete" if complete else "incomplete", "cases": cases,
    }
