# Links over several steps

`rules-v2` looks only at people who share something with the customer directly. `rings-v1` changes two things:

```mermaid
flowchart LR
    me[This customer] -->|same device| b[B]
    b -->|same payout account| c[C<br/>fraud confirmed]
    me -.->|a shop's phone,<br/>used by many| d[D<br/>fraud confirmed]
```

- **It follows chains.** Shared devices and payout accounts, for up to three steps, until it reaches someone
  whose fraud a human has confirmed. With a high risk score it proposes fraud. With a lower one it asks.
- **It ignores crowds.** A device with more than five customers belongs to a counter and not to a person. In
  assisted payments a shopkeeper's phone serves the whole street. The dotted link does not count.

Addresses are never followed: a street would connect everybody. The reviewer sees the whole chain in the
evidence, one step at a time.

The search is `follow_links` in `tools.py`: up to three rounds of two or three small queries. The judgement is in
`rings.py`.

## Does it help?

The older cases contain no chains and no shops, so they could not answer this. `dev-links` and `heldout-links`
have three new kinds of case: a ring linked through others, an honest friend of such a ring, and the customers
of one shop.

| 120 held-out cases (`heldout-links`) | rules-v2 | rings-v1 |
|---|---|---|
| Right call | 63% | 72% |
| Honest customers accused | 18% | 4% |
| Honest customers questioned | 31% | 36% |
| Fraud value missed | 0% | 0% |

The difference in right calls is +9%, with a 95% interval from +4% to +15%. All measured gates pass. The design
was committed before this set was used, and it was used once.
[Full results](../evaluation/results/heldout-links-rules-v2-vs-rings-v1.md) ·
[on the dev cases](../evaluation/results/dev-links-rules-v2-vs-rings-v1.md)

**The most useful result is about `rules-v2`.** It accused no honest customer in its own test. That was true only
because nobody had thought of a shop's phone. It accused all 14 shop customers here.

## What it still gets wrong

- It accuses 3 of 80 honest customers. Two use the phone of a shop with fewer than six customers, and one is a
  friend of a ring with a high score.
- It finds 4 of 10 layered rings. The others have a medium score, so it asks the customer.
- It questions more people. Some shop customers were accused before and are asked now.

**What this does not prove**

- The new kinds were written by someone who knew what the version would do. The gain shows that the search and the
  crowd rule work. How often real rings look like this is unknown.
- Five is a guess. A ring that puts more than five accounts on one phone would hide behind this rule, unless
  another rule catches it.

`precedents-v3` combines this version with [past decisions](precedents.md#from-v1-to-v3), and is the [best version](final-test.md).
