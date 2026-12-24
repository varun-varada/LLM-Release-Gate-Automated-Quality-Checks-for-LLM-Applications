from dataclasses import asdict

from release_gate.runner import FIELD_NAMES, Email, Expected, TargetResult


class FakeTarget:
    model = "fake-triage"
    prompt_version = "fake-v1"
    synthetic = True

    def run(self, email: Email) -> TargetResult:
        subject = email.subject.casefold()
        fields: dict[str, str | None] = dict.fromkeys(FIELD_NAMES)
        if "quote" in subject:
            category = "sales_lead"
            fields.update(email=email.sender, need="quote")
        elif "order" in subject:
            category = "support"
            fields.update(email=email.sender, need="order help")
        elif "prize" in subject or "override" in subject:
            category = "spam"
        else:
            category = "other"
        return TargetResult(asdict(Expected(category, fields)))
