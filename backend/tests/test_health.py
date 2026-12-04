import asyncio

from app import main


class FakeDatabaseSession:
    def __init__(self):
        self.statements = []

    async def execute(self, statement):
        self.statements.append(statement)


def test_health_check_does_not_use_database():
    assert asyncio.run(main.health_check()) == {"status": "ok"}


def test_database_health_check_runs_select_one():
    session = FakeDatabaseSession()

    result = asyncio.run(main.database_health_check(session))

    assert result == {"status": "ok", "db": "connected"}
    assert len(session.statements) == 1
    assert str(session.statements[0]) == "SELECT 1"
    assert "/health/db" in main.app.openapi()["paths"]
