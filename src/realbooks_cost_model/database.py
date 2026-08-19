"""Connection helpers for the RealBooks MariaDB database.

Credentials are read from environment variables and must never be committed.
The development database is reachable only while connected to the RealBooks VPN.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import Any, Mapping


_ENV_KEYS = {
    "host": "REALBOOKS_DB_HOST",
    "port": "REALBOOKS_DB_PORT",
    "database": "REALBOOKS_DB_NAME",
    "user": "REALBOOKS_DB_USER",
    "password": "REALBOOKS_DB_PASSWORD",
}


def load_dotenv(path: str | Path = ".env") -> None:
    """Load simple ``KEY=VALUE`` entries without overriding the environment."""

    env_path = Path(path)
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


@dataclass(frozen=True)
class DatabaseConfig:
    """Validated connection parameters for MariaDB."""

    host: str
    port: int
    database: str
    user: str
    password: str = field(repr=False)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> "DatabaseConfig":
        """Build configuration from ``REALBOOKS_DB_*`` environment variables."""

        values = os.environ if environ is None else environ
        missing = [env_key for env_key in _ENV_KEYS.values() if not values.get(env_key)]
        if missing:
            raise ValueError(f"Missing database environment variables: {', '.join(missing)}")
        try:
            port = int(values[_ENV_KEYS["port"]])
        except ValueError as exc:
            raise ValueError("REALBOOKS_DB_PORT must be an integer") from exc
        if not 1 <= port <= 65535:
            raise ValueError("REALBOOKS_DB_PORT must be between 1 and 65535")
        return cls(
            host=values[_ENV_KEYS["host"]],
            port=port,
            database=values[_ENV_KEYS["database"]],
            user=values[_ENV_KEYS["user"]],
            password=values[_ENV_KEYS["password"]],
        )

    def connect_kwargs(self) -> dict[str, Any]:
        """Return keyword arguments accepted by :func:`pymysql.connect`."""

        return {
            "host": self.host,
            "port": self.port,
            "database": self.database,
            "user": self.user,
            "password": self.password,
            "charset": "utf8mb4",
            "connect_timeout": 10,
            "read_timeout": 30,
            "write_timeout": 30,
            "autocommit": False,
        }


def connect(config: DatabaseConfig | None = None) -> Any:
    """Open a MariaDB connection; the caller owns and must close it."""

    try:
        import pymysql
    except ImportError as exc:  # pragma: no cover - depends on local environment
        raise RuntimeError("Install project dependencies to use MariaDB") from exc
    if config is None:
        load_dotenv()
        config = DatabaseConfig.from_env()
    return pymysql.connect(**config.connect_kwargs())
