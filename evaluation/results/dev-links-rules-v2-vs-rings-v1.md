# rules-v2 against rings-v1, dev-links cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | rings-v1 (challenger) |
| --- | --- | --- |
| Right call | 62% | 74% |
| Honest customers accused | 18% | 5% |
| Honest customers questioned | 35% | 36% |
| Fraud value missed | 0% | 0% |
| Human minutes per case (assumed) | 5.7 | 5.3 |
| Assumed cost per case | ₹91 | ₹48 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +12% (95% interval +7% to +18%) |
| No more honest customers accused | pass | 18% before, 5% now |
| No more fraud missed | pass | 0% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: friend_of_a_ring, 0 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | rings-v1 |
| --- | --- | --- | --- |
| friend_of_a_ring | 8 | 0 | 0 |
| hostel | 8 | 4 | 4 |
| household | 10 | 2 | 2 |
| known_ring | 10 | 10 | 10 |
| layered_ring | 10 | 0 | 6 |
| lone_fraudster | 2 | 2 | 2 |
| new_ring | 6 | 6 | 6 |
| ordinary | 30 | 30 | 30 |
| repeat_offender | 6 | 6 | 6 |
| shop_phone | 14 | 0 | 9 |
| split_transfers | 6 | 6 | 6 |
| unlucky | 10 | 8 | 8 |
