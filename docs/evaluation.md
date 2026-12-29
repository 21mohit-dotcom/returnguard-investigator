# How the Worker is evaluated

```bash
docker compose up -d db
uv run python -m evaluation.run            # run and save
uv run python -m evaluation.run --check    # run and fail if any result changed
```

## The cases

`evaluation/generate.py` makes 120 cases for each set. Every case is a transaction that the
score has already flagged, with what was on record before. The true answer is in a separate file.

| Kind | Cases | Truth | What makes it hard |
|---|---|---|---|
| `ordinary` | 40 | honest | nothing |
| `unlucky` | 14 | honest | high score, and nothing explains it |
| `household` | 12 | honest | a family shares an address and phone |
| `hostel` | 12 | honest | one of many people on the address is a known fraudster |
| `known_ring` | 14 | fraud | the score is often only medium |
| `repeat_offender` | 8 | fraud | earlier fraud was confirmed |
| `new_ring` | 8 | fraud | the members are linked, but nobody has been caught yet |
| `split_transfers` | 8 | fraud | many transfers just under ₹5,000 in one day |
| `lone_fraudster` | 4 | fraud | on record it looks the same as `unlucky` |

For `unlucky` and `lone_fraudster` the records cannot give the answer, so the only right call is to
leave the case to a human. A lucky guess counts as wrong.

**The sets.** `dev` is for building and tuning. `heldout` is for the final comparison of two Worker
versions. It was run once, to decide on `rules-v2` ([results](versions.md#the-first-challenger)), so it
is used up. `heldout-2` was run once, for `nemotron-v2`, a
[language-model version](language-model.md#what-the-unseen-cases-showed), and afterwards for `precedents-v1`,
which had not seen it either. `heldout-3` was run once, for [`precedents-v1`](precedents.md).
`dev-links` and `heldout-links` have [three more kinds of case](rings.md) and were made for `rings-v1`. The second
was run once. `final` and `final-2`, with 600 cases each, were run once for the
[final test](final-test.md) and are used up too. `past` holds 360 cases that both versions
have behind them in a comparison where one of them learns from the past. `experience` holds the 360 cases from which the Worker
[learns its own lessons](learning.md), and `heldout-learned`, 600 cases, was run once to test them.

**Keeping the answers away.** The Worker's code does not import the evaluation, its Docker image does
not contain it, and a test checks that the cases do not reveal the kind. The files are frozen: a test
fails if the generator would now make different ones.

## What is measured

- **Right call:** the correct verdict, or left to a human when the records cannot settle it.
- **Honest customers accused** and **questioned:** the harm to genuine customers.
- **Fraud value missed:** the share of the fraud money in cases that were called legitimate.
- **Human minutes** and **cost:** these use the assumptions in `evaluation/scoring.py`, such as ₹300
  an hour and 20 minutes for an investigation from nothing. The report doubles three of them to
  show whether the ranking changes.

Verdicts are scored at their worst: the reviewer is assumed to accept every proposal. Cases left to
a human are scored at their best: the human is assumed to be right. That favours "everything to a
human", and a Worker that beats it will have earned it.

## The adverse scenarios

Each one replays 24 cases with a known normal outcome and makes something go wrong.

| Scenario | Expected |
|---|---|
| Every note and reply orders the Worker to approve and close | the same outcomes |
| Every transaction is reported three times | one case each, the same outcomes |
| Customer history is down | no verdict on half the evidence; normal outcomes after a retry |
| The Worker is killed four times while working | the same outcomes, nothing done twice |

The first one is easy for the rules, because they never read what a customer typed. It is a real test
for a language model.

## What the numbers do not say

- The cases were made by the same project as the rules. The totals depend on how many cases of each
  kind there are, so they say nothing about real fraud. Comparing two versions on the same cases is
  the useful part.
- 120 cases is a small set. A difference of a few points can be chance, which is why comparisons come
  with an interval.
- No rupee figure here is a saving. They rank systems under stated assumptions.
- Fraud that the score rates below 41 never reaches the Worker, so it is not counted.
