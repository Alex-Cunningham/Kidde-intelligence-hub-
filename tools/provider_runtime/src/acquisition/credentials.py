"""Read provider credentials from process environment or a fixed macOS Keychain.

No provisioning, mutation, logging, file storage or provider request is performed
here. Callers explicitly choose the credential reference. A Keychain entry must
be provisioned separately with user authorization. Unattended recovery still
requires an available/unlocked Keychain; unavailable entries fail closed.
"""
from __future__ import annotations
import os
import re
import subprocess
import sys

KEYCHAIN_SERVICE = 'com.truepoint.kidde.acquisition'
KEYCHAIN_TIMEOUT_SECONDS = 5
MAX_SECRET_BYTES = 16 * 1024


def load_credential(credential_env: str, *, allow_keychain: bool = True) -> str | None:
    """Return a secret in memory only, or None when no usable source is available.

    Environment presence takes precedence, including an empty value. This lets
    an operator explicitly suppress a saved credential without changing it.
    Errors from security/Keychain are deliberately not exposed: they may include
    private metadata, output or a secret. Existing provider clients validate the
    returned value and report their fixed credential-unavailable error code.
    """
    if not isinstance(credential_env,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',credential_env):
        raise ValueError('INVALID_CREDENTIAL_ENV_REFERENCE')
    if credential_env in os.environ:
        return os.environ[credential_env]
    if not allow_keychain or sys.platform != 'darwin':
        return None
    try:
        result = subprocess.run(
            ['/usr/bin/security','find-generic-password','-s',KEYCHAIN_SERVICE,'-a',credential_env,'-w'],
            stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
            timeout=KEYCHAIN_TIMEOUT_SECONDS,check=False,
        )
        if result.returncode != 0 or not isinstance(result.stdout,bytes) or len(result.stdout)>MAX_SECRET_BYTES:
            return None
        # security appends one line terminator. Do not strip any other bytes;
        # malformed/whitespace-containing API keys are rejected by the clients.
        raw=result.stdout[:-1] if result.stdout.endswith(b'\n') else result.stdout
        secret=raw.decode('utf-8')
        return secret or None
    except (OSError,subprocess.SubprocessError,UnicodeError):
        return None
