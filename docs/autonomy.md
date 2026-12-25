# How the Worker earns freedom, and loses it

```bash
uv run python scripts/demo_autonomy.py    # the whole story, on a running system
```

[Example output](traces/autonomy.md)

At level 2 a human approves everything. At level 3 the Worker may close small cases that look
legitimate by itself. That is the only thing it can ever do alone. It never decides that something is
fraud, and it never touches money or a customer.

**Clearing a case moves no money.** It closes the investigation and nothing else. No refund or transfer is
released in any system, because of three things:

- The step changes the state of one row in our own database (`executor.py`). There is no tool that pays,
  refunds or releases.
- The only way to ReturnGuard and Fineract is the gateway, and it only reads. Apart from logging in, it sends
  them no request that could change anything, and `tests/test_gateway.py` checks that.
- A return that ReturnGuard has put on hold stays on hold there, until one of its own analysts decides.

Whoever connects a payment system later must keep it that way: `auto_cleared` means "the Worker found
nothing suspicious", and never "pay". Only a decision by a human may lead to a payment.

| Step | Rule | Why |
|---|---|---|
| **Earn** | Humans closed the last 30 small cases that this version called legitimate, all as legitimate | A test on made-up cases is not enough to act on real ones |
| **Grant** | A human still has to set the level | A good record allows it, and never causes it |
| **Check** | A human looks at a version's first 10 clearances, and then at one in five | Otherwise nobody would notice when it starts to go wrong |
| **Pause** | With 10 checks waiting, it asks first again | Freedom that nobody checks is not supervised |
| **Lose** | One wrong clearance, a promotion or a rollback, and it is back at level 2 | A new version has no record, and a mistake ends the old one |

"Small" is an amount that a human sets, ₹500 at the start. Raising it has to be earned as well, with
cases up to the new amount. Lowering a limit is always allowed.

**The Worker cannot game this.** A trigger in the database picks the cases to check. The Worker's
database user may count the checks that are waiting, because it has to know when to stop, but it cannot
read which cases they are about. The limits of level 3 are also enforced by the database.

**What 30 out of 30 means.** Even with a perfect record, the real error rate is only known to be below
about 10%. That is acceptable for ₹500 with checks afterwards, and not for more. Set
`INVESTIGATOR_MIN_RECORD_TO_CLEAR_ALONE` to ask for a longer record.

## What is missing

- The record is only as good as the reviewers. Someone who approves without looking gives the Worker a
  record it has not earned. Time spent per decision would be a first signal.
- The API checks that level 3 is earned. Someone with the API's own database login could skip that.
- The first ten and one in five are fixed numbers. A larger operation would choose them from the error
  rate it can accept.
