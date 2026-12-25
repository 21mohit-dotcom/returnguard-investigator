# Architecture

```mermaid
flowchart LR
    sources[ReturnGuard, agent transfers] -->|event| api
    customer[Customer reply] --> api
    human[Reviewer] -->|decide, close, set limits| api

    subgraph API process
        api[api.py] --> intake[intake.py]
        api --> review[review.py]
    end

    subgraph Worker process
        flow[worker.py<br/>investigate, follow_up] --> door[executor.py]
        door --> policy{policy.py}
        policy -->|allowed| tools[tools.py]
        flow --> weigh[assessment.py<br/>weigh and verify]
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
    weigh --> ledger
```

## One investigation

1. An event arrives. In one database transaction the API saves the event, opens a case and queues
   the investigation. The queue is sorted by expected loss: fraud probability × money at risk.
2. The Worker calls its three read tools. Each result is stored as evidence with its source, a
   content hash, and a trust level.
3. The evidence is weighed. The result is a recommendation and a list of claims, each labelled
   *verified fact*, *assumption* or *insufficient evidence*.
4. `verify_claims` checks the labels. A "fact" that cites nothing, cites evidence that does not
   exist, or rests only on what a customer typed is downgraded to an assumption.
5. The Worker proposes an action or hands the case over. Then the investigation ends. It does not
   sit waiting: a human's or customer's answer moves the case on, and a reply queues a new round.
6. Every minute `follow_up` looks for cases that have waited too long. A customer gets one
   reminder, then a human takes over. A reviewer is reminded, but nothing is decided for them.

## Why a crash loses nothing

Every step of an investigation is one Postgres transaction. That same transaction saves DBOS's
checkpoint for the step. So a step and the record that it is finished cannot disagree. A restarted
Worker skips the steps that have a checkpoint and continues with the next.

This works because every tool today reads or writes only our own Postgres. A call to another
system, such as ReturnGuard, cannot share the transaction. It will need its own retries, and must be
safe to repeat.

## What a customer types is data

A customer's note or reply is stored with trust `untrusted_text`. It cannot support a verified fact
by itself, and it cannot trigger an action: actions come only from tool calls, which the policy
checks without reading any text. The rules ignore it; a language model will read it, which is why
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
| `traces` | everything that happened | read; add as itself |
