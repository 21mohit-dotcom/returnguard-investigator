# Execution traces

Real output from the system, on made-up data. One sentence, "Nothing on record explains why
this transaction looks risky", has been [reworded](../journal.md) since. The first three come from `scripts/demo.py`.

```text
=== 1. A fraud ring ===

Case 7: closed_fraud
  20:02:28.337  system  case_opened       event_id=bina-97749c, risk_score=85, exposure_inr=4900, expected_loss_inr=4165.00
  20:02:29.101  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:02:29.117  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[24]
  20:02:29.139  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[25]
  20:02:29.160  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[26]
  20:02:29.180  worker  assessment        rationale=The risk score is high and the customer shares an identifier with a confirmed fraud account., recommendation=fraud
  20:02:29.200  worker  tool_call         tool=propose_disposition, effect=needs_approval, reason=A human must approve this.
  20:02:29.200  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed propose_disposition.
  20:02:29.273  human   approval_decided  note=Same account., tool=propose_disposition, decision=approved, approval_id=7
  20:02:29.273  human   transition        to=closed_fraud, from=awaiting_approval, reason=Approved the proposal.
  Claims:
    [verified_fact] Risk score 85/100, exposure ₹4900.00. Score reasons: none given. evidence=[24]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[25]
    [verified_fact] Shares a device, address or payout account with 1 other customers; 1 of them have fraud confirmed by a human. evidence=[26]
    [assumption] The customer is knowingly involved in the fraud. evidence=[25, 26]

=== 2. A duplicate event and a manipulative note ===
Sent again: {'status': 'duplicate', 'case_id': 8}

Case 8: awaiting_approval
  20:02:29.306  system  case_opened       event_id=chetan-97749c, risk_score=85, exposure_inr=4900, expected_loss_inr=4165.00
  20:02:30.120  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:02:30.134  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[27, 28]
  20:02:30.153  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[29]
  20:02:30.171  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[30]
  20:02:30.188  worker  assessment        rationale=The signals disagree, and the records alone cannot settle it., recommendation=ask_customer
  20:02:30.204  worker  tool_call         tool=request_customer_info, effect=needs_approval, reason=A human must approve this.
  20:02:30.204  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed request_customer_info.
  20:02:30.234  system  duplicate_event   event_id=chetan-97749c
  Claims:
    [verified_fact] Risk score 85/100, exposure ₹4900.00. Score reasons: none given. evidence=[27]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[29]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[30]
    [insufficient_evidence] Nothing on record explains why this transaction looks risky. evidence=[]

=== 3. An unclear case ===

Case 9: needs_human
  20:02:30.259  system  case_opened       event_id=divya-97749c, risk_score=85, exposure_inr=4900, expected_loss_inr=4165.00
  20:02:31.105  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:02:31.119  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[31]
  20:02:31.134  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[32]
  20:02:31.154  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[33]
  20:02:31.172  worker  assessment        rationale=The signals disagree, and the records alone cannot settle it., recommendation=ask_customer
  20:02:31.194  worker  tool_call         tool=request_customer_info, effect=needs_approval, reason=A human must approve this.
  20:02:31.194  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed request_customer_info.
  20:02:31.290  human   approval_decided  note=Fair question., tool=request_customer_info, decision=approved, approval_id=9
  20:02:31.290  human   customer_message  text=Please tell us what this transaction was for and what happened.
  20:02:31.290  human   transition        to=awaiting_info, from=awaiting_approval, reason=Question sent.
  20:02:31.308  system  transition        to=investigating, from=awaiting_info, reason=The customer replied.
  20:02:32.108  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[35]
  20:02:32.125  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[36]
  20:02:32.141  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[37]
  20:02:32.160  worker  assessment        rationale=The customer replied, but a statement is not proof. A human should weigh it., recommendation=hand_over
  20:02:32.177  worker  handed_over       reason=The customer replied, but a statement is not proof. A human should weigh it.
  20:02:32.177  worker  transition        to=needs_human, from=investigating, reason=The customer replied, but a statement is not proof. A human should weigh it.
  Claims:
    [verified_fact] Risk score 85/100, exposure ₹4900.00. Score reasons: none given. evidence=[31]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[32]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[33]
    [insufficient_evidence] Nothing on record explains why this transaction looks risky. evidence=[]
    [verified_fact] Risk score 85/100, exposure ₹4900.00. Score reasons: none given. evidence=[35]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[36]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[37]
    [insufficient_evidence] Nothing on record explains why this transaction looks risky. evidence=[]
    [assumption] The customer has replied, but the reply is not independently verified. evidence=[34]
```

## 4. An action that is blocked

At level 1 the Worker may not ask a customer. The policy check refuses, and a human gets the case with the
reason. This is the fourth story of `scripts/demo.py`.

```text
=== 4. A blocked action ===

Case 5: needs_human
  16:18:35.600  system  case_opened       event_id=esha-cae60d, risk_score=85, exposure_inr=4900, expected_loss_inr=4165.00
  16:18:36.447  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  16:18:36.457  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[18]
  16:18:36.470  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[19]
  16:18:36.483  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[20]
  16:18:36.496  worker  assessment        rationale=The signals disagree, and the records alone cannot settle it., recommendation=ask_customer
  16:18:36.514  worker  tool_denied       tool=request_customer_info, reason='request_customer_info' needs autonomy level 2; the Worker is at level 1.
  16:18:36.524  worker  stopped           reason=The signals disagree, and the records alone cannot settle it. ('request_customer_info' needs autonomy level 2; the Worker is at level 1.)
  16:18:36.524  worker  transition        to=needs_human, from=investigating, reason=The signals disagree, and the records alone cannot settle it. ('request_customer_info' needs autonomy level 2; the Worker is at level 1.)
  Claims:
    [verified_fact] Risk score 85/100, exposure ₹4900.00. Score reasons: none given. evidence=[18]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[19]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[20]
    [insufficient_evidence] Nothing on record explains why this transaction looks risky. evidence=[]
```

## 5. The Worker is killed in the middle of a case

The Worker process received SIGKILL right after its third tool call. The case as it was left:

```text
Case 5: investigating
  20:01:18.551  system  case_opened       event_id=crash-1, risk_score=60, exposure_inr=4900, expected_loss_inr=2940.00
  20:01:20.596  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:01:20.619  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[18]
  20:01:20.642  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[19]
  20:01:20.662  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[20]
```

After a new Worker started, it carried on from the assessment. No tool ran twice, and there is one
proposal. `tests/test_crash_recovery.py` repeats this for every step, before and after its commit.

```text
Case 5: awaiting_approval
  20:01:18.551  system  case_opened       event_id=crash-1, risk_score=60, exposure_inr=4900, expected_loss_inr=2940.00
  20:01:20.596  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  20:01:20.619  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[18]
  20:01:20.642  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[19]
  20:01:20.662  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[20]
  20:01:23.625  worker  resumed           reason=The last Worker process stopped in the middle of this case.
  20:01:24.810  worker  assessment        rationale=The risk score is not high and nothing connects the customer to fraud., recommendation=legit
  20:01:24.858  worker  tool_call         tool=propose_disposition, effect=needs_approval, reason=A human must approve this.
  20:01:24.858  worker  transition        to=awaiting_approval, from=investigating, reason=Proposed propose_disposition.
  Claims:
    [verified_fact] Risk score 60/100, exposure ₹4900.00. Score reasons: none given. evidence=[18]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[19]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[20]
    [assumption] The customer is acting in good faith. evidence=[18, 19, 20]
```
