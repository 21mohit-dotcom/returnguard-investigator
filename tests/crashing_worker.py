"""The real Worker, but it kills itself with SIGKILL around its Nth database commit.

SIGKILL cannot be caught: no cleanup code runs, exactly like a power cut or an out-of-memory kill.
Usage: python -m tests.crashing_worker <before|after> <n>
"""

import os
import signal
import sys

from sqlalchemy import event

from investigator import worker

when, nth = sys.argv[1], int(sys.argv[2])
commits = 0


def crash(_: object) -> None:
    global commits
    commits += 1
    if commits == nth:
        os.kill(os.getpid(), signal.SIGKILL)


event.listen(worker.db.sessionmaker.class_, f"{when}_commit", crash)
worker.main()
