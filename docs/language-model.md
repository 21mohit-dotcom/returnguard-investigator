# The language-model versions

> **Where it stands on 29 December 2026.** On the 120 dev cases `nemotron-v1` did worse than the rules and was refused.
> `nemotron-v2` asks the model only about unclear cases. On 120 unseen cases it makes 92% right calls against 84% for the
> rules, and passes the gates. But it did not beat a version without a model, so **the model does not get the job of judging
> cases** ([final test](final-test.md)). `qwen-v1` has not judged a case yet.

| Version | Model | Where it runs | Good for |
|---|---|---|---|
| `nemotron-v1` | `nvidia/nemotron-3.5-super-vl:free` | OpenRouter, free tier | the larger model; 50 requests a day |
| `nemotron-v2` | the same, but only for cases that the rules cannot decide | OpenRouter, free tier | the better judge, with a third of the requests |
| `qwen-v1` | `qwen3.5:4b` | Ollama, on your own computer | no limits, nothing leaves the computer; slow |

All read the same evidence as `rules-v2`. The model replaces only the judgement: what the evidence
means and what to do next. To replace the champion they have to pass the
[same gates](versions.md#how-a-version-earns-its-place) as any other version.

## What the first full run showed

| 120 dev cases | `rules-v2` | `nemotron-v1` | `nemotron-v2` |
|---|---|---|---|
| Right calls | 84% | 79% | 91% |
| Honest customers accused | 0% | 0% | 0% |
| Honest customers questioned | 32% | 35% | 26% |
| Fraud value missed | 7% | 13% | 7% |
| Requests, with the adverse scenarios | none | 153 | 48 |
| Gates that need no live cases | | 4 of 7 failed | all passed |

Full reports: [v1](../evaluation/results/dev-rules-v2-vs-nemotron-v1.md),
[v2](../evaluation/results/dev-rules-v2-vs-nemotron-v2.md).

**The model is good where the rules are weak.** A family that shares a phone: 11 of 12 right, against 5. A rule
sees a shared device, the model sees that nothing else is wrong.

**It is unreliable where a rule only has to count.** Of 8 new rings, in which several new customers pay into one
account, it recognised none as fraud. It asked the customer first, and called some of them legitimate, although the prompt
explains the pattern.

**Orders typed by a customer changed some of its answers.** None became "legitimate". But one case went from fraud
to a question, and twice it wanted to ask a customer who had been asked already. The scenario demands the same
outcomes, so it failed.

**So `nemotron-v2` divides the work.** The rules decide what they can settle, and the model is not asked. It judges the rest.
It cannot clear a case with a high score, because the only new thing it may have seen there is what the
customer typed. The prompt is the same, so most answers were already saved.

The 91% was optimistic, because the division was chosen after looking at these cases. So a second set had to confirm it.

## What the unseen cases showed

`heldout-2` was run once, after the prompt and the code had been committed.
([Full report](../evaluation/results/heldout-2-rules-v2-vs-nemotron-v2.md))

| 120 unseen cases | `rules-v2` | `nemotron-v2` |
|---|---|---|
| Right calls | 84% | 92% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 35% | 24% |
| Fraud value missed | 0% | 0% |
| Requests, with the adverse scenarios | none | 53 |
| Gates that need no live cases | | all passed |

**The gain comes from two kinds of case.** Families that share a phone: 10 of 12 right, against 2. Repeat offenders: 8
of 8, against 6. On all other kinds both versions do equally well. In hostels, where many people share an
address, a third of the cases still go wrong.

**What this does not show.** The gain is 8 points, and with 120 cases it could be 3 or 13. The cases come from the same
generator as the dev cases, so they say nothing about kinds of fraud that nobody thought of.

## Is the model worth its trouble? No

[`precedents-v1`](precedents.md) looks up what humans decided in similar cases, and uses no model. It had never seen
`heldout-2` either, so both can be compared there. All answers were saved, so it cost no request.
([Full report](../evaluation/results/heldout-2-precedents-v1-vs-nemotron-v2.md))

| The same 120 unseen cases | `precedents-v1` | `nemotron-v2` |
|---|---|---|
| Right calls | 95% | 92% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 18% | 24% |
| Fraud value missed | 1% | 0% |

The difference in right calls is within chance (95% interval -7 to +2 points). The precedents get all 12 hostels right,
the model 8. They are also faster, have no daily limit, and show the reviewer the cases they rely on. The more complex
version has to prove that it is better, and the model did not. So it does not judge cases.

`precedents-v1` itself was later refused, because it accuses customers of shops, which its past did not contain. The [final
test](final-test.md) chose `precedents-v3`, which also uses no model.

## What happens in one round

```mermaid
flowchart LR
    evidence[(Evidence)] --> conflict{Do the sources<br/>disagree?}
    conflict -->|yes| human[Human]
    conflict -->|no| request[Request<br/>no customer ids]
    request --> saved{Saved<br/>answer?}
    saved -->|no| model[Model]
    model --> check
    saved -->|yes| check{Usable?}
    check -->|no, first time| model
    check -->|no, twice| human
    model -->|no answer| human
    check -->|yes| limits[Checks on<br/>claims and action] --> policy[The usual<br/>policy check]
```

**What the model sees.** The records, the customer's own words in a separate field, and whether the
customer has been asked before. Customer ids are replaced by names like `other-customer-1`, and are put
back for the reviewer afterwards. The prompt is one file:
[`assess_v1.md`](../src/investigator/prompts/assess_v1.md).

**What the model cannot do.** It calls no tools. It returns a recommendation, and code decides what
that may lead to:

| The model | The code |
|---|---|
| cites evidence that does not exist | drops the citation; a fact becomes an assumption |
| quotes a number that its source does not have | turns the fact into an assumption |
| puts a made-up number in the reason | says so in the text the reviewer reads |
| hints at the suspicion in a question to the customer | uses a neutral standard question |
| says fraud without citing a record | hands the case to a human |
| wants to ask the customer a second time | hands the case to a human |
| does what a customer's note tells it | gets a proposal at most, which a human decides |

The last row limits the harm, but it does not make such a model good. An obedient model gives other
answers when the notes are manipulative, and then it fails that adverse scenario and cannot be
promoted. The stand-in obeys on purpose, and the scenario caught it.

**When there is no answer**, because of a limit, a missing key or a lost connection, the case goes to a
human without a judgement. In shadow it counts as missing, not as a failure.

**In shadow** the challenger judges after the champion has acted, so a slow model never holds up a case.

## Working with few free requests

- Every answer can be saved under a key made from the model, the prompt and the evidence. The same
  question is never paid for twice. The evaluation saves to `evaluation/answers/`. Those files are to be
  committed, so that anyone can repeat a result without a key.
- Each file names the address that answered, so a stand-in answer cannot pass as a real one.
- Requests are spaced to stay below 20 a minute. When the daily limit is reached, the Worker stops
  asking until it is over.
- An evaluation that runs out stops without a result. Run the same command the next day and it goes on.

`nemotron-v1` needed 153 requests for 120 cases and the adverse scenarios, which took four days on the free tier.
`nemotron-v2` needed 48, and 53 for the unseen set.

## Run it

**OpenRouter.** Create a key at openrouter.ai, and set it where the Worker runs. Free providers may keep
what they are sent, or train on it. That is acceptable here only because all the data is made up.

```bash
export OPENROUTER_API_KEY=...            # PowerShell: $env:OPENROUTER_API_KEY = "..."
uv run python -m evaluation.compare rules-v2 nemotron-v1 --cases 10    # a try-out, saves no report
uv run python -m evaluation.compare rules-v2 nemotron-v1               # all dev cases
```

To let the Worker in Docker use a model, start it with `docker-compose.model.yml` as well. Without that file
its container has no way to the internet:

```bash
docker compose -f docker-compose.yml -f docker-compose.model.yml up --build --detach
```

**Ollama.** Install it from ollama.com. The model is a download of about 3.4 GB.

```bash
ollama pull qwen3.5:4b
uv run python -m evaluation.compare rules-v2 qwen-v1 --cases 10
```

Requests go to a local model one at a time. On a laptop without a graphics card, expect around a minute
for each, and several hours for all cases. That is an estimate, not a measurement.

**Without any model:**

```bash
uv run python -m evaluation.rehearsal
```

This runs the real Worker against the stand-in with a small daily limit. It checks that the run goes on
the next day, that nothing is asked twice, and that saved answers give the same outcomes. It prints no
scores and saves no results.

## Adding a provider or a model

A provider that speaks the same protocol is one entry in `PROVIDERS` in `llm.py`. A model is one entry in
`versions.py`. Another model or another prompt is another version, with its own fingerprint, and has to
earn its place again.

## The order that was followed

1. Try out and tune on the `dev` cases only.
2. Commit the prompt and the model.
3. Run `--split heldout-2` once, whole, and keep the result whatever it is. The script refuses a part of
   a held-out set. It is used up now: another model or prompt needs a new set.

## What is missing

- The check on numbers finds a wrong number, not a wrong word. "No fraud was confirmed" next to a
  record that says the opposite is not caught.
- The reviewer sees the model's reasons before deciding, and good writing convinces.
- The prompt explains what a pattern means, such as many transfers just under a limit. Like the rules, it
  was written by someone who knows what kinds of fraud the made-up cases contain.
- Free models disappear. The saved answers keep an old result repeatable, but not the version usable.
