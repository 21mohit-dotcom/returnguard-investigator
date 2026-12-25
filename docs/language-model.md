# The language-model versions

> **The first real run is under way.** `nemotron-v1` is judging the 120 dev cases, 50 free requests a
> day. There is no score until all of them are done. Its answers so far are in
> [`evaluation/answers`](../evaluation/answers). `qwen-v1` has not judged a case yet.

| Version | Model | Where it runs | Good for |
|---|---|---|---|
| `nemotron-v1` | `nvidia/nemotron-3.5-super-vl:free` | OpenRouter, free tier | the larger model; 50 requests a day |
| `qwen-v1` | `qwen3.5:4b` | Ollama, on your own computer | no limits, nothing leaves the computer; slow |

Both read the same evidence as `rules-v2`. The model replaces only the judgement: what the evidence
means and what to do next. To replace the champion they have to pass the
[same gates](versions.md#how-a-version-earns-its-place) as any other version.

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

The first ten cases needed 11 requests. All 120 with the adverse scenarios may need around 160, so three
to four days on the free tier.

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

## The order of the first real comparison

1. Try out and tune on the `dev` cases only.
2. Commit the prompt and the model.
3. Run `--split heldout-2` once, whole, and keep the result whatever it is. The script refuses a part of
   a held-out set.

## What is missing

- The check on numbers finds a wrong number, not a wrong word. "No fraud was confirmed" next to a
  record that says the opposite is not caught.
- The reviewer sees the model's reasons before deciding, and good writing convinces.
- The prompt explains what a pattern means, such as many transfers just under a limit. Like the rules, it
  was written by someone who knows what kinds of fraud the made-up cases contain.
- Free models disappear. The saved answers keep an old result repeatable, but not the version usable.
