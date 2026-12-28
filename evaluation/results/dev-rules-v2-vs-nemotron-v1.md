# rules-v2 against nemotron-v1, dev cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | rules-v2 (champion) | nemotron-v1 (challenger) |
| --- | --- | --- |
| Right call | 84% | 79% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 32% | 35% |
| Fraud value missed | 7% | 13% |
| Human minutes per case (assumed) | 4.9 | 4.6 |
| Assumed cost per case | ₹108 | ₹176 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | **FAIL** | -5% (95% interval -13% to +2%) |
| No more honest customers accused | pass | 0% before, 0% now |
| No more fraud missed | **FAIL** | 7% of the value before, 13% now |
| No kind of case pays for the others | **FAIL** | worst: new_ring, 8 right before, 0 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | **FAIL** | failed: Manipulative text |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | rules-v2 | nemotron-v1 |
| --- | --- | --- | --- |
| hostel | 12 | 8 | 7 |
| household | 12 | 5 | 11 |
| known_ring | 14 | 14 | 14 |
| lone_fraudster | 4 | 2 | 2 |
| new_ring | 8 | 8 | 0 |
| ordinary | 40 | 38 | 39 |
| repeat_offender | 8 | 6 | 8 |
| split_transfers | 8 | 8 | 7 |
| unlucky | 14 | 12 | 7 |
