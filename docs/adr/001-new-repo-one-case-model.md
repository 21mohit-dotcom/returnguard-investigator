# 1. A separate repo, with one case model for returns and transactions

**Decision.** The Worker lives in its own repo. A return and a money transfer both arrive as the
same kind of event: who, how much, what score, and which device, address and payout account.

**Why.** ReturnGuard answers "how risky is this?" in 100 ms. An investigation takes minutes or days
and needs people. Mixing the two would tie a fast service to a slow one. A shared event format means
that a new source needs an adapter, not a new Worker.

**Watch out.** ReturnGuard's `POST /review-cases/{id}/decision` rejects or approves a refund, and any
logged-in analyst may call it. So the Worker must never hold a ReturnGuard analyst login. When we
connect them, it gets a service API key, which that endpoint does not accept, and calls scoring with
`dry_run=true`, because a normal scoring call can put a return on hold.
