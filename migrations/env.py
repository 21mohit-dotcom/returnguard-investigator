from alembic import context
from sqlalchemy import create_engine

from investigator.config import OwnerSettings
from investigator.models import Base

url = context.config.get_main_option("sqlalchemy.url") or OwnerSettings().owner_database_url

with create_engine(url).connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
