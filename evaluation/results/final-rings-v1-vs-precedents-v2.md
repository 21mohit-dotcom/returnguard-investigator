# rings-v1 against precedents-v2, final cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

600 made-up cases.

|  | rings-v1 (champion) | precedents-v2 (challenger) |
| --- | --- | --- |
| Right call | 74% | 84% |
| Honest customers accused | 2% | 3% |
| Honest customers questioned | 35% | 23% |
| Fraud value missed | 1% | 1% |
| Human minutes per case (assumed) | 5.4 | 4.6 |
| Assumed cost per case | ₹47 | ₹43 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 600, at least 100 needed |
| More right calls, beyond chance | pass | +10% (95% interval +7% to +12%) |
| No more honest customers accused | **FAIL** | 2% before, 3% now |
| No more fraud missed | pass | 1% of the value before, 1% now |
| No kind of case pays for the others | pass | worst: friend_of_a_ring, 0 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rings-v1 | precedents-v2 |
| --- | --- | --- | --- |
| friend_of_a_ring | 40 | 0 | 0 |
| hostel | 40 | 26 | 40 |
| household | 50 | 15 | 48 |
| known_ring | 50 | 50 | 50 |
| layered_ring | 50 | 29 | 29 |
| lone_fraudster | 10 | 9 | 9 |
| new_ring | 30 | 30 | 30 |
| ordinary | 150 | 143 | 143 |
| repeat_offender | 30 | 19 | 30 |
| shop_phone | 70 | 55 | 55 |
| split_transfers | 30 | 30 | 30 |
| unlucky | 50 | 40 | 40 |
