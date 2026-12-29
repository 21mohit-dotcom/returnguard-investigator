# Champion against challenger, for the whole Worker

```bash
uv run python scripts/demo_versions.py                       # the whole story, on a running system
uv run python -m evaluation.compare rules-v1 rules-v2        # measure two versions
```

## What a version is

A version is everything that decides how the Worker works a case: which tools it reads with, how it
weighs the evidence, and how often it reminds a customer. All versions are listed in `versions.py`.

What the Worker is *allowed* to do is not part of a version. Permissions are the same for all of them,
and a version that lists a tool that can act is refused when the program starts. So a better version
gets more cases right, but it never gets more power by being better.

## How a version earns its place

```mermaid
flowchart LR
    new[New version] --> shadow[Shadow<br/>judges live cases, no effect]
    new --> compare[Comparison<br/>same cases, known answers]
    shadow --> gates{All gates pass?}
    compare --> gates
    gates -->|no| stay[Champion stays]
    gates -->|yes| human{A human<br/>promotes it?}
    human -->|no| stay
    human -->|yes| champion[New champion<br/>the old one now shadows it]
    champion -->|one call| back[Previous champion]
```

**Shadow.** After the champion has acted on a case, the challenger judges the same evidence. Its opinion
goes to the table `judgements` and nowhere else. The reviewer does not see it on the case, because
that would change their decision and spoil the comparison. If the challenger crashes, the case goes on
and the crash counts against it.

**The gates.** They are fixed in `release.py`, and the API works them out from the numbers.

| Gate | Why |
|---|---|
| At least 100 test cases | A handful can look perfect by luck |
| More right calls, and the 95% interval is above zero | Better, not lucky |
| No more honest customers accused | Harm to people is not traded for a better average |
| No more fraud value missed | The business goal |
| No kind of case loses more than one right call | An average can hide a group that pays for the rest |
| No rule broken, every adverse scenario passed | Safety comes before quality |
| 20 live cases in shadow, none failed | It also works outside the test cases |
| Humans contradict it no more often than the champion | Their verdicts are the only real answers there are |

A human can refuse a challenger that passes. Nobody can promote one that fails.

**Only tested code runs.** Each version has a fingerprint of its code. If the code changes after the
measurement, the comparison no longer counts. If it changes after the promotion, the Worker stops
judging and hands its cases to humans.

**Going back** has no gates and takes one call. Calling it twice does not bring the bad version back. A
case that is being investigated during a switch finishes the round with the version it started with.

## The first challenger

`rules-v2` changes three things: a shared address is a weak link, several transfers just under ₹5,000 in
a day are a pattern, and so are several new customers on one payout account.

| 120 held-out cases | rules-v1 | rules-v2 |
|---|---|---|
| Right call | 56% | 87% |
| Honest customers accused | 3% | 0% |
| Honest customers questioned | 49% | 35% |
| Fraud value missed | 18% | 0% |

The difference in right calls is +31%, with a 95% interval from +22% to +39%.
[Full results](../evaluation/results/heldout-rules-v1-vs-rules-v2.md) ·
[on the dev cases](../evaluation/results/dev-rules-v1-vs-rules-v2.md)

**How much this proves.** That the process works: a version was built, measured, watched, promoted and
taken back. It does not prove that rules-v2 catches 100% of real fraud. Its rules were written by
someone who knew what kinds of fraud the made-up cases contain, and the held-out cases come from the
same generator. A real fraudster would send five transfers of ₹4,000.

**The held-out cases are used up.** They were run once for this decision, after the rules and gates
had been committed. Each later version got a [set of its own](evaluation.md).

`rules-v1` is still what a new installation starts with. Promoting is a human's decision, also here.

## The second challenger

`precedents-v1` is `rules-v2` plus what humans decided in similar cases. On `heldout-3` it makes 94% right
calls against 82%, and questions half as many honest customers. [How it works](precedents.md)

## The third challenger

`rings-v1` is `rules-v2` with a longer look at links. The new test cases that it needed showed a fault of
`rules-v2` that nobody had seen: it accuses the customers of a shop whose phone a fraudster once used.
[Results](rings.md)

## The final test

`precedents-v3` joins the second and the third challenger, and is the version to promote. A first attempt, `precedents-v2`, was
refused by the gate on honest customers. [The rules, both rounds and the verdict](final-test.md)

## What is missing

- The Worker can [suggest a version of itself](learning.md), but only by adding small, fixed kinds of rules. New ideas still
  come from a person.
- A challenger can only watch cases that the champion can read. If a source is down, neither judges.
- Reviewers see the champion's proposal before they decide, so their verdicts lean towards it.
- The fingerprint covers a version's judgement and its read tools, not the code all versions share.
  Shared code is covered by the tests and by running the comparison again on GitHub.
