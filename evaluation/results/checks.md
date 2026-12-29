# Overfitting, underfitting and copies

Written by `python -m evaluation.checks`. Do not edit. [The limits, and why](../../docs/final-test.md).

| Check | Version | Result | Measured |
| --- | --- | --- | --- |
| Overfitting | rules-v2 | pass | 84% on `dev`, 87% on `heldout` |
| Overfitting | rings-v1 | pass | 74% on `dev-links`, 74% on `final` |
| Overfitting | precedents-v1 | pass | 96% on `dev`, 94% on `heldout-3` |
| Overfitting | nemotron-v2 | pass | 91% on `dev`, 92% on `heldout-2` |
| Overfitting | precedents-v2 | pass | 84% on `dev-links`, 84% on `final` |
| Overfitting | precedents-v3 | pass | 84% on `dev-links`, 82% on `final-2` |
| Underfitting | rules-v2 | **FAIL** | 87% on `heldout`; weak: household 3 of 12 |
| Underfitting | rings-v1 | **FAIL** | 74% on `final`; weak: household 15 of 50 |
| Underfitting | precedents-v1 | pass | 94% on `heldout-3`; no weak kind |
| Underfitting | nemotron-v2 | pass | 92% on `heldout-2`; no weak kind |
| Underfitting | precedents-v2 | pass | 84% on `final`; no weak kind |
| Underfitting | precedents-v3 | pass | 82% on `final-2`; no weak kind |
| New patterns | precedents-v1 | **FAIL** | on `dev-links`, next to rings-v1: honest accused 17.5% and 5.0%, fraud missed 2.9% and 0.0% |
| New patterns | precedents-v2 | **FAIL** | on `final`, next to rings-v1: honest accused 3.0% and 2.5%, fraud missed 0.5% and 0.5% |
| New patterns | precedents-v3 | pass | on `final-2`, next to rings-v1: honest accused 1.8% and 1.8%, fraud missed 0.6% and 0.6% |
| Copies | all | pass | 0 found in 9 sets |
| Near copies | precedents-v2 | pass | 60 verdicts on `final` rest on past cases, 59 of them without a near copy, and 97% of those are right |
| Near copies | precedents-v3 | pass | 55 verdicts on `final-2` rest on past cases, 55 of them without a near copy, and 100% of those are right |
