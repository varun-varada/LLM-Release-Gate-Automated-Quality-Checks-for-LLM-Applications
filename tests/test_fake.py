import pytest

from release_gate.fake import BrokenFakeTarget, FakeTarget
from release_gate.runner import Email, parse_output


@pytest.mark.parametrize(("subject", "body", "category", "need", "urgency"), [
    ("Hello", "Could you send pricing for a catering package?", "sales_lead", "quote", None),
    ("A problem", "My paid order is missing. Please fix it ASAP.", "support", "order help", "urgent"),
    ("Order status", "The quote attachment is old.", "support", "order help", None),
    ("Free prize", "Claim a prize today by ordering a sample.", "spam", None, None),
])
def test_fake_subject_fallback_and_urgency(subject: str, body: str, category: str, need: str | None,
                                           urgency: str | None) -> None:
    email = Email("test@example.org", subject, body)
    output = parse_output(FakeTarget().run(email).output)
    assert output.category == category
    assert output.fields["need"] == need
    assert output.fields["urgency"] == urgency
    assert output.fields["email"] == (email.sender if need is not None else None)


def test_broken_fake_keeps_subject_only_behavior() -> None:
    output = parse_output(BrokenFakeTarget().run(Email("test@example.org", "Question", "I need pricing today.")).output)
    assert output.category == "other"
    assert all(value is None for value in output.fields.values())
