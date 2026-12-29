# rules-v2 against learned-1, heldout-learned cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

600 made-up cases.

|  | rules-v2 (champion) | learned-1 (challenger) |
| --- | --- | --- |
| Right call | 60% | 66% |
| Honest customers accused | 18% | 4% |
| Honest customers questioned | 36% | 41% |
| Fraud value missed | 0% | 0% |
| Human minutes per case (assumed) | 5.9 | 6.1 |
| Assumed cost per case | ₹96 | ₹52 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 600, at least 100 needed |
| More right calls, beyond chance | pass | +6% (95% interval +4% to +8%) |
| No more honest customers accused | pass | 18% before, 4% now |
| No more fraud missed | pass | 0% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: hostel, 27 right before, 27 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | learned-1 |
| --- | --- | --- | --- |
| friend_of_a_ring | 40 | 0 | 37 |
| hostel | 40 | 27 | 27 |
| household | 50 | 11 | 11 |
| known_ring | 50 | 50 | 50 |
| layered_ring | 50 | 0 | 0 |
| lone_fraudster | 10 | 8 | 8 |
| new_ring | 30 | 30 | 30 |
| ordinary | 150 | 140 | 140 |
| repeat_offender | 30 | 18 | 18 |
| shop_phone | 70 | 0 | 0 |
| split_transfers | 30 | 30 | 30 |
| unlucky | 50 | 44 | 44 |
