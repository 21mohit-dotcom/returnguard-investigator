"""The case workflow: which states exist, and who may move a case between them.

This table is the whole workflow. A move that is not listed raises IllegalTransitionError, and a
listed move raises it too when the wrong actor asks. Only a human can close a case as fraud.
"""

from enum import StrEnum


class CaseState(StrEnum):
    NEW = "new"  # opened from an event, waiting for the Worker
    INVESTIGATING = "investigating"  # the Worker is gathering and weighing evidence
    AWAITING_APPROVAL = "awaiting_approval"  # the Worker proposed something, a human decides
    AWAITING_INFO = "awaiting_info"  # the customer was asked a question
    NEEDS_HUMAN = "needs_human"  # the Worker stopped and handed the case over
    AUTO_CLEARED = "auto_cleared"  # closed by the Worker as low risk (autonomy level 3 only)
    CLOSED_LEGIT = "closed_legit"
    CLOSED_FRAUD = "closed_fraud"


class Actor(StrEnum):
    WORKER = "worker"
    HUMAN = "human"
    SYSTEM = "system"  # the API, when an outside event (a customer reply) moves a case


CLOSED = frozenset({CaseState.AUTO_CLEARED, CaseState.CLOSED_LEGIT, CaseState.CLOSED_FRAUD})

_S = CaseState
_WORKER = frozenset({Actor.WORKER})
_HUMAN = frozenset({Actor.HUMAN})
_SYSTEM = frozenset({Actor.SYSTEM})

TRANSITIONS: dict[tuple[CaseState, CaseState], frozenset[Actor]] = {
    (_S.NEW, _S.INVESTIGATING): _WORKER,
    (_S.INVESTIGATING, _S.AWAITING_APPROVAL): _WORKER,
    (_S.INVESTIGATING, _S.AUTO_CLEARED): _WORKER,
    (_S.INVESTIGATING, _S.NEEDS_HUMAN): _WORKER,
    (_S.AWAITING_APPROVAL, _S.CLOSED_LEGIT): _HUMAN,
    (_S.AWAITING_APPROVAL, _S.CLOSED_FRAUD): _HUMAN,
    (_S.AWAITING_APPROVAL, _S.AWAITING_INFO): _HUMAN,
    (_S.AWAITING_APPROVAL, _S.NEEDS_HUMAN): _HUMAN,
    (_S.AWAITING_INFO, _S.INVESTIGATING): _SYSTEM,
    (_S.AWAITING_INFO, _S.NEEDS_HUMAN): _WORKER,
    (_S.NEEDS_HUMAN, _S.INVESTIGATING): _HUMAN,
    (_S.NEEDS_HUMAN, _S.CLOSED_LEGIT): _HUMAN,
    (_S.NEEDS_HUMAN, _S.CLOSED_FRAUD): _HUMAN,
    # A quality check confirms an automatic clearance or takes it back.
    (_S.AUTO_CLEARED, _S.CLOSED_LEGIT): _HUMAN,
    (_S.AUTO_CLEARED, _S.NEEDS_HUMAN): _HUMAN,
}


class IllegalTransitionError(Exception):
    pass


def check_transition(current: CaseState, target: CaseState, actor: Actor) -> None:
    allowed = TRANSITIONS.get((current, target))
    if allowed is None:
        raise IllegalTransitionError(f"A case cannot move from {current} to {target}.")
    if actor not in allowed:
        raise IllegalTransitionError(f"The {actor} may not move a case from {current} to {target}.")
