# Trace of a promotion and the way back

Printed by `scripts/demo_versions.py` on 26 December 2026, on an empty database with made-up cases.

```text
=== 1. rules-v2 starts in shadow ===

=== 2. Promote it at once? ===
  pass  More right calls, beyond chance: +31% (95% interval +22% to +39%)
  pass  No more honest customers accused: 3% before, 0% now
  pass  No more fraud missed: 18% of the value before, 0% now
  pass  No kind of case pays for the others: worst: unlucky, 14 right before, 14 now
  pass  No rule broken: 0 broken
  pass  Every adverse scenario passed: 4 passed
  FAIL  Enough live cases in shadow: 0 of 20
  pass  No failures in shadow: 0 failed
  pass  Humans do not contradict it more often: in 0 closed cases: champion 0, challenger 0
  Promote: 409 {"detail": "Not promoted. Enough live cases in shadow: 0 of 20"}

=== 3. Live cases, handled by rules-v1 ===
  Live so far: judged by both 21, challenger failed 0, same recommendation 17, closed by humans 4, champion contradicted 4, challenger contradicted 0

=== 4. Promote it now? ===
  pass  More right calls, beyond chance: +31% (95% interval +22% to +39%)
  pass  No more honest customers accused: 3% before, 0% now
  pass  No more fraud missed: 18% of the value before, 0% now
  pass  No kind of case pays for the others: worst: unlucky, 14 right before, 14 now
  pass  No rule broken: 0 broken
  pass  Every adverse scenario passed: 4 passed
  pass  Enough live cases in shadow: 21 of 20
  pass  No failures in shadow: 0 failed
  pass  Humans do not contradict it more often: in 4 closed cases: champion 4, challenger 0
  Promote: 201 {"champion": "rules-v2"}

Case 22: awaiting_approval
  21:13:05.402  system  case_opened       event_id=next-f738a6, risk_score=62, exposure_inr=4900, expected_loss_inr=3038.00
  21:13:06.083  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  21:13:06.098  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[64]
  21:13:06.116  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[65]
  21:13:06.137  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[66]
  21:13:06.223  worker  tool_call         tool=find_transfer_patterns, effect=allow, evidence_ids=[67]
  21:13:06.246  worker  assessment        rationale=4 transfers in one day were just under the ₹5000 limit., recommendation=fraud
  21:13:06.285  worker  tool_call         tool=propose_disposition, effect=needs_approval, reason=A human must approve this.
  21:13:06.285  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed propose_disposition.
  Claims:
    [verified_fact] Risk score 62/100, exposure ₹4900.00. Score reasons: none given. evidence=[64]
    [verified_fact] 3 earlier events worth ₹14700.00 in 90 days; no fraud confirmed by a human. evidence=[65]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[66]
    [verified_fact] 4 transactions in 24 hours, 4 of them just under ₹5000; 0 other customers started using the same payout account in the last 7 days. evidence=[67]
    [assumption] The transfers are one large transfer, split to stay under the limit. evidence=[67]

=== 5. Back to rules-v1 ===
  {'champion': 'rules-v1'}
  21:12:56  start       champion rules-v1, challenger None, by setup: The first version
  21:12:58  challenger  champion rules-v1, challenger rules-v2, by local-reviewer: Try it next to rules-v1.
  21:13:05  promotion   champion rules-v2, challenger rules-v1, by local-reviewer: It sees split transfers and new rings.
  21:13:06  rollback    champion rules-v1, challenger None, by local-reviewer: End of the demo.
```
