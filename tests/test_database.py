from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from realbooks_cost_model.database import DatabaseConfig


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "check_database_connection",
    ROOT / "scripts/check_database_connection.py",
)
assert SPEC is not None and SPEC.loader is not None
CHECK_CLI = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK_CLI)


def _environment() -> dict[str, str]:
    return {
        "REALBOOKS_DB_HOST": "db.example.test",
        "REALBOOKS_DB_PORT": "3306",
        "REALBOOKS_DB_NAME": "example",
        "REALBOOKS_DB_USER": "app",
        "REALBOOKS_DB_PASSWORD": "secret",
    }


def test_database_config_from_env() -> None:
    config = DatabaseConfig.from_env(_environment())

    assert config.host == "db.example.test"
    assert config.port == 3306
    assert config.database == "example"
    assert config.connect_kwargs()["charset"] == "utf8mb4"
    assert "secret" not in repr(config)


def test_database_config_rejects_missing_value() -> None:
    environment = _environment()
    del environment["REALBOOKS_DB_PASSWORD"]

    with pytest.raises(ValueError, match="REALBOOKS_DB_PASSWORD"):
        DatabaseConfig.from_env(environment)


@pytest.mark.parametrize("port", ["invalid", "0", "65536"])
def test_database_config_rejects_invalid_port(port: str) -> None:
    environment = _environment()
    environment["REALBOOKS_DB_PORT"] = port

    with pytest.raises(ValueError, match="REALBOOKS_DB_PORT"):
        DatabaseConfig.from_env(environment)


class _Cursor:
    def __init__(self, connection: "_Connection") -> None:
        self.connection = connection
        self.last_query = ""

    def __enter__(self) -> "_Cursor":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def execute(self, query: str) -> None:
        self.last_query = query
        self.connection.queries.append(query)

    def fetchone(self) -> tuple[int]:
        if self.last_query == "SELECT @@tx_read_only":
            return (self.connection.read_only_value,)
        return (1,)


class _Connection:
    def __init__(self, *, read_only_value: int = 1) -> None:
        self.queries: list[str] = []
        self.read_only_value = read_only_value
        self.rolled_back = False
        self.closed = False

    def cursor(self) -> _Cursor:
        return _Cursor(self)

    def rollback(self) -> None:
        self.rolled_back = True

    def close(self) -> None:
        self.closed = True


def test_connection_check_enforces_read_only_and_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    connection = _Connection()
    monkeypatch.setattr(CHECK_CLI, "connect", lambda: connection)

    CHECK_CLI.main()

    assert connection.queries == [
        "SET SESSION TRANSACTION READ ONLY",
        "START TRANSACTION READ ONLY",
        "SELECT @@tx_read_only",
        "SELECT 1",
    ]
    assert connection.rolled_back is True
    assert connection.closed is True
    assert capsys.readouterr().out == "Read-only database connection successful.\n"


def test_connection_check_redacts_failure_and_still_rolls_back(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connection = _Connection(read_only_value=0)
    monkeypatch.setattr(CHECK_CLI, "connect", lambda: connection)

    with pytest.raises(SystemExit, match="VPN/private routing") as exc:
        CHECK_CLI.main()

    assert "db.example" not in str(exc.value)
    assert connection.rolled_back is True
    assert connection.closed is True
