# Fineract: what works, what would come next, and what could go back

Fineract's own documentation lists [fraud monitoring](https://github.com/apache/fineract/blob/develop/fineract-doc/src/docs/en/chapters/architecture/system.adoc)
among the systems that stand *around* the core. They connect through the API or the event stream, and never
through its database. This Worker follows that.

## What works today

```mermaid
flowchart LR
    report[Reported or announced transfer] --> api[Investigator API]
    api --> worker[Worker]
    worker -->|asks for one transfer| gateway[Read-only gateway]
    gateway -->|GET, a user that may only read| fineract[(Apache Fineract)]
```

- A transfer is a withdrawal from a savings account, found by its receipt number.
- The gateway returns the amount, the day, whether it was reversed, and what came before it. No names.
- If Fineract knows another amount, or no such transfer, a human gets the case.
- It runs against a real Fineract in Docker, on every push. [Example output](traces/sources.md)

Its login can read clients and savings accounts. The setup script checks that Fineract refuses a write.

## Fineract announces every transfer itself

Nobody has to report a transfer. Fineract has a
[reliable event framework](https://github.com/apache/fineract/blob/develop/fineract-doc/src/docs/en/chapters/architecture/reliable-event-framework.adoc):
it saves an event together with the transaction and sends it to Kafka, at least once and in Avro.

```mermaid
flowchart LR
    fineract[(Apache Fineract)] -->|SavingsWithdrawalBusinessEvent| kafka[(Kafka)]
    kafka --> stream[stream.py]
    stream -->|which transfer was that?| gateway[Read-only gateway]
    gateway -->|GET| fineract
    gateway -->|the transfer, with a score| stream
    stream -->|event| api[Investigator API]
```

```bash
uv run python scripts/demo_stream.py    # makes a transfer in Fineract, and tells nobody
```

[Example output](traces/announced-transfer.md), with the listener stopped in between.

| Question | Answer |
|---|---|
| Can a transfer get lost? | A message counts as read only after the API has stored the event. While the listener, the gateway or the API is down, it waits in Kafka. |
| Can one be counted twice? | It can arrive twice. The event id is made from Fineract's own transaction id, so the second one is recognised. |
| Can somebody fake one? | A message only says *that* there was a withdrawal. Amount, customer and payee are read from Fineract. |
| What if Fineract changes its format? | A changed schema gets a new name there. The listener then stops and says so, and the messages wait. It never skips one in silence. |

**The score.** ReturnGuard scores returns, and nothing scores transfers. So `transfer_score.py` gives points for a new customer, a
busy day, an unusual amount and a new payee, and says which. One of these alone never opens a case. The points are a
judgement, not a measurement: there is no public data on fraud against agents to fit them to. A bank would put its own score here.

**Not covered.** Only withdrawals count as transfers. A transfer that is reversed later is noticed when the Worker reads
the record, but the reversal itself is not listened for.

## What could go back to Fineract

Read on 26 December 2026, at commit `d17104f`. Nothing has been proposed to the project yet.

| Idea | Why it would help others | Size |
|---|---|---|
| Say in the event chapter that every message starts with 10 bytes, Avro's mark and the schema's fingerprint. The chapter shows only the Java side, which hides them. We found out when our first message could not be read | Everyone who reads the events without Java needs it | small |
| Correct the event chapter: it names ActiveMQ as the only supported channel, while the settings and the appendix also have Kafka | Whoever plans an integration reads that chapter first | small |
| Fill in the command hooks chapter, which still says "TBD" in several places | It is one of the extension points that the architecture chapter points to | medium |
| A small example of an outside system: a read-only user, one event consumer, and a check against the API | The documentation names such systems, and this repository has one that works | medium |

The Worker itself should stay outside. Fineract's documentation asks to keep the core small, and nothing
here needs to run inside a bank's transaction.
