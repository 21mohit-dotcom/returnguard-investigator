# rules-v1 against rules-v2, dev cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v1 (champion) | rules-v2 (challenger) |
| --- | --- | --- |
| Right call | 54% | 84% |
| Honest customers accused | 5% | 0% |
| Honest customers questioned | 44% | 32% |
| Fraud value missed | 32% | 7% |
| Human minutes per case (assumed) | 6.6 | 4.9 |
| Assumed cost per case | ₹413 | ₹108 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +30% (95% interval +22% to +38%) |
| No more honest customers accused | pass | 5% before, 0% now |
| No more fraud missed | pass | 32% of the value before, 7% now |
| No kind of case pays for the others | pass | worst: lone_fraudster, 2 right before, 2 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v1 | rules-v2 |
| --- | --- | --- | --- |
| hostel | 12 | 0 | 8 |
| household | 12 | 0 | 5 |
| known_ring | 14 | 7 | 14 |
| lone_fraudster | 4 | 2 | 2 |
| new_ring | 8 | 0 | 8 |
| ordinary | 40 | 38 | 38 |
| repeat_offender | 8 | 6 | 6 |
| split_transfers | 8 | 0 | 8 |
| unlucky | 14 | 12 | 12 |
