"""Fixed-file Graph publisher using a caller-supplied short-lived token.

No interactive browser credentials or client secrets. A selected-resource app
must be provisioned separately. Byte readback and the parent/ETag protect the
existing accepted source. No automatic mutation retries or arbitrary paths.
"""
import http.client
import json
import re
from urllib.parse import urlsplit, quote
from pipeline import canonical, metrics, sha

MAX_BYTES = 64 * 1024 * 1024


class GraphSource:
    def __init__(self, drive_id, item_id, token, *, expected_parent,
                 download_host='truepointagency.sharepoint.com', transport=None,
                 conditional_replace_verified=False):
        if any(not isinstance(v,str) or not re.fullmatch(r'[A-Za-z0-9_!-]+',v)
               for v in (drive_id,item_id)):
            raise ValueError('PINNED_DRIVE_AND_FILE_IDS_REQUIRED')
        if download_host != 'truepointagency.sharepoint.com' or not token or not expected_parent:
            raise ValueError('APPROVED_SOURCE_AND_PARENT_REQUIRED')
        self._url = 'https://graph.microsoft.com/v1.0/drives/'+quote(drive_id)+'/items/'+quote(item_id)
        self._token, self._parent, self._download_host = token, expected_parent, download_host
        self._transport = transport
        self._conditional_replace_verified = conditional_replace_verified

    def _request(self, method, url, body=None, extra=None):
        u=urlsplit(url)
        if u.scheme!='https' or u.hostname not in ('graph.microsoft.com',self._download_host) or u.port not in (None,443) or u.username or u.password:
            raise ValueError('UNAPPROVED_GRAPH_DOWNLOAD_HOST')
        headers={'Accept':'application/json',**(extra or {})}
        if u.hostname=='graph.microsoft.com':headers['Authorization']='Bearer '+self._token
        if self._transport:return self._transport(method,url,headers,body)
        conn=http.client.HTTPSConnection(u.hostname,timeout=60)
        try:
            conn.request(method,u.path+('?' + u.query if u.query else ''),body=body,headers=headers)
            r=conn.getresponse();raw=r.read(MAX_BYTES+1)
            if len(raw)>MAX_BYTES:raise ValueError('GRAPH_RESPONSE_TOO_LARGE')
            return r.status,{k.lower():v for k,v in r.getheaders()},raw
        except Exception:
            raise RuntimeError('GRAPH_OUTCOME_REQUIRES_RECONCILIATION') from None
        finally:conn.close()

    def _read(self):
        status,_,raw=self._request('GET',self._url+'?$select=id,name,eTag')
        if status!=200:raise ValueError('GRAPH_METADATA_ACCESS_FAILED')
        info=json.loads(raw)
        if info.get('name')!='accepted-model-data.json' or not info.get('eTag'):
            raise ValueError('PINNED_SOURCE_FILE_METADATA_MISMATCH')
        status,headers,raw=self._request('GET',self._url+'/content')
        if status==302:
            location=headers.get('location','')
            parsed=urlsplit(location)
            if parsed.hostname!=self._download_host:
                raise ValueError('UNAPPROVED_GRAPH_DOWNLOAD_HOST')
            status,_,raw=self._request('GET',location)
        if status!=200:raise ValueError('GRAPH_SOURCE_READ_FAILED')
        value=json.loads(raw)
        if (value.get('schema_version')!=1 or not isinstance(value.get('rows'),list) or
                value.get('expected_rows')!=len(value['rows']) or
                value.get('sha256')!=sha(canonical(value['rows']).encode()) or
                value.get('metrics')!=metrics(value['rows'])):
            raise ValueError('STORED_SOURCE_SEAL_MISMATCH')
        return value,info['eTag']

    def verify(self,envelope):
        value,_=self._read()
        return canonical(value)==canonical(envelope)

    def put(self,envelope,*,idempotency_key):
        # PUT /content documentation does not guarantee If-Match semantics.
        # Prove rejection of an obsolete ETag on the approved tenant first.
        if self._conditional_replace_verified is not True:
            raise ValueError('CONDITIONAL_REPLACE_NOT_LIVE_VERIFIED')
        if idempotency_key!=envelope['release']:
            raise ValueError('IDEMPOTENCY_KEY_CONFLICT')
        existing,etag=self._read()
        if existing['release']==envelope['release']:
            if canonical(existing)!=canonical(envelope):raise ValueError('RELEASE_CONTENT_CONFLICT')
            return
        if existing['release']!=self._parent:raise ValueError('SHAREPOINT_STALE_PARENT')
        original=existing['rows'];incoming=envelope['rows']
        if (len(incoming)<len(original) or
                canonical(incoming[:len(original)])!=canonical(original)):
            raise ValueError('ACCEPTED_PREFIX_CHANGED')
        if any(r.get('Retailer')=='Amazon' for r in incoming[len(original):]):
            raise ValueError('AMAZON_PAUSED_BY_USER_NO_PUBLICATION')
        if (envelope.get('schema_version')!=1 or
                envelope.get('expected_rows')!=len(envelope['rows']) or
                envelope.get('sha256')!=sha(canonical(envelope['rows']).encode()) or
                envelope.get('metrics')!=metrics(envelope['rows'])):
            raise ValueError('OUTGOING_SOURCE_SEAL_MISMATCH')
        raw=canonical(envelope).encode()
        if len(raw)>MAX_BYTES:raise ValueError('SOURCE_EXCEEDS_VERIFIED_UPLOAD_LIMIT')
        status,_,_=self._request('PUT',self._url+'/content',raw,
            {'Content-Type':'application/json','If-Match':etag})
        if status not in (200,201):raise ValueError('GRAPH_UPLOAD_NOT_ACCEPTED_NO_RETRY')
