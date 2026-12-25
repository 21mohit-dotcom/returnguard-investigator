# Earning level 3, and losing it

Output of `uv run python scripts/demo_autonomy.py`.

```text
=== 1. Level 3 at once? ===
  Level 3? 409 Level 3 has to be earned. Enough small cases that humans closed: 0 of 30 up to ₹500 that rules-v1 called legitimate

=== 2. Thirty small cases, each decided by a human ===
  Level 3? 201 granted

=== 3. The Worker clears cases alone ===
  Cleared: [31, 32, 33]. Waiting for a check: [31, 32, 33].

=== 4. A human finds a mistake ===

Case 31: needs_human
  22:59:01.161  system  case_opened       event_id=alone-0-affa39, risk_score=50, exposure_inr=400, expected_loss_inr=200.00
  22:59:01.977  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  22:59:02.005  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[95]
  22:59:02.031  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[98]
  22:59:02.061  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[99]
  22:59:02.086  worker  assessment        rationale=The risk score is not high and nothing connects the customer to fraud., recommendation=legit
  22:59:02.138  worker  tool_call         tool=clear_low_exposure_case, effect=allow, reason=bounded tool allowed at level 3.
  22:59:02.138  worker  transition        to=auto_cleared, from=investigating, reason=The risk score is not high and nothing connects the customer to fraud.
  22:59:02.203  human   quality_check     note=The shop never sold this., agrees=False
  22:59:02.203  human   transition        to=needs_human, from=auto_cleared, reason=The shop never sold this.
  Claims:
    [verified_fact] Risk score 50/100, exposure ₹400.00. Score reasons: none given. evidence=[95]
    [verified_fact] 0 earlier events worth ₹0 in 90 days; no fraud confirmed by a human. evidence=[98]
    [verified_fact] Shares a device, address or payout account with 0 other customers; 0 of them have fraud confirmed by a human. evidence=[99]
    [assumption] The customer is acting in good faith. evidence=[95, 98, 99]

  Now level 2: A quality check of case 31 found that the Worker should not clear it.
  Case 34, just as small, waits for a human again.
```
