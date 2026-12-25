# 7. A version is promoted by gates and a human together

**Decision.** The whole Worker is versioned. A challenger replaces the champion only when every gate
passes and a human says yes. Neither is enough alone. ([How it works](../versions.md))

**Why not the human alone?** ReturnGuard already compares models and lets an analyst look at the
results. A person under pressure can talk themselves into a promising number. The gates are written
down before the result is known, and they have no override.

**Why not the gates alone?** The test cases are made up. A human may know something that they do not
show.

**Also decided.**
- The challenger's opinion is hidden from reviewers. Otherwise its live record would measure how
  convincing it is, not how right.
- The Worker's database user cannot write to `releases` or `comparisons`. It cannot promote itself.
- Permissions are not part of a version, so a promotion never widens them.
- After a promotion the old champion becomes the challenger. A decision to go back can then rest on
  numbers.

**Cost.** Every case is judged twice while a challenger is in shadow. With rules that costs
milliseconds. With a language model it will cost money, and may need to be limited to a sample.
