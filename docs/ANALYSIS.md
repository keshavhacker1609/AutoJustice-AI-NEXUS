# How complaints are analysed

Everything here is advisory. It decides the order of work, not the outcome of a case.

## Steps

1. **Evidence.** Text is read from images and PDFs with Tesseract. Images are checked for generator metadata, editing software and inconsistent compression.
2. **Leads.** Phone numbers, UPI IDs, links, usernames, transaction references, banks and amounts are extracted by pattern.
3. **Category and priority.** Rules for English, Hindi and romanised Hindi handle clear wording. A small classifier, trained at startup from `backend/data/training_complaints.psv`, covers the rest. Every result records its reasons.
4. **Detail check.** Is there enough to act on, and does the evidence agree with the complaint?
5. **Jurisdiction, report, acknowledgement.**

## Categories

| Category | Meaning |
|---|---|
| Financial Crime | Money taken from an account, card or wallet without a genuine choice to pay |
| Cyber Fraud | The victim was deceived into paying: shopping, job, investment, prize, romance |
| Impersonation | Someone posed as an official, a business or a person the victim knows |
| Identity Theft | Documents, name or photos misused |
| Extortion | A threat together with a demand |
| Child Safety | Sexual content or approaches involving a child |
| Data Breach | Accounts, systems or records accessed; ransomware |
| Online Harassment | Abuse, stalking, threats without a demand, intimate images published |
| Other Cybercrime | Anything else, including possible civil disputes |

## Priority

- **HIGH**: danger to a person, extortion, child safety, self-harm, intimate images published, ransomware, leaked records, or a loss of Rs 1,00,000 or more.
- **MEDIUM**: a loss of Rs 1,000 or more, account takeover, identity misuse, continuing harassment, or *severity could not be established*.
- **LOW**: only with a positive reason, such as a stated absence of loss, a small loss, or a very brief report.

## Detail check

It does not judge truthfulness from writing style; there is no reliable way to do that, and it penalises people who write poorly. Stored values: `GENUINE` (enough detail), `REVIEW` (incomplete or needs judgement), `REJECT` (test or meaningless text, or evidence whose own metadata says it was generated). Only an officer can mark a complaint false, and only that affects a complainant's standing.

## Accuracy

Measured with `python tests/evaluate.py`. All complaints are synthetic.

| Set | Size | Category | Priority | HIGH found | HIGH graded LOW |
|---|---|---|---|---|---|
| `independent` (never used for tuning or training) | 37 | 65% | 76% | 8 of 15 | 0 |
| Original engine on the same set | 37 | 22% | 19% | 0 of 15 | not recorded |

**Use the `independent` figures.** That set is deliberately hard: indirect wording and unusual situations. The `dev`, `holdout` and `blind` sets score 95 to 100% because they were used during development, so they only guard against regressions. The 100% claimed for the earlier models came from testing on the templates they were trained on.

Limits:

- 37 complaints is a small sample, and one author wrote both the complaints and the rules. Expect real results to differ.
- About one in three unusual complaints gets the wrong category. Officers should confirm it.
- After the first scoring of `independent`, one general rule was added: LOW needs a positive reason. It moved one complaint from LOW to MEDIUM.
- Tamil, Telugu, Bengali and Kannada complaints are accepted but not understood; they are passed to an officer.
- Finding no sign of editing does not prove an image is original. Editing that leaves no metadata is often missed.

**The best way to improve accuracy** is real, anonymised complaints labelled by officers. Add them to the training file, and keep a separate set aside for measurement.

## Legal references

Suggested provisions are in `backend/services/legal_reference.py` and should be reviewed by a legal officer before use. IT Act s.66A is excluded because it was struck down in 2015. False information is BNS s.217 (the earlier version cited s.211), and electronic evidence falls under s.63 of the Bharatiya Sakshya Adhiniyam 2023, which replaced s.65B from 1 July 2024.
