"""How the API hands an investigation to the Worker.

The two processes share one queue, kept in Postgres by DBOS. The API can only add to it.
"""

from dbos import DBOSClient, EnqueueOptions
from sqlalchemy.orm import Session

from investigator.intake import Enqueue
from investigator.models import Case

QUEUE = "investigations"
WORKFLOW = "investigate"
APP_NAME = "investigator"
# DBOS only resumes unfinished work that was started by the same version. Change this when the
# order of steps in worker.investigate() changes, and only once the queue is empty. It is separate
# from the Worker version (prompt, model, rules), which can change with cases in progress.
WORKFLOW_VERSION = "1"
_LOWEST_PRIORITY = 2**31 - 1


def priority_for(case: Case) -> int:
    """DBOS runs the smallest number first, so a bigger expected loss gives a smaller number."""
    return max(1, _LOWEST_PRIORITY - int(case.expected_loss_inr))


def workflow_id(case_id: int, round_: int) -> str:
    return f"case-{case_id}-round-{round_}"


def make_enqueue(client: DBOSClient) -> Enqueue:
    def enqueue(session: Session, case: Case) -> None:
        options: EnqueueOptions = {
            "workflow_name": WORKFLOW,
            "queue_name": QUEUE,
            # The same id twice is the same investigation, never a second one.
            "workflow_id": workflow_id(case.id, case.round),
            "priority": priority_for(case),
        }
        client.enqueue_in_transaction(session, options, case.id, case.round)

    return enqueue
