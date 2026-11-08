from typing import cast

from fastapi import Request

from app.db.session import Database
from app.shared.health import HealthService
from app.shared.repository import HealthRepository


def get_health_service(request: Request) -> HealthService:
    database = cast(Database, request.app.state.database)
    return HealthService(HealthRepository(database.engine))
