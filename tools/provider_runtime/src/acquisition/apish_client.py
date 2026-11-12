"""Bounded, explicit Apish evaluation. Never registers or ingests queue jobs."""
from __future__ import annotations
import fcntl
import hashlib
import http.client
import json
import math
import os
from pathlib import Path
import re
import time
from .credentials import load_credential
from urllib.parse import urlencode
from .apish_probe import audit_payload
from .provider_probe import _private_write

HOST = 'api.api.sh'
MAX_BYTES = 10 * 1024 * 1024


class EvaluationError(RuntimeError):
    """Safe error code only: transport exception text must never escape."""


def _request(parameters, timeout, max_bytes):
    connection = http.client.HTTPSConnection(HOST, timeout=timeout)
    deadline = time.monotonic() + timeout
    try:
        query={k:v for k,v in parameters.items() if k!='api_key'}
        connection.request('GET', '/lowes/v1/reviews?' + urlencode(query),
                           headers={'Accept':'application/json','x-api-key':parameters['api_key']})
        response = connection.getresponse()
        chunks = []; size = 0
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0: raise EvaluationError('RESPONSE_TIMEOUT')
            if connection.sock is not None: connection.sock.settimeout(remaining)
            chunk = response.read1(min(65536, max_bytes + 1 - size))
            if not chunk: break
            chunks.append(chunk); size += len(chunk)
            if size > max_bytes: raise EvaluationError('RESPONSE_TOO_LARGE')
        return response.status, dict(response.getheaders()), b''.join(chunks)
    finally:
        connection.close()


class ApishEvaluation:
    """One explicitly authorized evaluation session, at most ten HTTP requests.

    No redirects/retries, challenge solving, retailer requests, or ingestion.
    transport is a testing seam; production callers should leave it unset.
    Every attempt spends the session budget, including failures.
    """
    def __init__(self, *, credential_env, output_dir, evaluation_authorized=False,
                 request_budget=1, timeout=30, max_bytes=MAX_BYTES, transport=None, resume=False, campaign_authorization=None):
        if evaluation_authorized is not True: raise EvaluationError('EVALUATION_AUTHORIZATION_REQUIRED')
        if not isinstance(credential_env,str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',credential_env):
            raise EvaluationError('INVALID_CREDENTIAL_ENV_REFERENCE')
        if type(request_budget) is not int or not 1 <= request_budget <= (1000 if campaign_authorization else 10): raise EvaluationError('INVALID_REQUEST_BUDGET')
        self._campaign_auth=campaign_authorization
        if campaign_authorization is not None:
            from .campaign import validate_client_authorization
            validate_client_authorization(campaign_authorization,credential_env,output_dir,request_budget,'apish')
        if type(timeout) not in (int,float) or not math.isfinite(timeout) or not 0 < timeout <= 60: raise EvaluationError('INVALID_TIMEOUT')
        if type(max_bytes) is not int or not 1 <= max_bytes <= MAX_BYTES: raise EvaluationError('INVALID_RESPONSE_BOUND')
        secret = load_credential(credential_env)
        if not secret or secret.lower() == 'demo' or any(ord(c)<33 or ord(c)>126 for c in secret):
            raise EvaluationError('AUTHENTICATED_CREDENTIAL_UNAVAILABLE')
        self._secret = secret
        self._transport = transport or _request
        self._budget = request_budget; self._attempts = 0; self._blocked = False
        self._timeout = timeout; self._max_bytes = max_bytes; self._seen = {}; self._requested = set(); self._listing_holds = set()
        self._out = Path(output_dir)
        self._credential_env = credential_env
        if not resume:
            self._out.mkdir(mode=0o700, parents=True, exist_ok=False)
            self._inflight = False
            self._save()
        elif not self._out.is_dir():
            raise EvaluationError('EVALUATION_SESSION_NOT_FOUND')
        with self._lock():
            self._load()

    def _lock(self):
        class Lock:
            def __enter__(inner):
                inner.fd = os.open(self._out/'session.lock',os.O_CREAT|os.O_RDWR,0o600)
                fcntl.flock(inner.fd,fcntl.LOCK_EX)
            def __exit__(inner,*args):
                fcntl.flock(inner.fd,fcntl.LOCK_UN);os.close(inner.fd)
        return Lock()

    def _save(self):
        state = {'provider':'apish','version':1,'request_budget':self._budget,'credential_env':self._credential_env,
                 'attempts':self._attempts,'blocked':self._blocked,'inflight':self._inflight,
                 'listing_holds':sorted(self._listing_holds),
                 'requested':[list(x) for x in sorted(self._requested)],
                 'seen':[{'product_id':k[0],'sort_by':k[1],'pages':[sorted(x) for x in v]} for k,v in self._seen.items()]}
        temporary=self._out/'session.next'
        fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
        with os.fdopen(fd,'w') as handle:
            json.dump(state,handle);handle.flush();os.fsync(handle.fileno())
        os.replace(temporary,self._out/'session.json')
        fd=os.open(self._out,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)

    def _load(self):
        try:
            state=json.loads((self._out/'session.json').read_bytes())
            if state.get('provider')!='apish' or state['version']!=1 or state['request_budget']!=self._budget or state['credential_env']!=self._credential_env:
                raise ValueError()
            if type(state['attempts']) is not int or not 0<=state['attempts']<=self._budget:raise ValueError()
            self._attempts=state['attempts'];self._inflight=state['inflight']
            self._blocked=state['blocked'] or self._inflight
            self._listing_holds=set(state.get('listing_holds',[]))
            self._requested={tuple(x) for x in state['requested']}
            self._seen={(x['product_id'],x['sort_by']):[frozenset(v) for v in x['pages']] for x in state['seen']}
        except Exception:
            raise EvaluationError('INVALID_OR_CHANGED_EVALUATION_SESSION') from None

    def page(self, *, product_id, page=1, sort_by='newest'):
        with self._lock():
            self._load()
            return self._page(product_id=product_id,page=page,sort_by=sort_by)

    def _page(self, *, product_id, page=1, sort_by='newest'):
        if self._campaign_auth is not None:
            from .campaign import validate_client_authorization
            validate_client_authorization(self._campaign_auth,self._credential_env,self._out,self._budget,'apish',request={'product_id':product_id,'page':page,'sort_by':sort_by})
        # Validate explicit request against the documented offline contract before HTTP.
        audit_payload({}, product_id=product_id, page=page, sort_by=sort_by)
        if self._blocked: raise EvaluationError('SESSION_STOPPED_AFTER_PROVIDER_FAILURE')
        if product_id in self._listing_holds: raise EvaluationError('LISTING_HELD_AFTER_VALIDATION_FAILURE')
        if self._attempts >= self._budget: raise EvaluationError('REQUEST_BUDGET_EXHAUSTED')
        key = (product_id, sort_by, page)
        if key in self._requested: raise EvaluationError('PAGE_ALREADY_REQUESTED')
        self._requested.add(key); self._attempts += 1
        self._inflight = True
        self._save()  # Durable dispatch intent before any network activity.
        parameters = {'api_key':self._secret,'id':product_id,'sort':sort_by,'page':str(page)}
        try:
            status, headers, raw = self._transport(parameters,self._timeout,self._max_bytes)
        except Exception:
            self._blocked = True
            raise EvaluationError('TRANSPORT_FAILED_SESSION_STOPPED') from None
        if type(status) is not int or not isinstance(headers,dict) or not isinstance(raw,bytes) or len(raw)>self._max_bytes:
            self._blocked = True
            raise EvaluationError('INVALID_OR_OVERSIZED_TRANSPORT_RESPONSE')
        try: payload = json.loads(raw)
        except (ValueError,UnicodeError,RecursionError): payload = None
        # Exact evidence must not become a credential store. Reject instead of
        # silently sanitizing bytes and claiming original transport fidelity.
        decoded = json.dumps(payload,ensure_ascii=False) if payload is not None else ''
        if self._secret.encode() in raw or self._secret in decoded:
            self._blocked = True
            raise EvaluationError('CREDENTIAL_ECHO_RESPONSE_NOT_PERSISTED')
        name = f'response-{self._attempts:02d}.json'
        _private_write(self._out/name,raw)
        report = audit_payload(payload,product_id=product_id,page=page,sort_by=sort_by,http_status=status)
        report['evidence'] = {'file':name,'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'original_http_bytes_captured':True}
        report['network_requests'] = 1
        report['requests_used'] = self._attempts
        report['request_budget'] = self._budget
        report['automatic_retries'] = 0
        if 300 <= status < 400: report['errors'].append('REDIRECT_PROHIBITED')
        if status == 429:
            report['errors'].append('RATE_LIMITED_STOPPED_NO_RETRY')
            # Never echo arbitrary header text (which may contain secrets).
            value = next((v for k,v in headers.items() if str(k).lower()=='retry-after'),None)
            report['retry_after_present'] = value is not None
            report['retry_after_seconds'] = int(value) if isinstance(value,str) and re.fullmatch(r'[0-9]{1,9}',value) else None
        if report['demo'] is True: report['errors'].append('AUTHENTICATED_EVALUATION_REJECTS_DEMO')
        if isinstance(payload,dict) and isinstance(payload.get('reviews'),list):
            ids = frozenset(r['id'] for r in payload['reviews'] if isinstance(r,dict) and isinstance(r.get('id'),str))
            prior = self._seen.setdefault((product_id,sort_by),[])
            if ids and any(ids == previous for previous in prior): report['errors'].append('REPEATED_PAGE_REVIEW_IDS')
            prior.append(ids)
        report['schema_usable_for_evaluation'] = report.get('schema_usable_for_evaluation',False) and not report['errors']
        from .failures import classify_failure
        failure=classify_failure(report)
        invalid=bool(report['errors']) or not report['schema_usable_for_evaluation']
        # Standalone sessions retain their original stop-on-any-failure contract.
        listing_only=invalid and self._campaign_auth is not None and failure['scope']=='listing'
        if listing_only:self._listing_holds.add(product_id)
        self._blocked = invalid and not listing_only
        report['failure_classification']=failure
        report['session_stopped'] = invalid
        _private_write(self._out/f'evaluation-{self._attempts:02d}.json',(json.dumps(report,indent=2)+'\n').encode())
        self._inflight = False
        self._save()
        return report
