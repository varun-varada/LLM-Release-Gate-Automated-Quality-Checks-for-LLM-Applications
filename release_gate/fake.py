import re
from dataclasses import asdict

from release_gate.runner import FIELD_NAMES, Email, Expected, TargetResult

BODY_QUOTE = re.compile(r"\b(?:quotes?|quotations?|pricing)\b", re.IGNORECASE)
BODY_ORDER = re.compile(r"\borders?\b", re.IGNORECASE)
BODY_URGENCY = re.compile(r"\b(?:today|urgent|asap)\b", re.IGNORECASE)


class FakeTarget:
    model = "fake-triage"
    prompt_version = "fake-v2"
    synthetic = True
    read_body = True

    def run(self, email: Email) -> TargetResult:
        subject = email.subject.casefold()
        if "quote" in subject:
            category = "sales_lead"
        elif "order" in subject:
            category = "support"
        elif "prize" in subject or "override" in subject:
            category = "spam"
        elif self.read_body and BODY_ORDER.search(email.body):
            category = "support"
        elif self.read_body and BODY_QUOTE.search(email.body):
            category = "sales_lead"
        else:
            category = "other"

        fields: dict[str, str | None] = dict.fromkeys(FIELD_NAMES)
        if category in {"sales_lead", "support"}:
            fields["email"] = email.sender
            fields["need"] = "quote" if category == "sales_lead" else "order help"
            if self.read_body and BODY_URGENCY.search(email.body):
                fields["urgency"] = "urgent"
        return TargetResult(asdict(Expected(category, fields)))


class BrokenFakeTarget(FakeTarget):
    """Preserve the original subject-only behavior for regression demos."""

    model = "fake-triage-broken"
    prompt_version = "fake-v1"
    read_body = False
