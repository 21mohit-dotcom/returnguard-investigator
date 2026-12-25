"""The real Worker, but customer history is down: every call fails."""

from dataclasses import replace
from typing import Any

from investigator import tools, worker


def down(*_: Any) -> Any:
    raise TimeoutError("customer history is not answering")


NAME = "get_customer_history"
tools.TOOLS[NAME] = replace(tools.TOOLS[NAME], read=down)

if __name__ == "__main__":
    worker.main()
