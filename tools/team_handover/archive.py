"""Create and restore sealed data archives. No network or service writes."""
import argparse,hashlib,json,os,re,shutil,stat,tempfile,zipfile
from pathlib import Path,PurePosixPath

BLOCKED_DIRS={'.git','.secrets','node_modules','.venv','venv','__pycache__','.wrangler','.sites-runtime','runtime','repository','repo'}
BLOCKED_NAMES={'.env','.dev.vars','auth.json','support.json','cookies.json','storage-state.json','.DS_Store'}
# Values, not documentation of field names. Keep originals local if a credential-like value is detected.
SECRET=re.compile(rb'(?i)(?:["\'](?:api[_-]?key|access_token|refresh_token|client_secret|siteToken|cookie)["\']\s*[:=]\s*["\'][^"\'\r\n]{24,}["\']|Bearer\s+[A-Za-z0-9_.-]{32,})')

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()

def safe_name(value):
 p=PurePosixPath(value)
 if not value or p.is_absolute() or '..' in p.parts or '\\' in value or ':' in value:raise ValueError('Unsafe archive member')
 return p

def bundle(spec,output):
 output=Path(output)
 if output.exists():raise FileExistsError(output)
 output.parent.mkdir(parents=True,exist_ok=True)
 records=[];excluded=[];seen=set()
 with zipfile.ZipFile(output,'x',zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
  for source in spec['roots']:
   alias=source['alias'];safe_name(alias)
   root=Path(source['path']).resolve()
   if root.is_dir():
    paths=[]
    for parent,dirs,files in os.walk(root):
     dirs[:]=sorted(x for x in dirs if x not in BLOCKED_DIRS and not x.startswith('.env'))
     paths.extend(Path(parent)/x for x in sorted(files))
   else:paths=[root]
   for path in paths:
    rel=path.relative_to(root) if root.is_dir() else Path(path.name)
    name=str(PurePosixPath('payload',alias,*rel.parts));safe_name(name)
    if name in seen:raise ValueError('Duplicate archive member')
    seen.add(name)
    if any(str(rel)==v or str(rel).startswith(v+'/') for v in source.get('exclude_prefixes',[])):
     excluded.append({'path':name,'reason':'CANONICAL_SNAPSHOT_OR_EXCLUDED_SCOPE'});continue
    if path.is_symlink() or path.name in BLOCKED_NAMES or path.name.startswith('.env') or path.name.endswith(('-wal','-shm','.lock','.pyc')):
     excluded.append({'path':name,'reason':'SECRET_RUNTIME_OR_TRANSIENT_PATH'});continue
    before=path.stat();hit=False;tail=b''
    # A read-only scan; never redact a source record or change its original hash.
    with path.open('rb') as f:
     for block in iter(lambda:f.read(1024*1024),b''):
      if SECRET.search(tail+block):hit=True;break
      tail=block[-8192:]
    if hit:
     excluded.append({'path':name,'reason':'CREDENTIAL_LIKE_VALUE_RETAINED_LOCALLY','sha256':sha(path)});continue
    h=hashlib.sha256();size=0
    with path.open('rb') as f,z.open(name,'w',force_zip64=True) as target:
     for block in iter(lambda:f.read(1024*1024),b''):
      target.write(block);h.update(block);size+=len(block)
    after=path.stat()
    if (before.st_mtime_ns,before.st_size)!=(after.st_mtime_ns,after.st_size):raise ValueError('Source changed during backup: '+name)
    records.append({'path':name,'bytes':size,'sha256':h.hexdigest()})
  manifest={'schema_version':1,'kind':spec.get('kind','evidence_archive'),'files':records,'excluded':excluded,'collection_started':False,'automatic_restore_or_publish':False}
  z.writestr('manifest.json',json.dumps(manifest,indent=2)+'\n')
 return {'file':output.name,'bytes':output.stat().st_size,'sha256':sha(output),'files':len(records),'excluded':len(excluded),'credential_holds':sum(x['reason']=='CREDENTIAL_LIKE_VALUE_RETAINED_LOCALLY' for x in excluded),'raw_bytes':sum(x['bytes'] for x in records)}

def verify(archive,expected,extract=None):
 if sha(archive)!=expected:raise ValueError('Archive SHA-256 mismatch')
 dest=Path(extract).resolve() if extract else None
 if dest and dest.exists():raise FileExistsError(dest)
 with zipfile.ZipFile(archive) as z:
  names=z.namelist()
  if len(names)!=len(set(names)):raise ValueError('Duplicate archive member')
  for info in z.infolist():
   safe_name(info.filename)
   if stat.S_ISLNK(info.external_attr>>16):raise ValueError('Archive symlink rejected')
  manifest=json.loads(z.read('manifest.json'))
  expected_names={'manifest.json'}|{x['path'] for x in manifest['files']}
  if set(names)!=expected_names:raise ValueError('Manifest member mismatch')
  if sum(x['bytes'] for x in manifest['files'])>128*1024**3:raise ValueError('Archive exceeds restore size limit')
  for item in manifest['files']:
   h=hashlib.sha256();size=0
   with z.open(item['path']) as f:
    for block in iter(lambda:f.read(1024*1024),b''):h.update(block);size+=len(block)
   if size!=item['bytes'] or h.hexdigest()!=item['sha256']:raise ValueError('Payload seal mismatch: '+item['path'])
  if dest:
   dest.parent.mkdir(parents=True,exist_ok=True)
   with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.restore-') as tmp:
    stage=Path(tmp)/'content';stage.mkdir()
    for item in manifest['files']:
     p=stage.joinpath(*safe_name(item['path']).parts);p.parent.mkdir(parents=True,exist_ok=True)
     with z.open(item['path']) as src,p.open('xb') as out:shutil.copyfileobj(src,out)
    os.replace(stage,dest)
 return {'verified_files':len(manifest['files']),'excluded':len(manifest['excluded']),'extracted':bool(dest)}

def main():
 p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
 b=sub.add_parser('bundle');b.add_argument('--spec',type=Path,required=True);b.add_argument('--output',type=Path,required=True)
 v=sub.add_parser('verify');v.add_argument('--archive',type=Path,required=True);v.add_argument('--sha256',required=True);v.add_argument('--extract',type=Path)
 a=p.parse_args();result=bundle(json.loads(a.spec.read_text()),a.output) if a.command=='bundle' else verify(a.archive,a.sha256,a.extract)
 print(json.dumps(result))
if __name__=='__main__':main()
