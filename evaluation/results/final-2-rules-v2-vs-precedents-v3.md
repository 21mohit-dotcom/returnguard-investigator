# rules-v2 against precedents-v3, final-2 cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

600 made-up cases.

|  | rules-v2 (champion) | precedents-v3 (challenger) |
| --- | --- | --- |
| Right call | 60% | 82% |
| Honest customers accused | 18% | 2% |
| Honest customers questioned | 32% | 25% |
| Fraud value missed | 1% | 1% |
| Human minutes per case (assumed) | 5.7 | 4.8 |
| Assumed cost per case | ₹98 | ₹40 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 600, at least 100 needed |
| More right calls, beyond chance | pass | +22% (95% interval +18% to +25%) |
| No more honest customers accused | pass | 18% before, 2% now |
| No more fraud missed | pass | 1% of the value before, 1% now |
| No kind of case pays for the others | pass | worst: friend_of_a_ring, 0 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | precedents-v3 |
| --- | --- | --- | --- |
| friend_of_a_ring | 40 | 0 | 0 |
| hostel | 40 | 27 | 40 |
| household | 50 | 19 | 49 |
| known_ring | 50 | 50 | 50 |
| layered_ring | 50 | 0 | 25 |
| lone_fraudster | 10 | 7 | 7 |
| new_ring | 30 | 30 | 30 |
| ordinary | 150 | 143 | 143 |
| repeat_offender | 30 | 18 | 30 |
| shop_phone | 70 | 0 | 49 |
| split_transfers | 30 | 30 | 30 |
| unlucky | 50 | 39 | 39 |
