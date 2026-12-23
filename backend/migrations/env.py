from alembic import context
from sqlalchemy import create_engine

from verity.config import get_settings
from verity.db import models  # noqa: F401  registers the tables
from verity.db.base import Base

settings = get_settings()
url = settings.migration_database_url or settings.database_url


def run() -> None:
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=Base.metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    with create_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


run()
