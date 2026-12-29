# rules-v2 against precedents-v2, dev cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | precedents-v2 (challenger) |
| --- | --- | --- |
| Right call | 84% | 95% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 32% | 18% |
| Fraud value missed | 7% | 7% |
| Human minutes per case (assumed) | 4.9 | 4.1 |
| Assumed cost per case | ₹108 | ₹102 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | pass | +11% (95% interval +5% to +17%) |
| No more honest customers accused | pass | 0% before, 0% now |
| No more fraud missed | pass | 7% of the value before, 7% now |
| No kind of case pays for the others | pass | worst: known_ring, 14 right before, 14 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | precedents-v2 |
| --- | --- | --- | --- |
| hostel | 12 | 8 | 12 |
| household | 12 | 5 | 12 |
| known_ring | 14 | 14 | 14 |
| lone_fraudster | 4 | 2 | 2 |
| new_ring | 8 | 8 | 8 |
| ordinary | 40 | 38 | 38 |
| repeat_offender | 8 | 6 | 8 |
| split_transfers | 8 | 8 | 8 |
| unlucky | 14 | 12 | 12 |
