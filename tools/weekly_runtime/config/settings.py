from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Settings:
    azure_sql_server: str | None
    azure_sql_database: str | None
    azure_sql_driver: str
    azure_sql_encrypt: bool
    azure_sql_trust_server_certificate: bool
    azure_sql_connection_timeout_seconds: int
    lowes_request_timeout_seconds: float
    lowes_request_delay_seconds: float
    lowes_user_agent: str
    lowes_use_playwright: bool
    kidde_request_timeout_seconds: float
    kidde_request_delay_seconds: float
    kidde_user_agent: str
    kidde_use_playwright: bool
    allow_azure_sql_writes: bool

    @classmethod
    def from_env(cls, env_file: str | None = ".env") -> "Settings":
        if env_file:
            load_dotenv(env_file, override=False)
        return cls(
            azure_sql_server=os.getenv("AZURE_SQL_SERVER"),
            azure_sql_database=os.getenv("AZURE_SQL_DATABASE"),
            azure_sql_driver=os.getenv("AZURE_SQL_DRIVER", "ODBC Driver 18 for SQL Server"),
            azure_sql_encrypt=_as_bool(os.getenv("AZURE_SQL_ENCRYPT", "true")),
            azure_sql_trust_server_certificate=_as_bool(
                os.getenv("AZURE_SQL_TRUST_SERVER_CERTIFICATE", "false")
            ),
            azure_sql_connection_timeout_seconds=int(
                os.getenv("AZURE_SQL_CONNECTION_TIMEOUT_SECONDS", "120")
            ),
            lowes_request_timeout_seconds=float(os.getenv("LOWES_REQUEST_TIMEOUT_SECONDS", "20")),
            lowes_request_delay_seconds=max(1.0, float(os.getenv("LOWES_REQUEST_DELAY_SECONDS", "2"))),
            lowes_user_agent=os.getenv(
                "LOWES_USER_AGENT",
                "KiddeIntelligenceHub/0.1 (public product research; conservative requests)",
            ),
            lowes_use_playwright=_as_bool(os.getenv("LOWES_USE_PLAYWRIGHT", "false")),
            kidde_request_timeout_seconds=float(os.getenv("KIDDE_REQUEST_TIMEOUT_SECONDS", "20")),
            kidde_request_delay_seconds=max(
                1.0, float(os.getenv("KIDDE_REQUEST_DELAY_SECONDS", "2"))
            ),
            kidde_user_agent=os.getenv(
                "KIDDE_USER_AGENT",
                "KiddeIntelligenceHub/0.1 (public product research; conservative requests)",
            ),
            kidde_use_playwright=_as_bool(os.getenv("KIDDE_USE_PLAYWRIGHT", "false")),
            allow_azure_sql_writes=_as_bool(os.getenv("ALLOW_AZURE_SQL_WRITES", "false")),
        )


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}
