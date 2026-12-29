# ReturnGuard Investigator

A Worker that investigates suspicious returns and transactions. It gathers evidence, keeps facts
apart from assumptions, proposes what to do, and follows up on unanswered cases. A human makes
every decision that affects a customer.

It takes over where [ReturnGuard](https://github.com/21mohit-dotcom/Return_risk_Analyser) stops:
ReturnGuard gives a transaction a risk score, and this Worker finds out what is behind the score.

> **Status: a working Worker with rule-based judgement.** The case workflow, permission checks,
> approvals, follow-up and crash recovery work and are tested. The Worker reads records from
> ReturnGuard and Apache Fineract, and cannot write to either. New versions run in shadow, are
> measured against the current one, and need a human to be promoted. It learns from cases that humans
> closed, and can earn the right to clear small cases alone. A language model that judges
> everything did worse than the rules. One that judges only what the rules leave open did better on the test cases it was
> built with, and did no better on unseen ones than looking up similar past cases, so no model is needed.
> See [what comes next](#what-comes-next).

## What the Worker can never do

It cannot block a customer, authorise or refund money, change a risk rule, raise its own autonomy,
promote its own new version, or close a case with a verdict. If it has [earned level 3](docs/autonomy.md), it may
close the investigation of a small case that looks harmless. That releases no refund and no transfer
anywhere. Five layers stop it from doing more:

| Layer | What it does | Where |
|---|---|---|
| No such tool | The Worker has twelve tools. None can do these things, and registering one with a reserved name raises an error. | `tools.py` |
| Policy check | Runs before every tool call. Anything not explicitly allowed is denied and written to the trace. | `policy.py` |
| Database rights | The Worker's database user has no right to write a decision, change the limits, choose its version, or edit history. | `migrations/versions/0002_guardrails.py` |
| No way out | The Worker's container has a network that only leads to the database and the gateway. `scripts/check_network.py` tries it. | `docker-compose.yml` |
| Separate processes | Reviewer keys and human actions exist only in the API process. The logins to ReturnGuard and Fineract exist only in the read-only gateway. | `config.py`, `review.py`, `gateway.py` |

`tests/test_guardrails.py` attacks the database rights directly, using the Worker's own database login.

## Run it

You need Docker, and [uv](https://docs.astral.sh/uv/) for the demo script.

```bash
docker compose up --build --detach
uv run python scripts/demo.py
```

The demo tells four stories and prints the trace of each: a fraud ring caught through a shared
payout account, a duplicate event with a note that tries to give the Worker orders, an unclear
case that ends with a human, and an action that is blocked. The same output is in
[docs/traces/first-run.md](docs/traces/first-run.md). The API and its docs are at
http://localhost:8010/docs (event key `local-event-key`, reviewer key `local-reviewer-key`).

If you ran a version from before pgvector, start with an empty database: `docker compose down --volumes`.

To see recovery, stop the Worker while cases are open and start it again:

```bash
docker compose kill worker
docker compose start worker
```

With several Workers nothing has to be started again. Another one takes over
([how](docs/architecture.md#why-a-crash-loses-nothing)):

```bash
docker compose up --detach --scale worker=3
```

## Watch it work

![The cases that need a decision](docs/images/cases.png)

Open http://localhost:8010, press *Open the demo*, and let made-up transactions come in:

```bash
uv run python scripts/live.py
```

The first page shows what needs a decision. The rest shows each case from the event to the human's decision, what was blocked, what recovered
after a crash, whether a new version may take over, and whether the Worker
[reaches its targets](docs/business-goal.md). [More about it](docs/dashboard.md)

## See a new version earn its place

```bash
uv run python scripts/demo_versions.py
```

`rules-v2` starts in shadow, is refused, watches 21 live cases, passes the gates, is promoted by a
human, handles a case, and is taken back with one call.
[Example output](docs/traces/versions.md) · [How it works](docs/versions.md)

## See it learn, and earn some freedom

```bash
uv run python scripts/demo_autonomy.py
```

Asking for level 3 is refused until humans have agreed with the Worker on 30 small cases. Then it clears
such cases alone, a hidden sample goes to a human, and one mistake takes the level away again.
[How it works](docs/autonomy.md)

```bash
uv run python scripts/demo_learning.py
```

The Worker looks through closed cases for its own mistakes and suggests a version of itself, in one sentence per lesson. On 600 new
cases the suggestion for `rules-v2` accuses 4% of honest customers against 18%. It still has to pass every gate, and a human
promotes it. It can never learn to accuse somebody. [How it works](docs/learning.md)

**The best version is `precedents-v3`.** On 600 new made-up cases it makes 82% right calls, against 73% for `rings-v1` and 60%
for `rules-v2`, and accuses no more honest customers. The rules for this verdict were committed before the test, and they
refused the candidate before it. [The final test](docs/final-test.md)

It follows links like `rings-v1`, and where that cannot decide, it looks at how humans closed the ten most similar cases.
[How that works](docs/precedents.md)

`rings-v1` follows links between customers for three steps, and no longer blames people for using the same
shop's phone as a fraudster. On other held-out cases, with such shops in them, it accuses 4% of honest customers
against 18%. [More](docs/rings.md)

## Let a language model judge

```bash
uv run python -m evaluation.rehearsal     # with stand-in answers, no key and no model needed
```

On 120 dev cases, `nemotron-v1`, which judges everything, makes 79% right calls against 84% for `rules-v2`, and is
refused. `nemotron-v2` asks the model only where the rules cannot decide. On 120 unseen cases it makes 92% against
84%, and accuses no honest customer. But looking up similar cases does as well without a model, so
the model does not get the job. A third version runs on your own computer with Ollama. The model only weighs the evidence. It has no tools, and code checks its citations and numbers.
Answers are saved, so a run that hits a daily limit goes on the next day.
[How it works and how to run it](docs/language-model.md)

## Run it with ReturnGuard and Fineract

```bash
docker compose -f docker-compose.yml -f docker-compose.returnguard.yml up --build --detach
```

ReturnGuard is its public demo. A feed opens cases from the returns it has put on hold.
`scripts/live.py` adds transfers by shop agents, among them two customers with one payout account.

With a real Apache Fineract too, which needs about 2 GB of memory and a minute or two the first time:

```bash
docker compose -f docker-compose.yml -f docker-compose.returnguard.yml -f docker-compose.fineract.yml up --build --detach
uv run python scripts/seed_fineract.py    # waits for Fineract, then adds made-up customers
uv run python scripts/demo_sources.py
uv run python scripts/demo_stream.py      # a transfer that only Fineract knows about becomes a case
```

Fineract announces every transfer itself, through Kafka. [How that works](docs/fineract.md)

**Starting from ReturnGuard.** Every held return has a fixed address here:
`http://localhost:8010/returnguard/<return id>`. It opens the investigation, or offers to start one at
once. The case links back to ReturnGuard, where a human decides the refund. ReturnGuard gets a button and a
page that lead here. [How the two fit together](docs/returnguard.md)

The Worker compares what was reported with what the source has on record. If they disagree, or the
source does not answer, a human gets the case. Example output:
[docs/traces/sources.md](docs/traces/sources.md).

## Test it

```bash
docker compose up -d db
uv run pytest
```

The tests use their own database, `investigator_test`. They include killing a real Worker process
before and after each of its seven commits, killing or freezing some of several Workers, and checking that nothing is lost
or repeated.
The gateway is tested with recorded answers from the real ReturnGuard and Fineract.

## How good is it?

```bash
uv run python -m evaluation.run
```

This runs the real Worker on 120 made-up cases, compares it with two simple alternatives, and then
makes things go wrong. It takes about two minutes.

|  | Everything to a human | Score only | Worker, simple rules |
|---|---|---|---|
| Right call | 15% | 60% | 54% |
| Honest customers accused | 0% | 24% | 5% |
| Fraud value missed | 0% | 61% | 32% |
| Human minutes per case (assumed) | 20.0 | 3.0 | 6.6 |

These are the numbers of `rules-v1`, the baseline. On 120 held-out cases `rules-v2` makes 87% right
calls against 56%. [Read what that proves and what it does not](docs/versions.md#the-first-challenger).

The simple rules accuse far fewer honest customers than the score alone and miss about half as much
fraud, but they miss too much to be trusted. They passed all four adverse scenarios: manipulative
text, repeated events, a tool outage and repeated crashes.
[Full results](evaluation/results/dev.md) · [What they mean](docs/evaluation.md)

## How a case moves

```mermaid
stateDiagram-v2
    [*] --> new: event with score 41 or more
    new --> investigating: Worker
    investigating --> awaiting_approval: Worker proposes
    investigating --> needs_human: Worker hands over
    investigating --> auto_cleared: Worker, level 3 and small amounts only
    awaiting_approval --> closed_legit: human
    awaiting_approval --> closed_fraud: human
    awaiting_approval --> awaiting_info: human approves a question
    awaiting_approval --> needs_human: human rejects
    awaiting_info --> investigating: customer replies
    awaiting_info --> needs_human: no reply
    needs_human --> investigating: human retries
    needs_human --> closed_legit: human
    needs_human --> closed_fraud: human
    auto_cleared --> closed_legit: human check confirms
    auto_cleared --> needs_human: human check finds a mistake
```

## How much freedom the Worker has

A human sets the level with `POST /limits`. Every change is kept with a name and a reason.
`enabled: false` is the kill switch: the Worker stops, and its cases go to humans. Only a manager can change this, or promote a
version. An analyst, such as `local-analyst-key`, decides cases and nothing else.

| Level | The Worker may |
|---|---|
| 0 Shadow | investigate and take notes; humans get every case |
| 1 Suggest | also propose how to close a case |
| **2 Assist (default)** | also propose a question to the customer |
| 3 Bounded | also clear cases that look legitimate, up to an exposure limit. [It has to earn this](docs/autonomy.md) |

## Code map

| File | Job |
|---|---|
| `states.py` | the workflow above, as one table |
| `policy.py` | the permission check |
| `tools.py` | every tool the Worker has |
| `executor.py` | the single door to the tools |
| `assessment.py` | weighing evidence, and checking that facts are cited |
| `worker.py` | the Worker process: investigation and follow-up |
| `sources.py` | what the Worker may learn from other systems |
| `gateway.py` | the read-only gateway to ReturnGuard and Fineract |
| `feed.py` | brings in returns that ReturnGuard has put on hold |
| `stream.py`, `transfer_score.py` | hears of transfers from Fineract, and scores them |
| `crew.py` | several Worker processes, and taking over from one that died |
| `versions.py`, `patterns.py` | every version of the Worker, and the judgement of the second one |
| `llm.py` | asks a language model, saves answers, respects free limits |
| `model_judge.py`, `prompts/` | what a model gets to see, and what its answer may lead to |
| `rings.py` | the version that follows links over several steps |
| `precedents.py` | similar past cases, and the version that learns from them |
| `autonomy.py` | earning level 3, quality checks, and losing it again |
| `release.py` | shadow record, gates, promotion and going back |
| `intake.py` | events and customer replies |
| `review.py` | what humans do |
| `outcomes.py` | whether the Worker reaches its targets on live cases |
| `api.py` | HTTP endpoints |
| `dashboard.py`, `web/` | the dashboard: what it asks, and the page itself |
| `models.py` | database tables |

`evaluation/` holds the made-up cases, their true answers and the scoring. The Worker never sees it.

More: [business goal](docs/business-goal.md) · [context, harness, models, data](docs/engineering.md) · [Fineract](docs/fineract.md) · [architecture](docs/architecture.md) · [evaluation](docs/evaluation.md) · [language model](docs/language-model.md) · [dashboard](docs/dashboard.md) · [public demo](docs/hosting.md) · [autonomy](docs/autonomy.md) · [precedents](docs/precedents.md) · [rings](docs/rings.md) · [other frameworks](docs/frameworks.md) · [decisions](docs/adr) · [journal](docs/journal.md)

## Limits of this version

- All data is made up or public. Nothing here has been measured on real fraud.
- Sending a message to a customer is simulated: the approved text is written to the trace.
- Reviewers have two roles, analyst and manager, set on the server. A real system would connect the company's login.
- ReturnGuard's amounts are in Brazilian reais. They are converted at a fixed demo rate of ₹16.
- The targets on the *Results* screen are proposals. A business has to set its own.
- The evaluation runs without ReturnGuard and Fineract, so it does not show yet what they add.
- The rules use records from ReturnGuard and Fineract to find conflicts and confirmed fraud. They do
  not yet judge patterns in them. A reviewer sees those in the evidence.

## What comes next

1. A trial with real reviewers, to measure what the evidence saves them. The minutes in the evaluation are assumptions.

## Licence

Copyright 2026 Mohit Sharma. Licensed under the [Apache License 2.0](LICENSE). The IBM Plex fonts of the dashboard
have [their own licence](src/investigator/web/fonts/LICENSE.txt).
