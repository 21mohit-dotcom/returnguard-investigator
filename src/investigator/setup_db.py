"""Prepare the database:  python -m investigator.setup_db   (safe to run again)

Creates two database users with different rights, creates the tables, and grants each user the
minimum. This is the only code that runs as the database owner.
"""

import logging
from pathlib import Path

import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from dbos import DBOS, SQLAlchemyDatasource
from psycopg import sql

from investigator.config import OwnerSettings

WORKER_ROLE = "investigator_worker"
APP_ROLE = "investigator_app"
ROOT = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    config = Config(ROOT / "alembic.ini")
    config.set_main_option("script_location", str(ROOT / "migrations"))
    config.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    return config


def create_roles(url: str, passwords: dict[str, str]) -> None:
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        raw = connection.connection.driver_connection
        assert raw is not None  # noqa: S101 (an open connection always has one)
        for role, password in passwords.items():
            exists = connection.scalar(
                sa.text("SELECT 1 FROM pg_roles WHERE rolname = :role"), {"role": role}
            )
            # A hosted database has no superuser, and only one may repeat the limits in ALTER.
            what = (
                "ALTER ROLE {} PASSWORD {}"
                if exists
                else "CREATE ROLE {} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {}"
            )
            raw.execute(sql.SQL(what).format(sql.Identifier(role), sql.Literal(password)))
            if role == WORKER_ROLE:
                # A process that hangs in the middle of a step holds its case locked. This frees the
                # case for the others. No step waits for anything outside the database.
                limit = "ALTER ROLE {} SET idle_in_transaction_session_timeout = '60s'"
                raw.execute(sql.SQL(limit).format(sql.Identifier(role)))
    engine.dispose()


def setup(settings: OwnerSettings) -> None:
    url = settings.owner_database_url
    create_roles(
        url, {WORKER_ROLE: settings.worker_db_password, APP_ROLE: settings.app_db_password}
    )
    command.upgrade(alembic_config(url), "head")
    # DBOS keeps its queue and checkpoints in a separate schema, `dbos`, of the same database.
    for role in (WORKER_ROLE, APP_ROLE):
        DBOS.migrate(url, application_role=role)
    SQLAlchemyDatasource.migrate(url, application_role=WORKER_ROLE)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    setup(OwnerSettings())
    logging.getLogger(__name__).info("Database is ready.")
