# Traces with evidence from Fineract and ReturnGuard

Printed by `scripts/demo_sources.py` on 25 December 2026. The first three cases and the outage used
Apache Fineract in Docker, filled with made-up customers. The last one is a held return from the
public ReturnGuard demo, whose data is public or synthetic.

```text

Case 1: awaiting_approval
  20:38:35.772  system  case_opened       event_id=report-TRF-1003-85c78b, risk_score=50, exposure_inr=2000, expected_loss_inr=1000.00
  20:38:36.721  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:38:36.743  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[1]
  20:38:36.775  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[2]
  20:38:36.801  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[3]
  20:38:37.451  worker  tool_call         tool=get_core_banking_record, effect=allow, evidence_ids=[4]
  20:38:37.466  worker  assessment        rationale=The risk score is not high and nothing connects the customer to fraud., recommendation=legit
  20:38:37.502  worker  tool_call         tool=propose_disposition, effect=needs_approval, reason=A human must approve this.
  20:38:37.502  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed propose_disposition.
  Claims:
    [verified_fact] Risk score 50/100, exposure ₹2000.00. Score reasons: none given. evidence=[1]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[2]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[3]
    [verified_fact] Fineract: ₹2000.00 transferred on 2026-12-24; customer since 2026-02-28; 2 earlier transfers worth ₹4000.00, 2 of them to the same payee; 0 others that day. evidence=[4]
    [assumption] The customer is acting in good faith. evidence=[1, 2, 3]

Case 2: needs_human
  20:38:37.564  system  case_opened       event_id=report-TRF-2003-85c78b, risk_score=50, exposure_inr=950, expected_loss_inr=475.00
  20:38:37.733  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:38:37.749  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[5]
  20:38:37.765  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[6]
  20:38:37.782  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[7]
  20:38:38.282  worker  tool_call         tool=get_core_banking_record, effect=allow, evidence_ids=[8]
  20:38:38.301  worker  assessment        rationale=The sources disagree, so a human has to check. Fineract says ₹9500.00; ₹950.00 was reported., recommendation=hand_over
  20:38:38.329  worker  handed_over       reason=The sources disagree, so a human has to check. Fineract says ₹9500.00; ₹950.00 was reported.
  20:38:38.329  worker  transition        to=needs_human, from=investigating, reason=The sources disagree, so a human has to check. Fineract says ₹9500.00; ₹950.00 was reported.
  Claims:
    [verified_fact] Risk score 50/100, exposure ₹950.00. Score reasons: none given. evidence=[5]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[6]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[7]
    [verified_fact] Fineract: ₹9500.00 transferred on 2026-12-24; customer since 2026-12-22; 2 earlier transfers worth ₹19000.00, 0 of them to the same payee; 2 others that day. evidence=[8]
    [insufficient_evidence] The sources disagree: Fineract says ₹9500.00; ₹950.00 was reported. evidence=[5, 8]

Case 3: needs_human
  20:38:38.398  system  case_opened       event_id=report-TRF-9999-85c78b, risk_score=50, exposure_inr=9500, expected_loss_inr=4750.00
  20:38:38.752  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:38:38.764  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[9]
  20:38:38.778  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[10]
  20:38:38.794  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[11]
  20:38:39.219  worker  tool_call         tool=get_core_banking_record, effect=allow, evidence_ids=[12]
  20:38:39.236  worker  assessment        rationale=The sources disagree, so a human has to check. Fineract has no record of this transaction., recommendation=hand_over
  20:38:39.252  worker  handed_over       reason=The sources disagree, so a human has to check. Fineract has no record of this transaction.
  20:38:39.252  worker  transition        to=needs_human, from=investigating, reason=The sources disagree, so a human has to check. Fineract has no record of this transaction.
  Claims:
    [verified_fact] Risk score 50/100, exposure ₹9500.00. Score reasons: none given. evidence=[9]
    [verified_fact] 1 earlier events worth ₹950.00 in 90 days; no fraud confirmed by a human. evidence=[10]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[11]
    [verified_fact] Fineract has no record of this transaction. evidence=[12]
    [insufficient_evidence] The sources disagree: Fineract has no record of this transaction. evidence=[9, 12]

Fineract stopped before this case:

Case 4: needs_human
  20:38:54.522  system  case_opened       event_id=outage-cd778b, risk_score=50, exposure_inr=2000, expected_loss_inr=1000.00
  20:38:54.931  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:38:54.944  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[13]
  20:38:54.960  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[14]
  20:38:54.979  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[15]
  20:39:09.093  worker  failure           reason=No answer from /fineract/transfer after 4 tries.
  20:39:09.093  worker  transition        to=needs_human, from=investigating, reason=No answer from /fineract/transfer after 4 tries.
  Claims:

A return that ReturnGuard had put on hold, opened by the feed:

Case 5: awaiting_approval
  20:39:14.515  system  case_opened       event_id=review-case-121, risk_score=98, exposure_inr=3319.36, expected_loss_inr=3252.97
  20:39:14.944  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:39:14.990  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[16, 17]
  20:39:15.042  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[22]
  20:39:15.091  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[26]
  20:39:16.303  worker  tool_call         tool=get_returnguard_record, effect=allow, evidence_ids=[33]
  20:39:16.316  worker  assessment        rationale=The signals disagree, and the records alone cannot settle it., recommendation=ask_customer
  20:39:16.335  worker  tool_call         tool=request_customer_info, effect=needs_approval, reason=A human must approve this.
  20:39:16.335  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed request_customer_info.
  Claims:
    [verified_fact] Risk score 98/100, exposure ₹3319.36. Score reasons: first order came 14 days after signing up; stated reason: size_issue; returned 3 days after delivery. evidence=[16]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[22]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[26]
    [verified_fact] ReturnGuard: ₹3319.36 return, closed, inspection used; before it, 4 returns worth ₹21433.44, 3 of them with a vague reason; 0 fraud cases confirmed by its analysts. evidence=[33]
    [insufficient_evidence] Nothing on record explains why this transaction looks risky. evidence=[]
```
