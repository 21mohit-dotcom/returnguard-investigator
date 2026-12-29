"""Every version of the Worker that exists.

A version is the whole Worker, not only its judgement: which tools it reads with, how it weighs what
it finds, and how patient it is with customers. What it is ALLOWED to do is not part of a version.
Permissions live in policy.py and the database, and are the same for all of them.

Which version is in force is not decided here. A human decides, and the database remembers.
To add a version, add one entry to VERSIONS. Never edit one that has been in force: add a new one.
The Worker can suggest versions too. learned.py adds those from the database.
"""

import hashlib
import inspect
import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from types import ModuleType

from investigator import (
    assessment,
    model_judge,
    patterns,
    precedents,
    rings,
    rings_and_precedents,
    tools,
)
from investigator.assessment import Judge, assess_with_rules
from investigator.careful_precedents import assess_with_careful_precedents
from investigator.llm import Model
from investigator.model_judge import judge_with
from investigator.patterns import assess_with_patterns
from investigator.policy import Tier
from investigator.precedents import assess_with_precedents
from investigator.rings import assess_with_rings
from investigator.rings_and_precedents import assess_with_rings_and_precedents
from investigator.second_opinion import rules_then

# Free on OpenRouter in December 2026. Free models come and go: when this one goes, its saved
# answers still show what it did, and a new version names a new model.
NEMOTRON = Model("openrouter", "nvidia/nemotron-3.5-super-vl:free")
# Small enough for a laptop without a graphics card. Private and unlimited, but slow.
QWEN = Model("ollama", "qwen3.5:4b")

BASIC_READS = ("get_transaction", "get_customer_history", "find_linked_customers")


@dataclass(frozen=True)
class Version:
    name: str
    description: str
    reads: tuple[str, ...]  # on top of these, every version asks the system a case came from
    judge: Judge
    max_customer_reminders: int = 1
    model: Model | None = None
    builds_on: tuple[ModuleType, ...] = ()  # judgements of other versions that this one calls
    made_from: str = ""  # for a version that is data and not code, see learned.py

    def __post_init__(self) -> None:
        for name in self.reads:
            if name not in tools.TOOLS or tools.TOOLS[name].rule.tier is not Tier.READ:
                raise ValueError(f"{self.name} may only list read tools, not '{name}'.")

    @cached_property
    def fingerprint(self) -> str:
        """Changes when the code of this version is edited, so a test result cannot be reused for
        something else. It covers the judgement and the read tools, not what all versions share."""
        handlers = [tools.TOOLS[name].read for name in self.reads]
        files = {inspect.getfile(self.judge), assessment.__file__}
        files.update(inspect.getfile(module) for module in self.builds_on)
        if self.model is not None:
            files.add(str(model_judge.PROMPT))
        limits = [tools.HISTORY_DAYS, tools.TRANSFER_LIMIT_INR, tools.NEWCOMER_DAYS]
        parts = [
            json.dumps([self.name, self.judge.__name__, self.max_customer_reminders, limits]),
            *(inspect.getsource(handler) for handler in handlers if handler is not None),
            repr(self.model),
            *(
                Path(file).read_text(encoding="utf-8")
                for file in sorted(files, key=lambda f: Path(f).name)
            ),
        ]
        if self.made_from:
            parts.append(self.made_from)
        return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Plan:
    """Fixed when a round starts, so a promotion never changes a case halfway through.

    It lives here and not in worker.py because it is saved in a checkpoint. A class defined in the
    file a process was started from is saved under the name `__main__`, and a process started in
    another way cannot read it back.
    """

    version: str
    reads: list[str]
    challenger: str | None
    problem: str = ""


VERSIONS: dict[str, Version] = {
    version.name: version
    for version in (
        Version(
            name="rules-v1",
            description="Score, history and links. Every link counts the same.",
            reads=BASIC_READS,
            judge=assess_with_rules,
        ),
        Version(
            name="rules-v2",
            description="Also looks for split transfers and new rings; an address is a weak link.",
            reads=(*BASIC_READS, "find_transfer_patterns"),
            judge=assess_with_patterns,
        ),
        Version(
            name="precedents-v1",
            description="rules-v2, and where it cannot decide, how humans closed similar cases.",
            reads=(*BASIC_READS, "find_transfer_patterns", "find_similar_cases"),
            judge=assess_with_precedents,
            builds_on=(patterns,),
        ),
        Version(
            name="rings-v1",
            description="rules-v2, but follows links for three steps and ignores a shop's phone.",
            reads=(*BASIC_READS, "find_transfer_patterns", "follow_links"),
            judge=assess_with_rings,
            builds_on=(patterns,),
        ),
        Version(
            name="precedents-v2",
            description="rings-v1, and where it cannot decide, how humans closed similar cases.",
            reads=(
                *BASIC_READS,
                "find_transfer_patterns",
                "follow_links",
                "find_similar_cases",
            ),
            judge=assess_with_rings_and_precedents,
            builds_on=(patterns, rings, precedents),
        ),
        Version(
            name="precedents-v3",
            description="precedents-v2, but looking like a fraudster accuses nobody.",
            reads=(
                *BASIC_READS,
                "find_transfer_patterns",
                "follow_links",
                "find_similar_cases",
            ),
            judge=assess_with_careful_precedents,
            builds_on=(patterns, rings, precedents, rings_and_precedents),
        ),
        *(
            Version(
                name=name,
                description=f"{model.name} weighs the evidence; code checks what it says.",
                reads=(*BASIC_READS, "find_transfer_patterns"),
                judge=judge_with(model),
                model=model,
            )
            for name, model in (("nemotron-v1", NEMOTRON), ("qwen-v1", QWEN))
        ),
        Version(
            name="nemotron-v2",
            description=f"rules-v2, and where it cannot decide, {NEMOTRON.name}.",
            reads=(*BASIC_READS, "find_transfer_patterns"),
            judge=rules_then(NEMOTRON),
            model=NEMOTRON,
            builds_on=(patterns, model_judge),
        ),
    )
}
