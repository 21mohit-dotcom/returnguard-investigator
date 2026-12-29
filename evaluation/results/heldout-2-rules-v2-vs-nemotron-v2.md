# rules-v2 against nemotron-v2, heldout-2 cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | nemotron-v2 (challenger) |
| --- | --- | --- |
| Right call | 84% | 92% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 35% | 24% |
| Fraud value missed | 0% | 0% |
| Human minutes per case (assumed) | 5.2 | 4.5 |
| Assumed cost per case | ₹30 | ₹26 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +8% (95% interval +3% to +13%) |
| No more honest customers accused | pass | 0% before, 0% now |
| No more fraud missed | pass | 0% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: hostel, 8 right before, 8 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | nemotron-v2 |
| --- | --- | --- | --- |
| hostel | 12 | 8 | 8 |
| household | 12 | 2 | 10 |
| known_ring | 14 | 14 | 14 |
| lone_fraudster | 4 | 4 | 4 |
| new_ring | 8 | 8 | 8 |
| ordinary | 40 | 39 | 39 |
| repeat_offender | 8 | 6 | 8 |
| split_transfers | 8 | 8 | 8 |
| unlucky | 14 | 12 | 12 |
