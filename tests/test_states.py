from itertools import product

import pytest

from investigator.states import (
    CLOSED,
    TRANSITIONS,
    Actor,
    CaseState,
    IllegalTransitionError,
    check_transition,
)


@pytest.mark.parametrize(("current", "target", "actor"), list(product(CaseState, CaseState, Actor)))
def test_only_listed_moves_are_possible(
    current: CaseState, target: CaseState, actor: Actor
) -> None:
    if actor in TRANSITIONS.get((current, target), frozenset()):
        check_transition(current, target, actor)
    else:
        with pytest.raises(IllegalTransitionError):
            check_transition(current, target, actor)


def test_only_a_human_can_close_a_case_with_a_verdict() -> None:
    for (_, target), actors in TRANSITIONS.items():
        if target in (CaseState.CLOSED_FRAUD, CaseState.CLOSED_LEGIT):
            assert actors == {Actor.HUMAN}


def test_human_verdicts_are_final_and_every_open_state_has_a_way_out() -> None:
    sources = {current for current, _ in TRANSITIONS}
    assert set(CaseState) - sources == {CaseState.CLOSED_FRAUD, CaseState.CLOSED_LEGIT}


def test_every_state_can_be_reached_from_new_and_can_reach_a_closed_state() -> None:
    def reachable(start: CaseState) -> set[CaseState]:
        seen, todo = {start}, [start]
        while todo:
            here = todo.pop()
            for current, target in TRANSITIONS:
                if current is here and target not in seen:
                    seen.add(target)
                    todo.append(target)
        return seen

    assert reachable(CaseState.NEW) == set(CaseState)
    assert all(reachable(state) & CLOSED for state in CaseState)
