from __future__ import annotations

import struct
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Callable, Protocol

import pyodbc

from config.settings import Settings


SQL_COPT_SS_ACCESS_TOKEN = 1256
AZURE_SQL_SCOPE = "https://database.windows.net/.default"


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
        server = settings.azure_sql_server
        if not server.casefold().startswith("tcp:"):
            server = f"tcp:{server}"
        return ";".join(
            (
                f"DRIVER={{{settings.azure_sql_driver}}}",
                f"SERVER={server}",
                f"DATABASE={settings.azure_sql_database}",
                "Encrypt=yes",
                "TrustServerCertificate=no",
                "Connection Timeout=30",
            )
        )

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
        connection = pyodbc.connect(
            self.connection_string(),
            attrs_before={SQL_COPT_SS_ACCESS_TOKEN: token_struct},
            autocommit=False,
        )
        try:
            yield connection
        finally:
            connection.close()


def pack_access_token(token: str) -> bytes:
    """Build the ODBC ACCESSTOKEN structure without logging or storing the token."""
    token_bytes = token.encode("utf-16-le")
    return struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)


def _default_credential_factory() -> TokenCredential:
    try:
        from azure.identity import DefaultAzureCredential
    except ImportError as exc:
        raise RuntimeError(
            "azure-identity is required for Microsoft Entra token authentication; install requirements.txt"
        ) from exc
    return DefaultAzureCredential()
