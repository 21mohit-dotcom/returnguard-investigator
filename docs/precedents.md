# Learning from cases that humans closed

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
- The made-up reviewers are always right. Ten out of ten limits the damage of a few wrong decisions, but
  this has not been measured.
- It got one `unlucky` case less right than rules-v2: it called a case legitimate that the records cannot
  settle. Precedents describe what is usual, and a careful fraudster looks usual.

A new installation has no past, so there this version behaves exactly like `rules-v2`.
