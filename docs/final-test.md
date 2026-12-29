# The final test: which version is the best?

> This page was committed before any case of the `final` set was run. The rules below decide, not the author.

## Why another test

On 29 December three versions stood close together: 84%, 92% and 95% right calls on 120 cases. "It could be chance" is not
a decision. How others settle this:

- [Spotify](https://engineering.atspotify.com/2024/3/risk-aware-product-decisions-in-a-b-tests-with-multiple-metrics) writes the
  rule down first: something new ships only if it is better on what it is for, and not worse on what must not suffer.
- [Research on model tests](https://arxiv.org/html/2411.00640v1) compares two versions case by case on the same questions, and
  chooses the number of cases before the run.
- [Google's rules for machine learning](https://developers.google.com/machine-learning/guides/rules-of-ml/) start with the simple
  solution, and count complexity as a cost that a gain has to pay for.

So a version that is more complex has to **prove** that it is better. A tie is a no.

## The checks

| Check | Question | Pass |
|---|---|---|
| Overfitting | Is it worse on unseen cases than on the cases it was built with? | At most 5 points fewer right calls |
| Underfitting | Is it too simple to see what the records say? | At least 80% right on unseen cases, and at least 50% in every kind of case |
| Copies | Is a test case also among the past cases that a version learns from? | No customer, device, address or account in both, and no case with the same score and amount |
| Near copies | Does it only recognise cases that look almost the same (distance below 0.02)? | Of the verdicts that rest on past cases *without* a near copy, at least 90% right |
| New patterns | What does it do with kinds of case that its past does not contain? | No more honest customers accused, and no more fraud missed, than `rings-v1` on the same cases |

The limits are in `evaluation/checks.py`. Two exceptions in "every kind of case", known from the dev cases and decided
now. `friend_of_a_ring` and `layered_ring` have a confirmed fraudster two or
three steps away, and with a medium score the records do not say which of the two it is. There the Worker should
ask a person, although the scoring counts that as not right.

## What the old cases already showed

**`precedents-v1` is out, although it had 95%.** On `dev-links`, which has shops and chains of links that its past does not
contain, it [accuses 18% of honest customers](../evaluation/results/dev-links-rings-v1-vs-precedents-v1.md), against 5% for
`rings-v1`. It builds on `rules-v2` and repeats its blind spot. The 95% was real, but only for the kinds of case it knew.

`precedents-v2` is the repair. It takes `rings-v1`, and uses past decisions only where that cannot decide. Past cases may not
clear anybody with a high score that nothing on record explains, or with a chain to a confirmed fraudster. It was built and
adjusted on `dev` and `dev-links` only.

## The questions

`precedents-v2` runs once on `final`: 600 new cases of all twelve kinds, five times as many as before. With 600 cases a gain of 4 points
is clearly more than chance.

| Question | Yes means |
|---|---|
| 1. Is `precedents-v2` better than `rules-v2`? | All seven [gates](versions.md#how-a-version-earns-its-place) that need no live cases pass |
| 2. Is `precedents-v2` better than `rings-v1`? | The same |
| 3. Does it pass the five checks? | All five |
| 4. Does the language model get the job of judging cases? | It beat the version without a model in the gates |

**The decision.** Three times yes: `precedents-v2` is the version to promote. One no: it is not, and `rings-v1` is. There is no
second try with this set, whatever the result.

**Question 4 is already answered: no.** The rule "more right calls, beyond chance" is from 26 December. On 29 December
`nemotron-v2` was run against `precedents-v1` under that rule and [did not pass](../evaluation/results/heldout-2-precedents-v1-vs-nemotron-v2.md).
More runs until it does pass would be cheating.

## Result of the first round: no

`precedents-v2` made 84% right calls on the 600 cases against 74% for `rings-v1`. But it accused 12 of 400 honest customers, and
`rings-v1` 10. Question 2 is a no, so `precedents-v2` is refused.
([Against rings-v1](../evaluation/results/final-rings-v1-vs-precedents-v2.md) ·
[against rules-v2](../evaluation/results/final-rules-v2-vs-precedents-v2.md))

The two were customers of a shop with a fraudster on the same phone. The past contains no shops, and the ten most similar cases
were all members of rings.

## The second round

> Committed before any case of `final-2` was run.

`precedents-v3` changes one thing: similar cases may clear a customer, but not accuse one, unless a human has already confirmed fraud
by this very customer.

It runs once on `final-2`, another 600 new cases, with the same questions and the same limits. If it passes, it is the version to promote.
If not, that is `rings-v1`, and there is no third round.
