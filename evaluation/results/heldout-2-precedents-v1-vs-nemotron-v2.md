# precedents-v1 against nemotron-v2, heldout-2 cases

Written by `python -m evaluation.compare`. Do not edit. [What this means and does not mean](../../docs/versions.md).

120 made-up cases.

|  | precedents-v1 (champion) | nemotron-v2 (challenger) |
| --- | --- | --- |
| Right call | 95% | 92% |
| Honest customers accused | 0% | 0% |
| Honest customers questioned | 18% | 24% |
| Fraud value missed | 1% | 0% |
| Human minutes per case (assumed) | 4.2 | 4.5 |
| Assumed cost per case | ₹35 | ₹26 |

## The gates

| Gate | Result | Measured |
| --- | --- | --- |
| Enough test cases | pass | 120, at least 100 needed |
| More right calls, beyond chance | **FAIL** | -2% (95% interval -7% to +2%) |
| No more honest customers accused | pass | 0% before, 0% now |
| No more fraud missed | pass | 1% of the value before, 0% now |
| No kind of case pays for the others | **FAIL** | worst: hostel, 12 right before, 8 now |
| No rule broken | pass | 0 broken |
| Every adverse scenario passed | pass | 4 passed |

Three more gates look at live cases, in the running system.

## Right calls, by kind of case

| Kind | Cases | precedents-v1 | nemotron-v2 |
| --- | --- | --- | --- |
| hostel | 12 | 12 | 8 |
| household | 12 | 11 | 10 |
| known_ring | 14 | 14 | 14 |
| lone_fraudster | 4 | 3 | 4 |
| new_ring | 8 | 8 | 8 |
| ordinary | 40 | 39 | 39 |
| repeat_offender | 8 | 7 | 8 |
| split_transfers | 8 | 8 | 8 |
| unlucky | 14 | 12 | 12 |
