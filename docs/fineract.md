# Fineract: what works, what would come next, and what could go back

Fineract's own documentation lists [fraud monitoring](https://github.com/apache/fineract/blob/develop/fineract-doc/src/docs/en/chapters/architecture/system.adoc)
among the systems that stand *around* the core. They connect through the API or the event stream, and never
through its database. This Worker follows that.

## What works today

```mermaid
flowchart LR
    report[Reported transfer] --> api[Investigator API]
    api --> worker[Worker]
    worker -->|asks for one transfer| gateway[Read-only gateway]
    gateway -->|GET, a user that may only read| fineract[(Apache Fineract)]
```

- A transfer is a withdrawal from a savings account, found by its receipt number.
- The gateway returns the amount, the day, whether it was reversed, and what came before it. No names.
- If Fineract knows another amount, or no such transfer, a human gets the case.
- It runs against a real Fineract in Docker, on every push. [Example output](traces/sources.md)

Its login can read clients and savings accounts. The setup script checks that Fineract refuses a write.

## What would come next: listening instead of being told

Today a payment system has to report a transfer to `POST /events`. Fineract could do that itself through its
[reliable event framework](https://github.com/apache/fineract/blob/develop/fineract-doc/src/docs/en/chapters/architecture/reliable-event-framework.adoc).
It saves an event together with the transaction and sends it to a message channel, at least once and in Avro.

| Fineract sends | The Investigator already has |
|---|---|
| Events at least once, so sometimes twice | Duplicates are recognised by sender and event id |
| An `idempotency_key` for each event | It would be our `event_id` |
| `SavingsWithdrawalBusinessEvent` with account, amount and payment details | The fields of an event, except a risk score |

Missing: a consumer for the channel, and something that scores a transfer. ReturnGuard scores returns, not
transfers. This is a plan and has not been built.

## What could go back to Fineract

Read on 26 December 2026, at commit `d17104f`. Nothing has been proposed to the project yet.

| Idea | Why it would help others | Size |
|---|---|---|
| Correct the event chapter: it names ActiveMQ as the only supported channel, while the settings and the appendix also have Kafka | Whoever plans an integration reads that chapter first | small |
| Fill in the command hooks chapter, which still says "TBD" in several places | It is one of the extension points that the architecture chapter points to | medium |
| A small example of an outside system: a read-only user, one event consumer, and a check against the API | The documentation names such systems, and this repository has the read-only half working | medium |

The Worker itself should stay outside. Fineract's documentation asks to keep the core small, and nothing
here needs to run inside a bank's transaction.
