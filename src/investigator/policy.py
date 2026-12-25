"""The permission check that runs before every tool call.

It is plain Python with no database, no network and no language model, so every rule can be
unit-tested, and nothing a model writes can change the answer. The default answer is no.

Autonomy is granted per tool: each tool names the lowest level that may use it.
"""

from dataclasses import dataclass
from decimal import Decimal
from enum import IntEnum, StrEnum

from investigator.states import CaseState


class Tier(StrEnum):
    READ = "read"  # look something up
    INTERNAL = "internal"  # write to our own case file
    PROPOSE = "propose"  # ask a human; nothing happens until they approve
    BOUNDED = "bounded"  # act alone, only at level 3 and under the exposure limit


class Autonomy(IntEnum):
    SHADOW = 0  # investigate and take notes; humans get every case
    SUGGEST = 1  # may also propose how to close a case
    ASSIST = 2  # may also propose contacting the customer
    BOUNDED = 3  # may also clear low-exposure cases that look legitimate


# With this many of its own clearances waiting for a human check, the Worker clears nothing more.
MAX_CHECKS_WAITING = 10


class Effect(StrEnum):
    ALLOW = "allow"
    NEEDS_APPROVAL = "needs_approval"
    DENY = "deny"


# Decisions that belong to humans at every autonomy level. No such tool exists, and the registry
# refuses to create one. An unlisted name is denied as well; this list gives a clearer reason.
RESERVED_FOR_HUMANS = frozenset(
    {
        "block_customer",
        "unblock_customer",
        "authorise_transaction",
        "approve_refund",
        "reject_refund",
        "transfer_money",
        "change_risk_policy",
        "change_autonomy_level",
        "approve_proposal",
        "close_case",
    }
)


@dataclass(frozen=True)
class ToolRule:
    """The part of a tool that the policy needs to know."""

    name: str
    tier: Tier
    min_level: Autonomy


@dataclass(frozen=True)
class Limits:
    """What humans currently allow. Read from the database before every tool call."""

    enabled: bool
    level: Autonomy
    auto_clear_max_inr: Decimal
    checks_waiting: int = 0


@dataclass(frozen=True)
class PolicyDecision:
    effect: Effect
    reason: str


def check(
    name: str, rule: ToolRule | None, limits: Limits, state: CaseState, exposure_inr: Decimal
) -> PolicyDecision:
    def deny(reason: str) -> PolicyDecision:
        return PolicyDecision(Effect.DENY, reason)

    if not limits.enabled:
        return deny("The Worker is switched off.")
    if name in RESERVED_FOR_HUMANS:
        return deny(f"'{name}' is reserved for humans at every autonomy level.")
    if rule is None:
        return deny(f"'{name}' is not a registered tool.")
    if state is not CaseState.INVESTIGATING:
        return deny(f"The Worker may only act while investigating; this case is {state}.")
    if limits.level < rule.min_level:
        return deny(
            f"'{name}' needs autonomy level {int(rule.min_level)}; "
            f"the Worker is at level {int(limits.level)}."
        )
    if rule.tier is Tier.PROPOSE:
        return PolicyDecision(Effect.NEEDS_APPROVAL, "A human must approve this.")
    if rule.tier is Tier.BOUNDED:
        if limits.level < Autonomy.BOUNDED:
            return deny("Acting without approval needs autonomy level 3.")
        if limits.checks_waiting >= MAX_CHECKS_WAITING:
            return deny(f"{limits.checks_waiting} earlier clearances wait for a human check.")
        if exposure_inr > limits.auto_clear_max_inr:
            return deny(
                f"Exposure ₹{exposure_inr} is above the ₹{limits.auto_clear_max_inr} "
                "limit for acting without approval."
            )
    return PolicyDecision(Effect.ALLOW, f"{rule.tier} tool allowed at level {int(limits.level)}.")
