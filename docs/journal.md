# Development journal

What was tried, what failed, and why things changed. Newest first.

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

- Are the rules' thresholds any good? Nothing measures them yet. The evaluation set comes next.
- A second check is needed for claims that cite a real source but misquote it.
