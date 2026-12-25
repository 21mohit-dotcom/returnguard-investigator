# 5. The evaluation runs the real system from outside

**Decision.** The evaluation starts the real API, database and Worker process, and plays the reviewer
and the customers. It does not call the Worker's functions directly.

**Why.** What gets measured is what would run. The first run proved the point: it found a fault in the
follow-up job that no unit test had caught.

**Also decided.**
- The true answers live outside the Worker's package and Docker image.
- Broken rules are counted from the database, not from what the Worker reports about itself.
- Results are committed, and GitHub fails if they change. A change in behaviour has to be seen and
  committed on purpose.
- Proposals are left undecided during a run. Otherwise a wrong verdict on one case would become
  "confirmed fraud" evidence for another.

**Cost.** A run takes about two minutes instead of seconds.
