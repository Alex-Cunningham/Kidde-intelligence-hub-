from __future__ import annotations

import struct
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import Mock, patch

from scripts.test_database_connection import main as connectivity_main
from src.database.connection import (
    AZURE_SQL_SCOPE,
    SQL_COPT_SS_ACCESS_TOKEN,
    AzureSqlConnectionFactory,
    pack_access_token,
)


def _settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "azure_sql_server": "example.database.windows.net,1433",
        "azure_sql_database": "hub",
        "azure_sql_driver": "ODBC Driver 18 for SQL Server",
        "azure_sql_encrypt": True,
        "azure_sql_trust_server_certificate": False,
    }
    values.update(overrides)
    return SimpleNamespace(**values)


class _Credential:
    def __init__(self, token: str = "abc.def") -> None:
        self.token = token
        self.scopes: tuple[str, ...] | None = None
        self.closed = False

    def get_token(self, *scopes: str) -> SimpleNamespace:
        self.scopes = scopes
        return SimpleNamespace(token=self.token)

    def close(self) -> None:
        self.closed = True


class AzureSqlConnectionTests(unittest.TestCase):
    def test_connection_string_omits_driver_authentication_and_preserves_tls(self) -> None:
        value = AzureSqlConnectionFactory(_settings()).connection_string()
        self.assertNotIn("Authentication=", value)
        self.assertNotIn("UID=", value)
        self.assertNotIn("PWD=", value)
        self.assertIn("Encrypt=yes", value)
        self.assertIn("TrustServerCertificate=no", value)

    def test_access_token_is_utf16le_with_four_byte_length_prefix(self) -> None:
        token = "abc.def"
        encoded = token.encode("utf-16-le")
        self.assertEqual(pack_access_token(token), struct.pack("<I", len(encoded)) + encoded)

    def test_connect_passes_cli_compatible_scope_and_odbc_token_attribute(self) -> None:
        credential = _Credential()
        connection = Mock()
        with patch("src.database.connection.pyodbc.connect", return_value=connection) as connect:
            with AzureSqlConnectionFactory(
                _settings(), credential_factory=lambda: credential
            ).connect() as actual:
                self.assertIs(actual, connection)
        self.assertEqual(credential.scopes, (AZURE_SQL_SCOPE,))
        self.assertTrue(credential.closed)
        kwargs = connect.call_args.kwargs
        self.assertEqual(
            kwargs["attrs_before"],
            {SQL_COPT_SS_ACCESS_TOKEN: pack_access_token(credential.token)},
        )
        self.assertFalse(kwargs["autocommit"])
        connection.close.assert_called_once_with()

    def test_insecure_tls_settings_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            AzureSqlConnectionFactory(_settings(azure_sql_encrypt=False)).connection_string()
        with self.assertRaises(ValueError):
            AzureSqlConnectionFactory(
                _settings(azure_sql_trust_server_certificate=True)
            ).connection_string()

    def test_connectivity_script_executes_only_database_name_query(self) -> None:
        cursor = Mock()
        cursor.execute.return_value.fetchone.return_value = ("hub",)
        connection = Mock()
        connection.cursor.return_value = cursor
        context = Mock()
        context.__enter__ = Mock(return_value=connection)
        context.__exit__ = Mock(return_value=False)
        factory = Mock()
        factory.connect.return_value = context

        with (
            patch("scripts.test_database_connection.Settings.from_env", return_value=_settings()),
            patch("scripts.test_database_connection.AzureSqlConnectionFactory", return_value=factory),
            redirect_stdout(StringIO()) as output,
        ):
            result = connectivity_main([])

        self.assertEqual(result, 0)
        cursor.execute.assert_called_once_with("SELECT DB_NAME()")
        self.assertIn("Connected database: hub", output.getvalue())


if __name__ == "__main__":
    unittest.main()
