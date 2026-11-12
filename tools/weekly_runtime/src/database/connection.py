from __future__ import annotations

import struct
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable, Protocol

import pyodbc

from config.settings import Settings


SQL_COPT_SS_ACCESS_TOKEN = 1256
AZURE_SQL_SCOPE = "https://database.windows.net/.default"
MAX_CONNECTION_ATTEMPTS = 2
HYT00_RETRY_DELAY_SECONDS = 1.0


class TokenCredential(Protocol):
    def get_token(self, *scopes: str, **kwargs: Any) -> Any: ...


class AzureSqlConnectionFactory:
    def __init__(
        self,
        settings: Settings,
        credential_factory: Callable[[], TokenCredential] | None = None,
    ) -> None:
        self.settings = settings
        self.credential_factory = credential_factory or _default_credential_factory

    def connection_string(self) -> str:
        settings = self.settings
        if not settings.azure_sql_server or not settings.azure_sql_database:
            raise ValueError("AZURE_SQL_SERVER and AZURE_SQL_DATABASE are required for database access")
        if not settings.azure_sql_encrypt:
            raise ValueError("Azure SQL token connections require AZURE_SQL_ENCRYPT=true")
        if settings.azure_sql_trust_server_certificate:
            raise ValueError("Azure SQL token connections require AZURE_SQL_TRUST_SERVER_CERTIFICATE=false")
        timeout_seconds = self.effective_connection_timeout_seconds
        server = settings.azure_sql_server
        if not server:
            raise ValueError("AZURE_SQL_SERVER is required for database access")
        if timeout_seconds < 1 or timeout_seconds > 300:
            raise ValueError("AZURE_SQL_CONNECTION_TIMEOUT_SECONDS must be between 1 and 300")
        if not server.casefold().startswith("tcp:"):
            server = f"tcp:{server}"
        return ";".join(
            (
                f"DRIVER={{{settings.azure_sql_driver}}}",
                f"SERVER={server}",
                f"DATABASE={settings.azure_sql_database}",
                "Encrypt=yes",
                "TrustServerCertificate=no",
                f"Connection Timeout={timeout_seconds}",
            )
        )

    @property
    def effective_connection_timeout_seconds(self) -> int:
        """Validated timeout passed to pyodbc through the connection string."""
        return int(getattr(self.settings, "azure_sql_connection_timeout_seconds", 120))

    @contextmanager
    def connect(self) -> Iterator[pyodbc.Connection]:
        credential = self.credential_factory()
        try:
            token = credential.get_token(AZURE_SQL_SCOPE).token
        finally:
            close = getattr(credential, "close", None)
            if callable(close):
                close()
        token_struct = pack_access_token(token)
        connection_string = self.connection_string()
        connection = None
        for attempt in range(1, MAX_CONNECTION_ATTEMPTS + 1):
            try:
                connection = pyodbc.connect(
                    connection_string,
                    attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct},
                    autocommit=False,
                )
                break
            except pyodbc.Error as exc:
                if attempt == MAX_CONNECTION_ATTEMPTS or not _is_hyt00_login_timeout(exc):
                    raise
                time.sleep(HYT00_RETRY_DELAY_SECONDS)
        assert connection is not None
        try:
            yield connection
        finally:
            connection.close()


def pack_access_token(token: str) -> bytes:
    """Build the ODBC ACCESSTOKEN structure without logging or storing the token."""
    token_bytes = token.encode("utf-16-le")
    return struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)


def _is_hyt00_login_timeout(error: BaseException) -> bool:
    """Allow only the ODBC login-timeout HYT00 condition to be retried."""
    args = getattr(error, "args", ())
    sqlstate = any(str(value).strip().upper() == "HYT00" for value in args)
    message = " ".join(str(value) for value in args).casefold()
    return sqlstate and ("sqldriverconnect" in message or "login timeout" in message)


def _default_credential_factory() -> TokenCredential:
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:
        raise RuntimeError(
            "azure-identity is required for Microsoft Entra token authentication; install requirements.txt"
        ) from exc
    return DefaultAzureCredential()
