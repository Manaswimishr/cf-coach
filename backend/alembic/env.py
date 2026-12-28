"""Alembic entry point: runs migrations using the app's own engine and models."""

from logging.config import fileConfig

from alembic import context

from app.db import get_engine
from app.models import Base


def run_migrations(connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) is not supported; run against a database.")

# The tests pass in a connection to the test database. The command line does not.
test_connection = context.config.attributes.get("connection")
if test_connection is not None:
    run_migrations(test_connection)
else:
    fileConfig(context.config.config_file_name)
    with get_engine().connect() as connection:
        run_migrations(connection)
