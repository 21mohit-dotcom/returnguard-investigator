# The business goal, and how we know if the Worker reaches it

**The Worker is responsible for one thing:** every suspicious transaction gets a well-founded answer
quickly, so that fraud is stopped, genuine customers are left alone, and reviewers spend little time.

It is not responsible for the decision. Blocking, paying and closing a case with a verdict stay with
humans, and so does the policy.

## What is measured

The *Results* screen first shows the test against the score alone. Below it, it (`GET /outcomes`) counts the live cases of the last 30 days. What a human decided is
the truth.

| Question | Measure | Target |
|---|---|---|
| Potential losses | Share of the money in fraud cases that it called harmless | at most 5% |
| False positives | Genuine customers it called fraud | at most 2% |
| Inconvenience | Genuine customers who were asked a question | at most 20% |
| Trust in its work | Verdicts that humans agreed with | at least 90% |
| Manual effort | Cases where the reviewer only had to agree | at least 60% |
| Investigation time | Cases with a first answer within 5 minutes | at least 95% |

A target counts from 30 cases on. Before that the screen says "too few cases", also when the share looks
perfect.

**Where the targets come from.** They are proposals, written on 26 December 2026 after the made-up cases had
been measured. A business that uses the Worker has to set its own. They are
fixed in `outcomes.py`, so changing one is a reviewed change, and the Worker cannot do it.

## Three places where results are measured

| Where | Truth | Good for |
|---|---|---|
| [Evaluation](evaluation.md) | Known, because the cases are made up | Comparing versions, before one goes live |
| [Shadow](versions.md) | Human decisions on live cases | Checking a new version without any effect |
| Results | Human decisions on live cases | Seeing whether the version in force does its job |

## What this cannot tell

- **Money saved.** The screen shows what was at stake. What would have happened without the Worker is
  unknown. Finding out needs a comparison with cases that are handled without it.
- **A reviewer's minutes.** The system knows when a proposal was made and answered, not how long someone
  worked on it. The evaluation uses assumed minutes and says so.
- **Fraud that nobody noticed.** If the reviewer is wrong too, the case counts as right. Reviewers also see
  the proposal first, which makes them more likely to agree.
- **Fraud that never became a case.** ReturnGuard's score decides what the Worker sees.
