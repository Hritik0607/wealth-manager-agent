"""Alembic runs this file for every command (upgrade, downgrade, revision).

It answers two questions for Alembic:
1. Which database?  The URL from our Settings (WEALTH_DATABASE_URL), unless a test
   has already set one on the Alembic config.
2. What should the tables look like?  Base.metadata, which knows every table class
   in wealth_advisor/data/models.py.
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

from wealth_advisor.config import get_settings
from wealth_advisor.data.models import Base

config = context.config
# Set up logging from alembic.ini, except when a test runs Alembic: there it would
# replace pytest's own logging setup.
if config.config_file_name is not None and config.attributes.get("configure_logger", True):
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def database_url() -> str:
    """A URL set on the config (by tests) wins; otherwise use the app's settings."""
    return (
        config.get_main_option("sqlalchemy.url") or get_settings().database_url.get_secret_value()
    )


def run_migrations_offline() -> None:
    """'alembic upgrade head --sql': print the SQL instead of running it."""
    context.configure(url=database_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Normal mode: connect to the database and apply the changes."""
    engine = create_engine(database_url())
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
