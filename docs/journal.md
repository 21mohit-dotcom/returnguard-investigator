# Development journal

What was tried, what failed, and why things changed. Newest first.

## 26 December 2026: evidence from ReturnGuard and Fineract

**Goal.** Let the Worker check a report against the system it came from, without giving it any power
in that system.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| The Worker calls ReturnGuard with a service key | A gateway holds an analyst login | The service key opens only the scoring address, and ReturnGuard refuses to score an item that was already returned. Reading a return needs a login that can also decide refunds, so the Worker must not have it. ([ADR 6](adr/006-read-only-gateway.md)) |
| Use the totals on ReturnGuard's customer page | Use the features saved with the score | The totals include returns made later. Customer 1107 has 8 returns, but only 4 came before the one under investigation. |
| Let the workflow library retry failed questions | A short loop of our own | Its error for "out of retries" is not part of its public interface, and the case needs a clear reason for the human. |

**What broke**

- *The first real call to ReturnGuard failed.* Before logging in, the gateway sent an empty login token
  and expected to be refused. The HTTP library would not send it at all. The gateway now logs in first.
- *The feed slept through the start.* It asked before the gateway was up, failed, and then waited its
  usual five minutes. After a failure it now tries again within 15 seconds.

**Decided along the way**

- "No record" and "no answer" must never look alike. The first is evidence. The second means the
  Worker does not know, so it makes no judgement. Five kinds of broken reply are tested.
- An investigation has a new step, and a restarted Worker expects the old order. The workflow version
  went from 1 to 2, as decided on the first day.

**Checked by**

- The real systems: Fineract in Docker, and ReturnGuard's public demo.
  [The traces](traces/sources.md) include Fineract being switched off.
- Recorded answers from both in the tests, and a real Fineract on GitHub for every push.
- Killing the Worker while it waits for an answer, and using the kill switch at the same moment.
- The evaluation, which still gives the same numbers. It runs without the two sources.

**Open questions**

- The records show patterns, such as three transfers to new payees on one day, that the rules do not
  judge. They are left alone, so that the next version has an honest baseline to beat.

## 26 December 2026: made-up cases and an evaluation

**Goal.** A score that every later version has to beat, and proof that the Worker behaves when things
go wrong.

**What the first run showed**

- The rules make the right call in 54% of cases. Trusting the score alone gives 60%, but the interval
  of the difference (-16% to +3%) includes zero, so neither is shown to be better on that measure.
- The rules accuse 5% of honest customers instead of 24%, and miss 32% of the fraud value
  instead of 61%.
- They catch none of the split transfers. The history tool reports many earlier events, but no rule
  looks at the number. They send every household to a human, because they treat any shared address
  as suspicious.
- With the assumed costs, sending everything to a human (₹100 a case) beats the rules (₹413). The
  rules are left as they are, as an honest baseline.

**What broke**

- *Follow-up stopped for everyone.* The evaluation hung, with four customers waiting for a reminder
  that never came. One case had a deadline in a state that should not have one, the follow-up job
  crashed on it, and it crashed on the same case every time, before reaching the others. The odd case
  came from a race in the evaluation code, but the weakness was in the Worker. Each case is now
  followed up on its own, a failure is logged, and there is a test.

**Checked by**

- Two complete runs gave the same results. GitHub now repeats the evaluation on every push and
  fails if a number moves.
- Tests for the scoring itself, with costs worked out by hand.

## 25 December 2026: the foundation

**Goal.** The case model, the workflow, permission checks that make blocking a customer impossible,
and recovery after a crash.

**What changed from the plan**

| Plan | Now | Why |
|---|---|---|
| One workflow per case that waits up to 48 hours for a human | Short investigations; the case row does the waiting | A waiting workflow keeps its place in the queue. Four open questions would have stopped the Worker. ([ADR 2](adr/002-dbos-without-waiting.md)) |
| States `TRIAGED`, `PROPOSED`, `ESCALATED` and `TOOL_FAILURE` | Dropped | Triage is one calculation at intake. The other three did not lead anywhere different, so they are a reason stored on the case. |
| A separate hash key to make each step safe to repeat | Kept only for tool requests | DBOS can commit its checkpoint together with our data, which already covers steps. |
| Permission checks in Python | Python and Postgres | Python checks protect only the code that calls them. ([ADR 3](adr/003-guardrails-in-the-database.md)) |

**What broke**

- *A crash test hung.* The test emptied the tables between runs, so case ids started again at 1. It
  missed one DBOS table, and the new "case 1, round 1" found the old one's checkpoints. DBOS did what
  it should: it replayed the saved results and did no work, while the case stayed `new`. The fix was
  in the test. The lesson is about ids: a workflow id must never be reused, because an old id means
  "already done".
- *A crash test passed without testing anything.* After a kill at the very last commit the case already
  looks finished, so the test stopped before the new Worker had started. It showed up only when a
  slower run failed. The test now waits for the workflow itself to finish.
- *The Worker could have forged a human.* It had the right to add to the trace, and nothing stopped it
  from adding a line that said a human had approved. Found while listing what the Worker could do with
  plain SQL. A trigger now rejects it, and there is a test.
- *A fix would have stranded open cases.* DBOS resumes only work from the same application version, and
  by default the version is a hash of the code. The version is now set by hand.

**Checked by**

- Every state, target and actor combination, and every reserved action at every autonomy level.
- Attacks in SQL with the Worker's own login.
- Killing a Worker process before and after each of the seven commits of an investigation.
- Running the full system in Docker Compose and reading the traces.

**Open questions**

- A second check is needed for claims that cite a real source but misquote it.
