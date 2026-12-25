# 6. Other systems are read through a gateway

**Decision.** The Worker never talks to ReturnGuard or Fineract. A small separate process, the
gateway, logs in to both, asks fixed questions, and returns a short record with the fields listed in
`sources.py`.

**Why.** ReturnGuard has no read-only login. The login that can read a return can also approve or
reject its refund. If the Worker held it, "the Worker cannot refund" would depend only on the
Worker's own code. Now the Worker holds a key that opens three GET addresses.

Fineract can do better: its user for the gateway has permission to read clients and savings accounts,
and `scripts/seed_fineract.py` checks that a write is refused.

**Also decided.**
- *No record* and *no answer* are different. No record is evidence, and it goes to a human as a
  conflict. No answer is tried four times, and then the case goes to a human without a judgement.
- When a source contradicts the report, the Worker does not choose who is right.
- The policy is checked again when the answer arrives, because a human may have used the kill switch
  while the Worker was waiting.
- History comes from what ReturnGuard knew when the return was requested, not from today's totals.
- Names, emails and free text do not pass. A field that is not in the contract is refused.

**Cost.** One more process to run. Fineract's own webhooks are not used yet, so transfers still have
to be reported to `POST /events` by the payment system.
