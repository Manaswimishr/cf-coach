"""Alembic entry point: runs migrations using the app's own engine and models."""

from logging.config import fileConfig

from alembic import context

from app.db import get_engine
from app.models import Base

if context.config.config_file_name is not None:
    fileConfig(context.config.config_file_name)

if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) is not supported; run against a database.")

with get_engine().connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()
