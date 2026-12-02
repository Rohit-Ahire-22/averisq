import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool
from sqlalchemy.engine import make_url

from app.db.base import Base
from app.db.database import DATABASE_URL
import app.models  # noqa: F401 - registers every model on Base.metadata

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

PROTECTED_DATABASE_NAME = "sentinel_db"
ALLOW_PROTECTED_MIGRATIONS_ENV = "AVERISQ_ALLOW_PROTECTED_MIGRATIONS"


def _assert_safe_migration_target(url: str) -> None:
    """Refuse to run migrations against the production database by accident."""
    database_name = make_url(url).database

    if (
        database_name == PROTECTED_DATABASE_NAME
        and os.getenv(ALLOW_PROTECTED_MIGRATIONS_ENV) != "1"
    ):
        raise RuntimeError(
            f"Refusing to run Alembic against protected database "
            f"'{PROTECTED_DATABASE_NAME}'. Set "
            f"{ALLOW_PROTECTED_MIGRATIONS_ENV}=1 only for an intentional, "
            f"reviewed migration."
        )

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = DATABASE_URL
    _assert_safe_migration_target(url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    _assert_safe_migration_target(DATABASE_URL)

    connectable = create_engine(
        DATABASE_URL,
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
