from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import pyodbc

from config.settings import Settings


_ALLOWED_ENTRA_AUTHENTICATION = {
    "ActiveDirectoryInteractive",
    "ActiveDirectoryDefault",
    "ActiveDirectoryMsi",
    "ActiveDirectoryServicePrincipal",
}


class AzureSqlConnectionFactory:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def connection_string(self) -> str:
        settings = self.settings
        if not settings.azure_sql_server or not settings.azure_sql_database:
            raise ValueError("AZURE_SQL_SERVER and AZURE_SQL_DATABASE are required for database access")
        if settings.azure_sql_authentication not in _ALLOWED_ENTRA_AUTHENTICATION:
            raise ValueError(
                "AZURE_SQL_AUTHENTICATION must be an approved Microsoft Entra authentication mode"
            )
        server = settings.azure_sql_server
        if not server.casefold().startswith("tcp:"):
            server = f"tcp:{server}"
        return ";".join(
            (
                f"DRIVER={{{settings.azure_sql_driver}}}",
                f"SERVER={server}",
                f"DATABASE={settings.azure_sql_database}",
                f"Authentication={settings.azure_sql_authentication}",
                f"Encrypt={'yes' if settings.azure_sql_encrypt else 'no'}",
                f"TrustServerCertificate={'yes' if settings.azure_sql_trust_server_certificate else 'no'}",
                "Connection Timeout=30",
            )
        )

    @contextmanager
    def connect(self) -> Iterator[pyodbc.Connection]:
        connection = pyodbc.connect(self.connection_string(), autocommit=False)
        try:
            yield connection
        finally:
            connection.close()
