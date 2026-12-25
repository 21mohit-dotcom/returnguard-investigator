# rules-v2 against precedents-v1, heldout-3 cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | precedents-v1 (challenger) |
| --- | --- | --- |
| Right call | 82% | 94% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 32% | 15% |
| Fraud value missed | 1% | 1% |
| Human minutes per case (assumed) | 5.1 | 4.0 |
| Assumed cost per case | ₹40 | ₹33 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +12% (95% interval +6% to +18%) |
| No more honest customers accused | pass | 0% before, 0% now |
| No more fraud missed | pass | 1% of the value before, 1% now |
| No kind of case pays for the others | pass | worst: unlucky, 11 right before, 10 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | precedents-v1 |
| --- | --- | --- | --- |
| hostel | 12 | 8 | 12 |
| household | 12 | 4 | 12 |
| known_ring | 14 | 14 | 14 |
| lone_fraudster | 4 | 3 | 3 |
| new_ring | 8 | 8 | 8 |
| ordinary | 40 | 38 | 38 |
| repeat_offender | 8 | 5 | 8 |
| split_transfers | 8 | 8 | 8 |
| unlucky | 14 | 11 | 10 |
