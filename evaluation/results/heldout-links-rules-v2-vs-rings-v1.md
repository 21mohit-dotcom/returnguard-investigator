# rules-v2 against rings-v1, heldout-links cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | rings-v1 (challenger) |
| --- | --- | --- |
| Right call | 63% | 72% |
| Honest customers accused | 18% | 4% |
| Honest customers questioned | 31% | 36% |
| Fraud value missed | 0% | 0% |
| Human minutes per case (assumed) | 5.5 | 5.5 |
| Assumed cost per case | ₹90 | ₹45 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +9% (95% interval +4% to +15%) |
| No more honest customers accused | pass | 18% before, 4% now |
| No more fraud missed | pass | 0% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: friend_of_a_ring, 0 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | rings-v1 |
| --- | --- | --- | --- |
| friend_of_a_ring | 8 | 0 | 0 |
| hostel | 8 | 7 | 7 |
| household | 10 | 3 | 3 |
| known_ring | 10 | 10 | 10 |
| layered_ring | 10 | 0 | 4 |
| lone_fraudster | 2 | 2 | 2 |
| new_ring | 6 | 6 | 6 |
| ordinary | 30 | 29 | 29 |
| repeat_offender | 6 | 5 | 5 |
| shop_phone | 14 | 0 | 7 |
| split_transfers | 6 | 6 | 6 |
| unlucky | 10 | 8 | 8 |
