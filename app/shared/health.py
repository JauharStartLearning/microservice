import asyncio

from sqlalchemy.exc import SQLAlchemyError

from app.shared.exceptions import ServiceUnavailable
from app.shared.repository import HealthRepository


class HealthService:
    def __init__(self, repository: HealthRepository) -> None:
        self.repository = repository

    async def check(self, timeout_seconds: float) -> None:
        try:
            async with asyncio.timeout(timeout_seconds):
                await self.repository.ping()
        except (TimeoutError, SQLAlchemyError, OSError) as exc:
            raise ServiceUnavailable("Database unavailable", error_code="DB_UNAVAILABLE") from exc
