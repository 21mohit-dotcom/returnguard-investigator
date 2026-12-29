# rings-v1 against precedents-v1, dev-links cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rings-v1 (champion) | precedents-v1 (challenger) |
| --- | --- | --- |
| Right call | 74% | 75% |
| Honest customers accused | 5% | 18% |
| Honest customers questioned | 36% | 12% |
| Fraud value missed | 0% | 3% |
| Human minutes per case (assumed) | 5.3 | 4.3 |
| Assumed cost per case | ₹48 | ₹119 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | **FAIL** | +1% (95% interval -8% to +10%) |
| No more honest customers accused | **FAIL** | 5% before, 18% now |
| No more fraud missed | **FAIL** | 0% of the value before, 3% now |
| No kind of case pays for the others | **FAIL** | worst: shop_phone, 9 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rings-v1 | precedents-v1 |
| --- | --- | --- | --- |
| friend_of_a_ring | 8 | 0 | 5 |
| hostel | 8 | 4 | 8 |
| household | 10 | 2 | 10 |
| known_ring | 10 | 10 | 10 |
| layered_ring | 10 | 6 | 0 |
| lone_fraudster | 2 | 2 | 2 |
| new_ring | 6 | 6 | 6 |
| ordinary | 30 | 30 | 30 |
| repeat_offender | 6 | 6 | 6 |
| shop_phone | 14 | 9 | 0 |
| split_transfers | 6 | 6 | 6 |
| unlucky | 10 | 8 | 7 |
