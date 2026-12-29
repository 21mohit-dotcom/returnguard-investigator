# How it is engineered: context, harness, models, data, agents, evaluation

One page on what each part does, why it is that way, and what is not there. Links lead to the details.

## Context: what the judgement gets to see

```mermaid
flowchart LR
    prompt[Instructions<br/>one file, part of the version] --> build
    records[Records<br/>source, trust level, hash] --> build
    past[Ten similar closed cases<br/>the precedents versions] --> build
    typed[What the customer typed<br/>kept apart, max 1,000 letters] --> build
    build{Same evidence,<br/>same text} --> judge[Judgement] --> verify[Check citations<br/>and numbers]
```

| Question | Answer here |
|---|---|
| Instructions | One prompt file. Its text is part of the version's fingerprint, so nobody can change it unseen. |
| Memory | The database. Closed cases are the long-term memory, and they enter as evidence that a reviewer can open. |
| Trusted information | Every item has a trust level. Customer text is `untrusted_text` and cannot support a fact. |
| Provenance | Source, reference, time and content hash are stored with every item. Every fact cites one. |
| Conflicting data | If our record and the source disagree, no rule and no model picks a winner. A human gets both. |
| Privacy | A model never sees customer ids. They are replaced by names like `other-customer-1`. |
| Size | A fixed handful of records per case. Nothing has to be shortened or summarised. |

## Harness: what surrounds the judgement

| Concern | How | Tested by |
|---|---|---|
| Tool execution | One door for every tool call: check, run, record, in one transaction | `test_investigation.py` |
| Permissions | A policy table in Python, and again as rights in Postgres | `test_policy.py`, `test_guardrails.py` |
| Human approval | The Worker can ask for one and has no right to write the answer | `test_guardrails.py` |
| Who may change the Worker | Only managers change its limits or version. Other reviewers decide cases | `test_sources.py` |
| Saved state | Each step and its checkpoint are one commit | `test_crash_recovery.py` |
| Several Workers | A numbered seat for each process, held by its database connection. Whoever finds an empty seat with unfinished work takes over | `test_crew.py` |
| Doing things once | Events by sender and id, actions by a key made from their content | `test_investigation.py` |
| Failure | Retries, then a human, with the reason. Never a guess | `test_sources.py` |
| Stopping | A kill switch that is read before every call | `test_investigation.py` |

More: [architecture](architecture.md), and why the limits are [in the database too](adr/003-guardrails-in-the-database.md).

## Inference: when a model, and which one

| Part of the job | Method | Why |
|---|---|---|
| Is this return risky? | ReturnGuard's CatBoost model | Many past examples with labels, and an answer in milliseconds |
| Limits, permissions, conflicts, amounts | Plain code | There is one right answer, and it must be the same every time |
| Known patterns | Rules | Few, clear, and a reviewer can read them |
| "What did humans decide in cases like this?" | Nearest neighbours on eleven numbers | Learns without training, and shows its examples |
| Weighing evidence that points both ways, and free text | A language model | The one place where rules run out |

How the models were chosen:

| | `nemotron-v1` | `qwen-v1` |
|---|---|---|
| Capability | Larger. It can be asked for JSON in a fixed form. | Small enough for a laptop |
| Cost | Free, 50 requests a day | Free |
| Speed | Half of the first 85 answers took 3.4 seconds or less | About a minute without a graphics card (an estimate) |
| Privacy | The provider may keep what it gets, so made-up data only | Nothing leaves the computer |
| Quality | Worse than the rules alone, better when it judges only unclear cases ([unseen cases](language-model.md#what-the-unseen-cases-showed)) | Not measured |

For real customers' data only the local model, or a provider with a contract, would do. The champion today
needs no model at all. [More](language-model.md)

## Data: five views of the same cases, in one database

| Kind | Where | Used for |
|---|---|---|
| Structured | `events`, `cases` | the queue, history, amounts |
| Documents | `evidence.payload` (JSON), customers' texts | records from other systems, exactly as they came |
| Relationships | `entity_links` | who shares a device, address or payout account, and [chains](rings.md) of up to three steps |
| Vectors | `case_vectors` (pgvector) | similar past cases |
| Execution history | `traces`, `actions`, DBOS checkpoints | recovery, audit, and the numbers on the Results screen |

They work together in one investigation: an event brings a customer, the links lead to another one, their
closed case says fraud, and the trace shows how that was found. Because it is one database, all of it is
saved in one transaction.

**Limits.** Links are looked up with a few ordinary queries for each case. Finding whole communities in millions of
customers would need a graph database or a nightly job. There are no long documents, so there is no document
search.

## Several agents: where it adds value

| Role | What it does | Can it act? |
|---|---|---|
| Champion | Judges the case | Proposes, within its level |
| Challenger | Judges the same evidence afterwards | No. Its opinion is stored for the comparison |
| Follow-up | Reminds a customer or reviewer, and hands over what waits too long | Only that |
| Gateway | Reads from ReturnGuard and Fineract | Only reads |

They are separate roles with separate rights, and they do not talk to each other in free text. A planner with
sub-agents was left out: a case takes a handful of short reads, so there is no work to divide.
[When that would change](frameworks.md#if-the-job-changed)

## Evaluation

Known answers, held-out sets that are used once, four adverse scenarios, and fixed gates.
[Evaluation](evaluation.md) · [Versions](versions.md) · [Results on live cases](business-goal.md)
