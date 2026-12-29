# A transfer that nobody reported

Output of `scripts/demo_stream.py` with a real Apache Fineract and Kafka in Docker, on 29 December 2026. The listener was stopped
while the transfer was made, and started again afterwards. The transfer waited in Kafka. All data is made up.
[How it works](../fineract.md#fineract-announces-every-transfer-itself)

```text
$ docker compose stop stream
$ uv run python scripts/demo_stream.py --receipt TRF-7001 --only-send
agent-ravi has sent ₹9,500 in Fineract, receipt TRF-7001. Nobody told the Worker.

$ docker compose start stream
$ uv run python scripts/demo_stream.py --receipt TRF-7001 --only-wait
Waiting for Fineract to announce it. It does that once a minute.

Case 4: awaiting_approval
  08:18:00.284  system  case_opened       event_id=fineract-withdrawal-12, risk_score=75, exposure_inr=9500.00, expected_loss_inr=7125.00
  08:18:00.482  worker  transition        to=investigating, from=new, reason=Picked up from the queue.
  08:18:00.502  worker  tool_call         tool=get_transaction, effect=allow, evidence_ids=[13]
  08:18:00.520  worker  tool_call         tool=get_customer_history, effect=allow, evidence_ids=[14]
  08:18:00.535  worker  tool_call         tool=find_linked_customers, effect=allow, evidence_ids=[15]
  ...
```

The listener's own line for it:

```text
08:18:00,299 investigator.stream Withdrawal(account_id=2, withdrawal_id=12, announced_at=2026-12-29 08:17:01 UTC): opened
```

Fineract made the event at 08:17:01 and sent it with its next round, a minute later. After that, the case opened at once.
