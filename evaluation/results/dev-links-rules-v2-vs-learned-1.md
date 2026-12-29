# rules-v2 against learned-1, dev-links cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | learned-1 (challenger) |
| --- | --- | --- |
| Right call | 62% | 68% |
| Honest customers accused | 18% | 5% |
| Honest customers questioned | 35% | 39% |
| Fraud value missed | 0% | 0% |
| Human minutes per case (assumed) | 5.7 | 5.9 |
| Assumed cost per case | ₹91 | ₹51 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +6% (95% interval +2% to +10%) |
| No more honest customers accused | pass | 18% before, 5% now |
| No more fraud missed | pass | 0% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: hostel, 4 right before, 4 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | learned-1 |
| --- | --- | --- | --- |
| friend_of_a_ring | 8 | 0 | 7 |
| hostel | 8 | 4 | 4 |
| household | 10 | 2 | 2 |
| known_ring | 10 | 10 | 10 |
| layered_ring | 10 | 0 | 0 |
| lone_fraudster | 2 | 2 | 2 |
| new_ring | 6 | 6 | 6 |
| ordinary | 30 | 30 | 30 |
| repeat_offender | 6 | 6 | 6 |
| shop_phone | 14 | 0 | 0 |
| split_transfers | 6 | 6 | 6 |
| unlucky | 10 | 8 | 8 |
