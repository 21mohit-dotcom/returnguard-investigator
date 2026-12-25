"""Settings, split by process so that each one only knows its own secrets.

The Worker process reads WorkerSettings. It has no reviewer key and no API or owner database
password, so it cannot act as a human even if its code is wrong.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class _Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INVESTIGATOR_", env_file=".env", extra="ignore", frozen=True
    )


class WorkerSettings(_Settings):
    worker_database_url: str = (
        "postgresql+psycopg://investigator_worker:worker-local@localhost:5433/investigator"
    )
    worker_version: str = "rules-v1"
    # How many cases one Worker process investigates at the same time.
    worker_concurrency: int = 4
    max_customer_reminders: int = 1
    # How often the Worker looks for overdue cases (cron, every minute by default).
    follow_up_cron: str = "* * * * *"


class ApiSettings(_Settings):
    app_database_url: str = (
        "postgresql+psycopg://investigator_app:app-local@localhost:5433/investigator"
    )
    # Sent by the systems that report transactions and customer replies.
    event_api_key: str = "local-event-key"
    # key -> reviewer name. Every human decision is stored with this name.
    reviewer_keys: dict[str, str] = {"local-reviewer-key": "local-reviewer"}
    # ReturnGuard calls 41 and above medium risk. Below it, the event is stored without a case.
    min_score_to_investigate: int = 41


class OwnerSettings(_Settings):
    """Used only by `python -m investigator.setup_db`, never by a running service."""

    owner_database_url: str = (
        "postgresql+psycopg://investigator:investigator@localhost:5433/investigator"
    )
    worker_db_password: str = "worker-local"  # noqa: S105 (local default, override in production)
    app_db_password: str = "app-local"  # noqa: S105


@lru_cache
def worker_settings() -> WorkerSettings:
    return WorkerSettings()


@lru_cache
def api_settings() -> ApiSettings:
    return ApiSettings()
