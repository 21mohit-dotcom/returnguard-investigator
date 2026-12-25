# rules-v1 against rules-v2, heldout cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v1 (champion) | rules-v2 (challenger) |
| --- | --- | --- |
| Right call | 56% | 87% |
| Honest customers accused | 3% | 0% |
| Honest customers questioned | 49% | 35% |
| Fraud value missed | 18% | 0% |
| Human minutes per case (assumed) | 7.3 | 5.3 |
| Assumed cost per case | ₹254 | ₹31 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +31% (95% interval +22% to +39%) |
| No more honest customers accused | pass | 3% before, 0% now |
| No more fraud missed | pass | 18% of the value before, 0% now |
| No kind of case pays for the others | pass | worst: lone_fraudster, 4 right before, 4 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v1 | rules-v2 |
| --- | --- | --- | --- |
| hostel | 12 | 0 | 10 |
| household | 12 | 0 | 3 |
| known_ring | 14 | 6 | 14 |
| lone_fraudster | 4 | 4 | 4 |
| new_ring | 8 | 0 | 8 |
| ordinary | 40 | 38 | 38 |
| repeat_offender | 8 | 5 | 5 |
| split_transfers | 8 | 0 | 8 |
| unlucky | 14 | 14 | 14 |
