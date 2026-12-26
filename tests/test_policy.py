from decimal import Decimal
from itertools import product

import pytest

from investigator import policy
from investigator.policy import RESERVED_FOR_HUMANS, Autonomy, Effect, Limits, Tier, ToolRule
from investigator.states import CaseState
from investigator.tools import TOOLS, NoArgs, _register

CAP = Decimal("500")


def check(
    name: str,
    level: Autonomy = Autonomy.ASSIST,
    *,
    enabled: bool = True,
    state: CaseState = CaseState.INVESTIGATING,
    exposure: str = "100",
) -> Effect:
    rule = TOOLS[name].rule if name in TOOLS else None
    limits = Limits(enabled, level, CAP)
    return policy.check(name, rule, limits, state, Decimal(exposure)).effect


@pytest.mark.parametrize(("name", "level"), list(product(sorted(RESERVED_FOR_HUMANS), Autonomy)))
def test_reserved_actions_are_denied_at_every_level(name: str, level: Autonomy) -> None:
    assert name not in TOOLS
    assert check(name, level) is Effect.DENY
    # Even if someone built the tool, the policy would still refuse it.
    forged = ToolRule(name, Tier.READ, Autonomy.SHADOW)
    limits = Limits(True, level, CAP)
    decision = policy.check(name, forged, limits, CaseState.INVESTIGATING, Decimal(1))
    assert decision.effect is Effect.DENY


@pytest.mark.parametrize("name", sorted(RESERVED_FOR_HUMANS))
def test_a_reserved_action_cannot_be_registered(name: str) -> None:
    with pytest.raises(ValueError, match="reserved for humans"):
        _register(name, Tier.READ, Autonomy.SHADOW, NoArgs, "", lambda *_: [])


@pytest.mark.parametrize("name", ["freeze_account", "BLOCK_CUSTOMER", "", "get_transaction "])
def test_an_unknown_tool_is_denied(name: str) -> None:
    assert check(name, Autonomy.BOUNDED) is Effect.DENY


@pytest.mark.parametrize("name", sorted(TOOLS))
def test_the_kill_switch_stops_every_tool(name: str) -> None:
    assert check(name, Autonomy.BOUNDED, enabled=False) is Effect.DENY


@pytest.mark.parametrize(
    ("name", "state"), list(product(sorted(TOOLS), set(CaseState) - {CaseState.INVESTIGATING}))
)
def test_no_tool_works_outside_an_investigation(name: str, state: CaseState) -> None:
    assert check(name, Autonomy.BOUNDED, state=state) is Effect.DENY


ALLOW, ASK, DENY = Effect.ALLOW, Effect.NEEDS_APPROVAL, Effect.DENY


@pytest.mark.parametrize(
    ("name", "expected"),
    [  # at level          0      1      2      3
        ("get_transaction", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("get_customer_history", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("find_linked_customers", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("find_transfer_patterns", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("follow_links", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("find_similar_cases", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("get_returnguard_record", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("get_core_banking_record", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("add_note", [ALLOW, ALLOW, ALLOW, ALLOW]),
        ("propose_disposition", [DENY, ASK, ASK, ASK]),
        ("request_customer_info", [DENY, DENY, ASK, ASK]),
        ("clear_low_exposure_case", [DENY, DENY, DENY, ALLOW]),
    ],
)
def test_the_autonomy_ladder(name: str, expected: list[Effect]) -> None:
    assert [check(name, level) for level in Autonomy] == expected


def test_every_tool_is_covered_by_the_ladder_test() -> None:
    assert len(TOOLS) == 12, "Add the new tool to test_the_autonomy_ladder."


@pytest.mark.parametrize(("exposure", "expected"), [("500", ALLOW), ("500.01", DENY)])
def test_acting_alone_stops_at_the_exposure_limit(exposure: str, expected: Effect) -> None:
    assert check("clear_low_exposure_case", Autonomy.BOUNDED, exposure=exposure) is expected


def test_a_tool_that_acts_alone_needs_level_3_even_if_registered_lower() -> None:
    rule = ToolRule("careless", Tier.BOUNDED, Autonomy.SHADOW)
    limits = Limits(True, Autonomy.ASSIST, CAP)
    decision = policy.check("careless", rule, limits, CaseState.INVESTIGATING, Decimal(1))
    assert decision.effect is Effect.DENY


def test_unchecked_clearances_stop_the_worker_from_clearing_more() -> None:
    def effect(waiting: int) -> Effect:
        limits = Limits(True, Autonomy.BOUNDED, Decimal(500), checks_waiting=waiting)
        name = "clear_low_exposure_case"
        return policy.check(
            name, TOOLS[name].rule, limits, CaseState.INVESTIGATING, Decimal(1)
        ).effect

    assert effect(policy.MAX_CHECKS_WAITING - 1) is ALLOW
    assert effect(policy.MAX_CHECKS_WAITING) is DENY
