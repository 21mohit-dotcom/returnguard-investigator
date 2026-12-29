# What rules-v2 learned from 360 closed cases

Written by `python -m evaluation.learning`. Do not edit. [How it learns](../../docs/learning.md).

| Change | When | Older cases behind it | Newer cases that confirm it |
| --- | --- | --- | --- |
| fraud → ask customer | 6 or more others use the same device | 22 | 12 |
| ask customer → legit | the customer has been here before | 12 | 10 |
