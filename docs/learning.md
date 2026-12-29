# How the Worker improves itself, and who decides

```bash
uv run python scripts/demo_learning.py    # about two minutes, on a running system that still uses rules-v1
```

The Worker looks at how people closed its cases, finds where it was wrong or asked for nothing, and suggests a better version
of itself. It cannot use that version. Only tests with known answers and a person can put it in force.

```mermaid
flowchart LR
    people[People close cases] --> look[Worker judges them again<br/>and compares]
    look --> older[Best lesson<br/>in the older 2/3]
    older --> newer{Do the newer 1/3<br/>confirm it?}
    newer -->|one contradiction| drop[Dropped]
    newer -->|yes| suggest[Suggested version<br/>learned-1]
    suggest --> trial[On trial, no effect]
    trial --> gates{Ten gates<br/>and a person}
    gates -->|yes| force[In force] --> people
```

## What a lesson is

One sentence that a reviewer can check: *"Instead of accusing, ask the customer, when 6 or more others use the same device. People
closed all 34 such cases as genuine."* A suggestion has at most three lessons, each with at most three conditions.

The Worker can only combine conditions from a fixed list in `lessons.py`. They come from records, and never from what a customer
typed, so nobody can teach it something by writing it.

## What it can never learn

| Limit | Why |
|---|---|
| To accuse somebody | Clearing wrongly costs money, accusing wrongly hurts a person |
| To clear somebody with a high score or any link to confirmed fraud | A careful fraudster looks like most customers |
| Its own permissions, targets or gates | They are not conditions or results of a lesson. The database lets it add a suggestion, and nothing else |

## Why this is not overfitting

- The lesson is chosen on the older cases, and checked **once** on the newer ones. There is no second-best try.
- It has to change at least 12 older and 5 newer cases, all of them for the better.
- After that come the same gates as for every version, with cases it has never seen.

## Does it work?

`rules-v2` worked through 360 made-up cases, and simulated people closed them. It then
[suggested two lessons](../evaluation/results/learned-by-rules-v2.md). The first one is the shop rule that
a person had to find and write into [`rings-v1`](rings.md): a phone that many people use belongs to a counter.

**The rule, committed before the test was run:** the suggested version runs once on `heldout-learned`, 600 new cases. It is better if
all seven gates that need no live cases pass. If not, the answer is no, and it stays here.

**The answer is yes.** All seven passed.

| 600 new cases | `rules-v2` | `learned-1`, its own suggestion |
|---|---|---|
| Right calls | 60% | 66% |
| Honest customers accused | 18% | 4% |
| Honest customers questioned | 36% | 41% |
| Fraud value missed | 0% | 0% |

The difference in right calls is +6%, with a 95% interval from +4% to +8%.
[Full results](../evaluation/results/heldout-learned-rules-v2-vs-learned-1.md)

**What it does not show**

- `precedents-v3` is still [the better version](final-test.md). It went through the same 360 cases and
  [found nothing to add](../evaluation/results/learned-by-precedents-v3.md).
- The lesson stops the Worker from accusing a shop's customers. It then asks them, which is kinder and still not a
  right call. All 70 of these cases stay wrong.
- The people who closed the cases were simulated and always right. Every lesson needs them to agree without one
  exception, so mistakes make it learn less. How much less was not measured.
