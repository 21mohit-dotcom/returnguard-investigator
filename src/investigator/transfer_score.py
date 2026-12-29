"""How unusual a transfer is, from 0 to 100, for the transfers that Fineract reports.

ReturnGuard scores returns, and nothing scores transfers, so this stands in for such a system. It
only decides whether a transfer is worth an investigation. The points are a judgement and were
never fitted to data: there is no public data on fraud against agents to fit them to.
"""

from investigator.sources import TransferRecord

NEW_CUSTOMER_DAYS = 30
BUSY_DAY = 2  # other transfers on the same day
UNUSUAL_TIMES = 3  # as large as this many ordinary transfers of the same customer
ENOUGH_HISTORY = 3


def score(transfer: TransferRecord) -> tuple[int, list[str]]:
    points, reasons = 10, []
    since = transfer.customer_since
    if since is not None and (days := (transfer.made_on - since).days) < NEW_CUSTOMER_DAYS:
        points += 25
        reasons.append(f"the customer joined {days} days before")
    if transfer.other_transfers_that_day >= BUSY_DAY:
        points += 25
        reasons.append(f"{transfer.other_transfers_that_day} other transfers on the same day")
    if transfer.earlier_transfers >= ENOUGH_HISTORY:
        usual = transfer.earlier_transfers_inr / transfer.earlier_transfers
        if transfer.amount_inr >= UNUSUAL_TIMES * usual:
            points += 30
            reasons.append(f"at least {UNUSUAL_TIMES} times the customer's usual amount")
    if transfer.earlier_transfers_to_same_payee == 0:
        points += 15
        reasons.append("the first transfer to this payee")
    return min(points, 100), reasons
