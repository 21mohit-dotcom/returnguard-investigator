# Architecture

What the judgement gets to see, which models are used and how the data fits together are on
[a page of their own](engineering.md).

```mermaid
flowchart LR
    payments[Payment system] -->|event| api
    guard[ReturnGuard] -->|read only| gateway[gateway.py<br/>holds the logins]
    bank[Apache Fineract] -->|read only| gateway
    bank -->|announces every transfer| kafka[(Kafka)] --> stream[stream.py] -->|event| api
    gateway -->|the transfer, with a score| stream
    gateway -->|held returns| feed[feed.py] -->|event| api
    gateway -->|one record| flow
    customer[Customer reply] --> api
    human[Reviewer] -->|decide, close, set limits| web[dashboard] --> api

    subgraph API process
        api[api.py] --> intake[intake.py]
        api --> review[review.py]
    end

    subgraph Worker process
        flow[worker.py<br/>investigate, follow_up] --> door[executor.py]
        door --> policy{policy.py}
        policy -->|allowed| tools[tools.py]
        flow --> weigh[champion judges<br/>assessment.py]
        flow --> watch[challenger judges<br/>in shadow]
    end

    subgraph Postgres
        cases[(cases, events,<br/>links)]
        ledger[(evidence, claims,<br/>actions, approvals, traces)]
        limits[(worker_settings)]
        queue[(DBOS queue<br/>and checkpoints)]
    end

    intake --> cases
    intake -->|same transaction| queue
    review --> ledger
    review --> limits
    queue --> flow
    limits -->|read before every call| policy
    tools --> cases
    door --> ledger
    weigh <-->|language-model<br/>versions only| llm[llm.py<br/>OpenRouter or Ollama]
    weigh --> ledger
    watch --> judged[(judgements)]
    judged --> release[release.py<br/>gates]
    human -->|promote, go back| release
    release --> chosen[(releases)] -->|which version| flow
```

## One investigation

1. An event arrives. In one database transaction the API saves the event, opens a case and queues
   the investigation. The queue is sorted by expected loss: fraud probability × money at risk.
2. The Worker calls its three read tools, and a fourth that asks the system the case came from:
   ReturnGuard for a return, Fineract for a transfer. Each result is stored as evidence with its source, a
   content hash, and a trust level.
3. The evidence is weighed. The result is a recommendation and a list of claims, each labelled
   *verified fact*, *assumption* or *insufficient evidence*.
4. `verify_claims` checks the labels. A "fact" that cites nothing, cites evidence that does not
   exist, quotes a number that its source does not have, or rests only on what a customer typed is
   downgraded to an assumption.
5. The Worker proposes an action or hands the case over. Then the investigation ends. It does not
   sit waiting: a human's or customer's answer moves the case on, and a reply queues a new round.
6. Every minute `follow_up` looks for cases that have waited too long. A customer gets one
   reminder, then a human takes over. A reviewer is reminded, but nothing is decided for them.

## Why a crash loses nothing

Every step of an investigation is one Postgres transaction. That same transaction saves DBOS's
checkpoint for the step. So a step and the record that it is finished cannot disagree. A restarted
Worker skips the steps that have a checkpoint and continues with the next.

**Several Workers at once.** `docker compose up --detach --scale worker=3` starts three. They share one queue, and each case goes to one
of them. Every process holds a numbered seat, a lock in Postgres that lasts as long as its connection. When it
dies, the lock is gone at once, and within five seconds another process sees the empty seat and finishes its cases. If a whole computer
disappears without a goodbye, Postgres needs about 25 seconds to notice. A busy Worker uses up to 25 database connections, so
count them before you start many.

A process that was only cut off for a moment may wake up while somebody else is finishing its case. That is safe:
of two processes at the same step, only one can save it. `tests/test_crew.py` kills, freezes and cuts off real processes. ([ADR 11](adr/011-seats-instead-of-heartbeats.md))

A question to ReturnGuard or Fineract cannot share that transaction, so it is a step of its own
between two transactions. The first checks the policy and says what to ask. The second checks the
policy again and stores the answer. A crash in between means the question is asked again, which is
safe because it only reads. Without an answer after four tries, the case goes to a human. A question to a
[language model](language-model.md) works the same way.

## When two sources disagree

The Worker compares the reported customer and amount with the system of record. If they differ, or the
record is missing, reversed or already decided, it says so as *insufficient evidence* and hands the
case over. It does not pick a winner. ([ADR 6](adr/006-read-only-gateway.md))

## What a customer types is data

A customer's note or reply is stored with trust `untrusted_text`. It cannot support a verified fact
by itself, and it cannot trigger an action: actions come only from tool calls, which the policy
checks without reading any text. The rules ignore it; a language model reads it, which is why
these limits sit outside the assessment.

## Tables

| Table | Holds | The Worker may |
|---|---|---|
| `events` | what was reported, unchanged | read |
| `cases` | one per suspicious transaction | read; change the state, but not close |
| `evidence`, `claims` | what was found and concluded | read, add |
| `actions` | writes made or requested | read, add |
| `approvals` | human answers | read; ask, but not answer |
| `entity_links` | who shares a device, address or payout account | read |
| `worker_settings` | kill switch and autonomy level, with history | read |
| `releases`, `comparisons` | which version is in force, and the measurements behind it | read |
| `judgements` | what the champion and the challenger made of each case | read, add |
| `case_vectors` | each case as numbers, to find [similar ones](precedents.md) | read, add |
| `suggestions` | [versions that the Worker suggests](learning.md), with their lessons | read, add |
| `quality_checks` | [which clearances a human checks](autonomy.md), and the result | count what is waiting |
| `traces` | everything that happened | read; add as itself |
