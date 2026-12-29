# Learning from cases that humans closed

> `precedents-v1`, described here, came first. It was refused later: with kinds of case that its past does not contain, it
> accuses 18% of honest customers. [`precedents-v3`](#from-v1-to-v3) repairs that and is the [best version](final-test.md).

Every case a human closes becomes a precedent. `precedents-v1` uses them where the rules of `rules-v2`
cannot decide and would ask the customer: if humans closed all ten of the most similar cases the same
way, it proposes that. Otherwise it asks, as before. A human still decides.

Nothing is trained, and nothing changes unseen. The evidence lists the ten cases, so a reviewer can open
them.

## What "similar" means

`precedents.py` turns a case into eleven numbers: the score, the amount, the customer's history, links to
others and to known fraud, and transfer patterns. Each is scaled so that 1 is a big difference. pgvector
finds the nearest cases within a distance of 0.5.

**Why not compare texts with an embedding model?** The text in a case is what a customer typed. If it
decided which precedents count, a customer could choose them by writing the right words.

**What counts as a precedent**

- Only cases closed by a human. The Worker's own clearances count once a human has confirmed them.
- Each customer once. Otherwise someone could make many harmless cases first and be their own precedent.
- Not the customer's own cases. Those are in the history.

## Does it help?

Both versions start with the same past: 360 other made-up cases, investigated and closed.

| 120 held-out cases (`heldout-3`) | rules-v2 | precedents-v1 |
|---|---|---|
| Right call | 82% | 94% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 32% | 15% |
| Fraud value missed | 1% | 1% |

The difference in right calls is +12%, with a 95% interval from +6% to +18%. All measured gates pass. The
design was committed before this set was used, and it was used once.
[Full results](../evaluation/results/heldout-3-rules-v2-vs-precedents-v1.md) ·
[on the dev cases](../evaluation/results/dev-rules-v2-vs-precedents-v1.md)

It learned mostly that families on one phone and hostels on one address are usually harmless. Nobody
wrote that rule.

**What this does not prove**

- The past and the test come from the same generator, so the past fits the test better than it ever would
  in real life.
- The made-up reviewers are always right. What happens if they are not is [below](#when-reviewers-are-wrong).
- It got one `unlucky` case less right than rules-v2: it called a case legitimate that the records cannot
  settle. Precedents describe what is usual, and a careful fraudster looks usual.

A new installation has no past, so there this version behaves exactly like `rules-v2`.

## From v1 to v3

| Version | What it does | Final test |
|---|---|---|
| `precedents-v1` | `rules-v2`, then similar cases | not run: it already failed on the dev cases with shops and long chains |
| `precedents-v2` | `rings-v1`, then similar cases. They clear nobody with a chain to a confirmed fraudster, or with a high score that nothing explains | refused: 12 of 400 honest customers accused, `rings-v1` 10 |
| `precedents-v3` | The same, and similar cases accuse nobody without earlier confirmed fraud of their own | passed: 82% right calls against 73% for `rings-v1` |

The lesson: a kind of case that nobody has seen before always looks like something else. So looking similar may help a
customer, but it is not enough to accuse one.

## When reviewers are wrong

A Worker that learns from people also learns their mistakes. So `precedents-v3` was run again on the 600 cases of `final-2`, with a
past in which some decisions are wrong. ([Results](../evaluation/results/reviewers.md))

| Reviewers in the past | Right calls | Honest customers accused | Fraud value missed |
|---|---|---|---|
| Always right | 82% | 1.8% | 0.6% |
| Wrong in 10% of cases | 76% | 1.8% | 0.6% |
| Wrong in 20% | 76% | 1.8% | 0.6% |
| Wave half of the fraud through | 80% | 1.8% | 0.6% |
| `rings-v1`, which does not learn | 73% | 1.8% | 0.6% |

It gets less useful, and not more dangerous. Ten similar cases have to agree, so one wrong decision among them means that the Worker
asks instead. In the worst case it falls back towards the rules.

The mistakes here are random. Someone who always waves the same kind of fraud through could still teach the Worker that this
kind is harmless.
