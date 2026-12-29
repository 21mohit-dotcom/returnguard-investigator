# The dashboard

It shows the Worker at work, and it is where a human decides. It is not a page of risk charts: the
subject of every screen is something the Worker did, wants to do, or may not do.

Open http://localhost:8010 and press *Open the demo*. That button signs in with the demo key from the
README and appears only on your own computer. To fill the page with made-up cases:

```bash
uv run python scripts/live.py
```

The script reports a transaction every few seconds and answers questions as the customer. It never
decides anything. That is for the person at the screen.

| Screen | What it answers |
|---|---|
| Cases | What needs my decision, and what does the Worker say about it? |
| Results | What does the Worker add to the score alone, and does it reach its [targets](business-goal.md) on live cases? |
| Activity log | What was blocked, what failed and recovered, what did people decide, in all cases? |
| Versions | Which version works, which one is on trial, may it take over, and what has the Worker [learned from decisions](learning.md)? |
| Limits | What may the Worker do at each level, what can it never do, and who decided that? |

![The cases that need a decision](images/cases.png)

**One case.** The question comes first, with every possible answer as a button. Agreeing takes one click.
Deciding otherwise needs a reason, which is kept. Below it is what is known, what the Worker assumes and
what is not known, and then the customer's own words, kept apart.

![A case with a suggestion](images/case.png)

**Everything that happened** opens on request. It has three lanes: outside, Worker and person. Every
handover is visible as a change of lane. **Records behind this** has the original data, its source, the
time it was read and its hash.

![The story of a case](images/story.png)

## Why it looks like this

The first design was tried by its first real user on 26 December 2026. It was confusing: transaction codes
instead of names, raw data with the same weight as the decision, words like "level 2 Assist" without an
explanation, and closing a case against the suggestion took two buttons in the right order. The new one
follows these rules:

| Rule | From | Here |
|---|---|---|
| Show first what is needed now, and the rest on request | [progressive disclosure](https://nngroup.com/articles/progressive-disclosure/) | history and records are closed until someone opens them |
| Speak the user's language, and make options visible | [heuristics for complex applications](https://www.nngroup.com/articles/usability-heuristics-complex-applications/) | names and sentences instead of codes, all answers as buttons |
| Only what is needed to choose a case, and its status at the end of the row | [case lists of the UK Ministry of Justice](https://design-patterns.service.justice.gov.uk/pages/case-list/) | who, why, what the Worker says, since when |
| A queue in order of priority, then one page with the reasons and related payments | [Stripe's review queue](https://docs.stripe.com/radar/reviews) | biggest expected loss first, and "Next" after each decision |
| Say what exactly is being approved | [approval screens for agents](https://uxdesign.cc/human-in-the-loop-ai-needs-more-than-an-approve-button-682a1b9e45d3) | "Agree, it is fraud" instead of "Approve", and what will not happen |

The sentences are made from the records in `web/plain.js`. They add nothing: the record is one click away.

## Results

The page opens with a test: the same made-up cases, judged by the score alone and by the version that works now. The numbers
come from `evaluation/results` through `python -m evaluation.published`, and a test checks that they match. `rules-v1`
makes fewer right calls than the score alone, because it hands many cases to a person. The page shows that too.

![The Worker against the score alone](images/results.png)

## Coming from ReturnGuard

Colours, font, top bar and the way buttons go down when pressed are those of ReturnGuard, and its name in the bar leads back there.

A reviewer who opens a held return from ReturnGuard lands on its case, or on one button that starts the
investigation. The first line of the case says that ReturnGuard put the return on hold, and links back.
[How the two fit together](returnguard.md)

## See it recover

```bash
DEMO_PAUSE_SECONDS=3 docker compose up --build --detach   # slow enough to stop it halfway
uv run python scripts/live.py                             # in a second terminal
docker compose kill worker                                # while cases are being investigated
docker compose start worker
```

In PowerShell, set the pause first: `$env:DEMO_PAUSE_SECONDS = "3"`.

After 20 seconds the dashboard says that the Worker is silent and how many cases are waiting. When it is
back, they go on where they stopped. *Activity log, Failures and recovery* shows which ones.

![Recovered cases](images/recovery.png)

To see the Worker earn level 3 and lose it, run `uv run python scripts/demo_autonomy.py`. The cases it
cleared alone and a human has to check get their own group in the list.

To see an action being blocked, set the level to 1 under *Limits* and send more cases. The Worker
then has no permission to ask customers.

## How it is built

- Plain HTML, CSS and JavaScript in `src/investigator/web`, served by the API. There is no build step
  and nothing to install.
- It has no rights of its own. It calls the same endpoints as any other client, with the reviewer's key,
  and the API checks every decision. The key stays in the browser tab.
- The table under *Limits* is made by the real policy check, so it cannot show something else than
  what is enforced.
- A customer can type anything into a note, including HTML. Text is only ever inserted as text, a test
  forbids the alternatives, and the browser is told to run no script from elsewhere.
- It asks for news every two seconds and redraws only what has changed, so a note that someone is
  typing stays where it is.
- The challenger's opinion is not shown on a case. It would influence the reviewer and spoil the
  comparison.

## What is missing

- No search, and only the last 30 finished cases.
- Reviewers all have the same rights, as in the API.
- It was tried in Chromium, at desktop and phone size, and with every kind of decision. GitHub tests its
  data and headers, not clicks.
- One person has used the first design. Nobody new has tried this one yet.
