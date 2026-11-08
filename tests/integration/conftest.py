import os
from types import SimpleNamespace

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.config import Settings
from app.db.session import Database
from app.main import create_app
from scripts.check_test_database import validate_test_database_url


@pytest.fixture(scope="session")
def test_database_url():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.skip("Set TEST_DATABASE_URL to a dedicated MariaDB database ending in _test")
    try:
        return validate_test_database_url(value)
    except ValueError as exc:
        pytest.fail(str(exc))


@pytest.fixture(scope="session")
def migrated_database(test_database_url):
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("DATABASE_URL", test_database_url)
        patch.setenv("APP_ENV", "local")
        patch.setenv("AUTH_DEV_BYPASS", "false")
        command.upgrade(Config("alembic.ini"), "head")
    return test_database_url


@pytest.fixture
async def database(migrated_database):
    database = Database(Settings(_env_file=None, database_url=migrated_database))
    try:
        async with database.engine.connect() as connection:
            version = await connection.scalar(text("SELECT VERSION()"))
            assert "MariaDB" in version and version.startswith("11.")
        yield database
    finally:
        await database.dispose()


@pytest.fixture
async def connection(database):
    async with database.engine.connect() as connection:
        transaction = await connection.begin()
        try:
            yield connection
        finally:
            await transaction.rollback()


@pytest.fixture
def session_factory(connection):
    return async_sessionmaker(
        bind=connection,
        expire_on_commit=False,
        autoflush=False,
        join_transaction_mode="create_savepoint",
    )


@pytest.fixture
async def api(database, session_factory, settings):
    app = create_app(settings)
    app.state.database = SimpleNamespace(engine=database.engine, session_factory=session_factory)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
