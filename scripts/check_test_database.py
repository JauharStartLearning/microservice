import os

from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError


def validate_test_database_url(value: str) -> str:
    try:
        url = make_url(value)
    except ArgumentError, ValueError:
        raise ValueError("TEST_DATABASE_URL must be a valid MariaDB URL") from None
    if (
        url.drivername not in {"mariadb+asyncmy", "mariadb+aiomysql"}
        or not url.database
        or not url.database.endswith("_test")
        # Driver query options can override the database named in the URL path.
        or url.query != {"charset": "utf8mb4"}
    ):
        raise ValueError(
            "TEST_DATABASE_URL requires an async MariaDB database ending in _test "
            "with only charset=utf8mb4 in the query string"
        )
    return value


if __name__ == "__main__":
    try:
        validate_test_database_url(os.environ.get("TEST_DATABASE_URL", ""))
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
