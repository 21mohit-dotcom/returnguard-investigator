# 3. Repeat the guardrails inside Postgres

**Decision.** The policy check in Python decides, and Postgres enforces the most important limits
again. The Worker and the API have different database users.

**Why.** A Python check only protects code that calls it. One forgotten call, one careless new tool,
or one successful attack on a language model would go around it. Database rights apply to every
statement the Worker's process sends.

**How.**
- Column rights: the Worker can insert `approvals (case_id, action_id)` but not `decision`.
- No `UPDATE` or `DELETE` on evidence, claims, actions or traces.
- Two triggers, for rules that rights cannot express: the Worker cannot give a case a verdict or
  reopen a closed one, and it can sign the trace only as itself.

**Cost.** The limit for clearing a case alone is written twice, in `policy.py` and in the trigger.
Both have tests. The full transition table is not repeated in SQL: a wrong but harmless move, such
as handing a case to a human too early, is stopped only by Python.
