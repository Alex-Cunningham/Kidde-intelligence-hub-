#!/usr/bin/env python3
"""Validate Power BI JSON definitions against a local cache of official Microsoft schemas.

Requires jsonschema>=4,<5. Does not validate TMDL, Power Query, DAX execution, or rendering.
Schema cache paths mirror https://developer.microsoft.com/json-schemas/.
"""
from pathlib import Path
from importlib.metadata import version
import argparse,json,hashlib
from jsonschema import validators
from referencing import Registry,Resource
p=argparse.ArgumentParser();p.add_argument('project',type=Path);p.add_argument('--output',type=Path,required=True);p.add_argument('--schema-cache',type=Path,required=True);a=p.parse_args()
cache=a.schema_cache;seen={};file_hashes={}
def retrieve(uri):
 prefix='https://developer.microsoft.com/json-schemas/'
 prefix2='https://raw.githubusercontent.com/microsoft/json-schemas/main/'
 if uri.startswith(prefix):rel=uri[len(prefix):]
 elif uri.startswith(prefix2):rel=uri[len(prefix2):]
 else:raise ValueError('Unexpected schema URL '+uri)
 path=cache/rel;raw=path.read_bytes();seen[uri]=hashlib.sha256(raw).hexdigest();return Resource.from_contents(json.loads(raw))
registry=Registry(retrieve=retrieve)
errors=[];checked=[]
for f in sorted(a.project.rglob('*')):
 if f.suffix not in {'.json','.pbip','.pbir','.pbism'}:continue
 obj=json.loads(f.read_text());uri=obj.get('$schema')
 if not uri:continue
 schema=retrieve(uri).contents
 cls=validators.validator_for(schema);cls.check_schema(schema)
 validator=cls(schema,registry=registry)
 for e in validator.iter_errors(obj):errors.append({'file':str(f.relative_to(a.project)),'path':list(e.absolute_path),'message':e.message})
 checked.append(str(f.relative_to(a.project)));file_hashes[str(f.relative_to(a.project))]=hashlib.sha256(f.read_bytes()).hexdigest()
r={'validator':'jsonschema '+version('jsonschema'),'project':str(a.project),'validated_files':checked,'validated_count':len(checked),'validated_files_sha256':file_hashes,'schemas_sha256':seen,'errors':errors,'error_count':len(errors),'power_bi_runtime_executed':False}
a.output.write_text(json.dumps(r,indent=2)+'\n');print(json.dumps({'validated_count':len(checked),'error_count':len(errors),'errors':errors[:4]}))

if errors:raise SystemExit(1)
