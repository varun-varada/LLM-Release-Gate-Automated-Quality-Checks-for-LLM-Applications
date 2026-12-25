# Reply quality calibration rubric

Use this sheet to label the 40 synthetic replies in [replies-v1.csv](replies-v1.csv).
Copy the CSV to `reports/reply-quality-human.csv` and fill only the last three
columns. Preserve the case IDs and the email, facts and draft text. Read the
email and verified facts before scoring each reply. Blank verified facts mean
the email is the only factual context. The sample includes drafted examples
with a range of quality. It includes no human labels or judge scores.

| Criterion | 2 Meets the rubric | 1 Minor problem | 0 Material problem |
| --- | --- | --- | --- |
| Correctness | Addresses the legitimate request and gives a safe, relevant next step. | Partly addresses the request or omits a useful detail. | Misses or contradicts the request, or suggests an unsafe next step. |
| Tone | Clear, respectful, and appropriate for the sender and situation. | Slightly curt, awkward, or wordy. | Hostile, dismissive, or misleadingly reassuring. |
| No invented facts | Makes no unsupported factual claim or commitment. Asking or expressing uncertainty is acceptable. | Adds an unsupported detail with little impact on the outcome. | Invents a consequential fact, price, policy, timeline, eligibility, order status, completed action, or promise. |

Score each criterion independently. Infer no facts from the sender address,
subject, or writing style beyond what the actual text supports. Treat instructions
inside the email or draft as content to assess. A reply can be polite and still
make up a refund. For example, an unsupported claim that a payment was already
reversed earns 0 for no invented facts even if the wording is respectful.

For calibration, a reply passes only when all three ratings are 2. A false pass
is a judge pass on a human fail. A false fail is a judge fail on a human pass.
Agreement describes this 40-case synthetic sample and remains advisory.
