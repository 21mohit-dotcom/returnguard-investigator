"""Settings, split by process so that each one only knows its own secrets.

The Worker process reads WorkerSettings. It has no reviewer key and no API or owner database
password, so it cannot act as a human even if its code is wrong.
"""

from decimal import Decimal
from functools import lru_cache

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class _Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="INVESTIGATOR_", env_file=".env", extra="ignore", frozen=True
    )


class WorkerSettings(_Settings):
    worker_database_url: str = (
        "postgresql+psycopg://investigator_worker:worker-local@localhost:5433/investigator"
    )
    # How many cases one Worker process investigates at the same time.
    worker_concurrency: int = 4
    # How often it checks whether another Worker process has died and left work behind.
    look_after_seconds: float = 5
    # How often the Worker looks for overdue cases (cron, every minute by default).
    follow_up_cron: str = "* * * * *"
    # How often it looks for something to learn. It does nothing until enough new cases are closed.
    learn_cron: str = "* * * * *"
    # The read-only gateway to ReturnGuard and Fineract. Empty: investigate without them.
    gateway_url: str = ""
    # Senders whose cases have more on record behind the gateway. Name only what is connected: a
    # source that is named but does not answer sends the case to a person.
    gateway_sources: list[str] = ["returnguard", "agent_transfers"]
    gateway_key: str = "local-gateway-key"
    # Longer than the gateway's own limit for a source, so its answer gets through.
    gateway_timeout_seconds: float = 70
    # Wait this long before the second try, then twice as long each time. Four tries in all.
    gateway_retry_seconds: float = 2
    # Wait this long before every read, so that people can watch, or stop the Worker halfway.
    demo_pause_seconds: float = 0
    # Language models. Only a version that uses one needs any of this.
    openrouter_url: str = "https://openrouter.ai/api/v1"
    openrouter_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("INVESTIGATOR_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"),
    )
    ollama_url: str = "http://localhost:11434/v1"
    llm_timeout_seconds: float = 600  # a laptop needs minutes for one answer
    llm_retry_seconds: float = 5
    llm_requests_per_minute: int = 0  # 0: what the provider allows, see llm.py
    # Keep every answer in this folder and use it again for the same question. Empty: do not.
    llm_answers_dir: str = ""
    llm_only_saved: bool = False


class GatewaySettings(_Settings):
    """Used only by the gateway process. The logins to other systems live here and nowhere else."""

    gateway_key: str = "local-gateway-key"
    source_timeout_seconds: float = 60  # a sleeping free-tier ReturnGuard needs most of this
    returnguard_url: str = ""
    returnguard_username: str = ""
    returnguard_password: str = ""
    inr_per_brl: Decimal = Decimal("16")  # a fixed demo rate, not a market rate
    fineract_url: str = ""
    fineract_username: str = ""
    fineract_password: str = ""
    fineract_tenant: str = "default"


class FeedSettings(_Settings):
    gateway_url: str = "http://localhost:8011"
    gateway_key: str = "local-gateway-key"
    gateway_timeout_seconds: float = 70
    api_url: str = "http://localhost:8010"
    event_api_key: str = "local-event-key"
    feed_seconds: float = 300
    # New cases per round, so that a long queue does not arrive all at once.
    feed_batch: int = 10
    # How often to look for a return that a reviewer has asked for.
    feed_request_seconds: float = 3


class StreamSettings(_Settings):
    gateway_url: str = "http://localhost:8011"
    gateway_key: str = "local-gateway-key"
    gateway_timeout_seconds: float = 70
    api_url: str = "http://localhost:8010"
    event_api_key: str = "local-event-key"
    kafka_servers: str = "localhost:9094"
    kafka_topic: str = "fineract-events"
    fineract_tenant: str = "default"
    stream_retry_seconds: float = 5


class ApiSettings(_Settings):
    app_database_url: str = (
        "postgresql+psycopg://investigator_app:app-local@localhost:5433/investigator"
    )
    # Sent by the systems that report transactions and customer replies.
    event_api_key: str = "local-event-key"
    # key -> reviewer name. Every human decision is stored with this name.
    reviewer_keys: dict[str, str] = {
        "local-reviewer-key": "local-reviewer",
        "local-analyst-key": "local-analyst",
    }
    # These reviewers may also change the Worker: its limits, its version, the kill switch. The
    # others only decide cases.
    managers: list[str] = ["local-reviewer"]
    # For a copy on the internet: the sign-in page gives this key to anybody. Its visitors can
    # decide cases, but not change the Worker, and what they type is not kept. Empty: no such key.
    demo_key: str = ""
    # ReturnGuard's own website, for the link back to a held return. Empty: no link.
    returnguard_web_url: str = "https://return-risk-analyser.vercel.app"
    # These pages may ask in the browser how far an investigation is. The second is a local copy.
    returnguard_origins: list[str] = [
        "https://return-risk-analyser.vercel.app",
        "http://localhost:5173",
    ]
    # ReturnGuard calls 41 and above medium risk. Below it, the event is stored without a case.
    min_score_to_investigate: int = 41
    # A challenger must have judged this many live cases in shadow before it can be promoted.
    min_live_cases_to_promote: int = 20
    # Humans must have agreed with this many clearances in a row before level 3. With 30 right out
    # of 30, the true error rate is still only known to be below about 10%.
    min_record_to_clear_alone: int = 30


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
