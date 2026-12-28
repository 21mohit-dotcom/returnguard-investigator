"""The judgement of nemotron-v2: rules first, and a language model only where they cannot decide.

nemotron-v1 let the model judge everything. On the dev cases it was better than the rules at telling
a family from a gang, and worse at recognising patterns that a rule simply counts. It also changed
its mind when a customer typed orders. So here:

- What the rules can settle stays with the rules. The model is not even asked.
- The model cannot clear a case with a high risk score. The only new thing it may have seen there is
  what the customer typed, and that is not proof.
"""

from collections.abc import Sequence

from investigator.assessment import HIGH_SCORE, Assessment, Item, Judge, Recommendation, latest
from investigator.llm import Model, ModelRequest
from investigator.model_judge import judge_with
from investigator.patterns import assess_with_patterns

SETTLED = (Recommendation.FRAUD, Recommendation.LEGIT)


def rules_then(model: Model) -> Judge:
    ask_model = judge_with(model)

    def judge_unclear_by_model(
        evidence: Sequence[Item], answers: Sequence[str] = ()
    ) -> Assessment | ModelRequest:
        by_rules = assess_with_patterns(evidence)
        if by_rules.recommendation in SETTLED:
            return by_rules
        opinion = ask_model(evidence, answers)
        if isinstance(opinion, ModelRequest) or opinion.recommendation is not Recommendation.LEGIT:
            return opinion
        if latest(evidence, "get_transaction").payload["risk_score"] < HIGH_SCORE:
            return opinion
        note = " The model would clear it, but a high score needs a record that explains it."
        return Assessment(
            by_rules.recommendation, by_rules.rationale + note, by_rules.claims, by_rules.question
        )

    return judge_unclear_by_model
