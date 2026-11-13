"""Bounded publication protocol; endpoint credentials never enter logs or files.

The server must implement read/publish and return its stored envelope on read.
A successful HTTP status alone never establishes delivery. No redirects/retries.
"""
import http.client
import json
from urllib.parse import urlsplit
from pipeline import canonical


class HttpDestination:
    def __init__(self, endpoint, allowed_hosts, *, transport=None):
        parsed = urlsplit(endpoint)
        if (parsed.scheme != 'https' or parsed.hostname not in allowed_hosts or
                parsed.username or parsed.password or parsed.fragment or
                parsed.port not in (None, 443)):
            raise ValueError('UNAPPROVED_PUBLICATION_ENDPOINT')
        self._endpoint = parsed
        self._transport = transport

    def _call(self, body):
        raw = canonical(body).encode()
        if self._transport:
            status, response = self._transport(raw)
        else:
            conn = http.client.HTTPSConnection(self._endpoint.hostname, timeout=60)
            path = self._endpoint.path + ('?' + self._endpoint.query if self._endpoint.query else '')
            try:
                conn.request('POST', path, body=raw,
                             headers={'Content-Type': 'application/json', 'Accept': 'application/json'})
                result = conn.getresponse()
                status, response = result.status, result.read(64 * 1024 * 1024 + 1)
            except Exception:
                raise RuntimeError('PUBLICATION_TRANSPORT_OUTCOME_REQUIRES_RECONCILIATION') from None
            finally:
                conn.close()
        if status != 200 or len(response) > 64 * 1024 * 1024:
            raise ValueError('PUBLICATION_RESPONSE_REJECTED')
        try:
            return json.loads(response)
        except (ValueError, UnicodeError):
            raise ValueError('PUBLICATION_RESPONSE_SCHEMA_INVALID') from None

    def verify(self, envelope):
        stored = self._call({'action': 'read', 'release': envelope['release']})
        if not isinstance(stored, dict):
            raise ValueError('PUBLICATION_RESPONSE_SCHEMA_INVALID')
        if stored.get('status') == 'not_found':
            return False
        return canonical(stored.get('envelope')) == canonical(envelope)

    def put(self, envelope, *, idempotency_key):
        if idempotency_key != envelope['release']:
            raise ValueError('IDEMPOTENCY_KEY_CONFLICT')
        result = self._call({'action': 'publish', 'idempotency_key': idempotency_key,
                             'envelope': envelope})
        if result.get('release') != envelope['release']:
            raise ValueError('PUBLICATION_RECEIPT_MISMATCH')
