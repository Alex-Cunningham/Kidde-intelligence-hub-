"""Read-only SQL catalog, exact counts and portable data fingerprints."""
import argparse,base64,datetime,decimal,hashlib,json,struct,time
from pathlib import Path
import pyodbc
from azure.identity import AzureCliCredential

def safe(v):
 if isinstance(v,(bytes,bytearray,memoryview)):return {'binary_base64':base64.b64encode(bytes(v)).decode()}
 if isinstance(v,decimal.Decimal):return {'decimal':format(v,'f')}
 if isinstance(v,(datetime.datetime,datetime.date,datetime.time)):return {type(v).__name__:v.isoformat()}
 return v

def quoted(v):return '['+v.replace(']',']]')+']'
def read(connection,sql,params=()):
 c=connection.cursor();c.execute(sql,params);cols=[x[0] for x in c.description];return [{k:safe(v) for k,v in zip(cols,row)} for row in c.fetchall()]

def inventory(server,database,output,fingerprints=True):
 if output.exists():raise FileExistsError(output)
 cred=AzureCliCredential()
 try:
  token=cred.get_token('https://database.windows.net/.default').token.encode('utf-16-le')
  connection=pyodbc.connect('DRIVER={ODBC Driver 18 for SQL Server};SERVER=tcp:'+server+';DATABASE='+database+';Encrypt=yes;TrustServerCertificate=no;Connection Timeout=90;ApplicationIntent=ReadOnly',attrs_before={1256:struct.pack('<I',len(token))+token},autocommit=True)
  try:
   connection.timeout=60;connection.cursor().execute('SET TRANSACTION ISOLATION LEVEL SNAPSHOT');connection.autocommit=False
   result={'schema_version':1,'database':database,'server':server,'source_mutation_commands':0,'data_fingerprints_requested':fingerprints,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
   result['identity']=read(connection,"SELECT DB_NAME() database_name,CURRENT_USER database_user,CAST(SERVERPROPERTY('EngineEdition') AS int) engine_edition,SYSUTCDATETIME() observed_utc,(SELECT snapshot_isolation_state_desc FROM sys.databases WHERE name=DB_NAME()) snapshot_isolation")[0]
   result['database_files']=read(connection,"SELECT name,type_desc,size*CAST(8192 AS bigint) allocated_bytes,FILEPROPERTY(name,'SpaceUsed')*CAST(8192 AS bigint) used_bytes FROM sys.database_files")
   result['tables']=read(connection,"SELECT t.object_id,s.name schema_name,t.name table_name,t.temporal_type_desc,t.is_memory_optimized,t.is_external FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id WHERE t.is_ms_shipped=0 ORDER BY s.name,t.name")
   result['columns']=read(connection,"SELECT s.name schema_name,t.name table_name,c.column_id,c.name column_name,ty.name data_type,c.max_length,c.precision,c.scale,c.is_nullable,c.is_identity,c.is_computed,c.collation_name,c.generated_always_type_desc,d.definition default_definition,cc.definition computed_definition FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id JOIN sys.columns c ON c.object_id=t.object_id JOIN sys.types ty ON ty.user_type_id=c.user_type_id LEFT JOIN sys.default_constraints d ON d.object_id=c.default_object_id LEFT JOIN sys.computed_columns cc ON cc.object_id=c.object_id AND cc.column_id=c.column_id WHERE t.is_ms_shipped=0 ORDER BY s.name,t.name,c.column_id")
   result['indexes']=read(connection,"SELECT s.name schema_name,t.name table_name,i.name index_name,i.type_desc,i.is_unique,i.is_primary_key,i.is_unique_constraint,kc.is_system_named constraint_is_system_named,i.filter_definition,ic.key_ordinal,ic.is_descending_key,ic.is_included_column,c.name column_name FROM sys.tables t JOIN sys.schemas s ON s.schema_id=t.schema_id JOIN sys.indexes i ON i.object_id=t.object_id LEFT JOIN sys.key_constraints kc ON kc.parent_object_id=i.object_id AND kc.unique_index_id=i.index_id LEFT JOIN sys.index_columns ic ON ic.object_id=i.object_id AND ic.index_id=i.index_id LEFT JOIN sys.columns c ON c.object_id=ic.object_id AND c.column_id=ic.column_id WHERE t.is_ms_shipped=0 AND i.index_id>0 ORDER BY s.name,t.name,i.name,ic.index_column_id")
   result['foreign_keys']=read(connection,"SELECT OBJECT_SCHEMA_NAME(f.parent_object_id) schema_name,OBJECT_NAME(f.parent_object_id) table_name,f.name constraint_name,f.is_system_named,pc.name column_name,OBJECT_SCHEMA_NAME(f.referenced_object_id) referenced_schema,OBJECT_NAME(f.referenced_object_id) referenced_table,rc.name referenced_column,f.delete_referential_action_desc,f.update_referential_action_desc,f.is_disabled,f.is_not_trusted,fc.constraint_column_id FROM sys.foreign_keys f JOIN sys.foreign_key_columns fc ON fc.constraint_object_id=f.object_id JOIN sys.columns pc ON pc.object_id=fc.parent_object_id AND pc.column_id=fc.parent_column_id JOIN sys.columns rc ON rc.object_id=fc.referenced_object_id AND rc.column_id=fc.referenced_column_id ORDER BY schema_name,table_name,constraint_name,fc.constraint_column_id")
   result['checks']=read(connection,"SELECT OBJECT_SCHEMA_NAME(parent_object_id) schema_name,OBJECT_NAME(parent_object_id) table_name,name,is_system_named,definition,is_disabled,is_not_trusted FROM sys.check_constraints ORDER BY schema_name,table_name,name")
   result['modules']=read(connection,"SELECT s.name schema_name,o.name,o.type_desc,m.definition,m.uses_ansi_nulls,m.uses_quoted_identifier,m.is_schema_bound FROM sys.objects o JOIN sys.schemas s ON s.schema_id=o.schema_id JOIN sys.sql_modules m ON m.object_id=o.object_id WHERE o.is_ms_shipped=0 ORDER BY s.name,o.name")
   result['synonyms']=read(connection,'SELECT SCHEMA_NAME(schema_id) schema_name,name,base_object_name FROM sys.synonyms ORDER BY schema_name,name')
   result['principals']=read(connection,"SELECT name,type_desc,authentication_type_desc,default_schema_name FROM sys.database_principals WHERE principal_id>4 ORDER BY name")
   result['role_members']=read(connection,'SELECT r.name role_name,m.name member_name FROM sys.database_role_members d JOIN sys.database_principals r ON r.principal_id=d.role_principal_id JOIN sys.database_principals m ON m.principal_id=d.member_principal_id ORDER BY r.name,m.name')
   result['permissions']=read(connection,'SELECT p.name principal_name,d.class_desc,d.permission_name,d.state_desc,OBJECT_SCHEMA_NAME(d.major_id) object_schema,OBJECT_NAME(d.major_id) object_name,d.minor_id FROM sys.database_permissions d JOIN sys.database_principals p ON p.principal_id=d.grantee_principal_id ORDER BY p.name,d.class,d.major_id,d.minor_id,d.permission_name')
   result['credentials_metadata']=read(connection,'SELECT name,credential_identity FROM sys.database_scoped_credentials ORDER BY name')
   result['external_data_sources']=read(connection,'SELECT name,type_desc,location,database_name,credential_id FROM sys.external_data_sources ORDER BY name')
   result['identity_columns']=read(connection,'SELECT OBJECT_SCHEMA_NAME(object_id) schema_name,OBJECT_NAME(object_id) table_name,name,CONVERT(nvarchar(100),seed_value) seed_value,CONVERT(nvarchar(100),increment_value) increment_value,CONVERT(nvarchar(100),last_value) last_value FROM sys.identity_columns ORDER BY schema_name,table_name,name')
   result['database_settings']=read(connection,'SELECT name,compatibility_level,collation_name,is_read_committed_snapshot_on,snapshot_isolation_state_desc,is_auto_create_stats_on,is_auto_update_stats_on,is_broker_enabled FROM sys.databases WHERE name=DB_NAME()')
   result['fingerprint_method']='SHA256 of sorted per-row SHA256 digests, typed canonical JSON; computed and rowversion columns excluded explicitly'
   result['fingerprints']=[]
   for table in result['tables']:
    schema=table['schema_name'];name=table['table_name'];target=quoted(schema)+'.'+quoted(name)
    table['exact_rows']=read(connection,'SELECT COUNT_BIG(*) n FROM '+target)[0]['n']
    if not fingerprints or table['is_external']:continue
    columns=[c for c in result['columns'] if c['schema_name']==schema and c['table_name']==name]
    included=[c for c in columns if not c['is_computed'] and c['data_type'] not in ['timestamp','rowversion']]
    excluded=[{'column':c['column_name'],'reason':'computed' if c['is_computed'] else 'rowversion'} for c in columns if c not in included]
    if not included:raise RuntimeError('No portable base columns for '+target)
    expr=[]
    for c in included:
     col=quoted(c['column_name']);typ=c['data_type']
     if typ in ['datetime','datetime2','datetimeoffset','date','time','smalldatetime']:col='CONVERT(nvarchar(64),'+col+',127)'
     elif typ in ['geography','geometry','hierarchyid','sql_variant']:col='CONVERT(varbinary(max),'+col+')'
     expr.append(col)
    cur=connection.cursor();cur.execute('SELECT '+','.join(expr)+' FROM '+target);hashes=[]
    while True:
     rows=cur.fetchmany(500)
     if not rows:break
     for row in rows:hashes.append(hashlib.sha256(json.dumps([safe(v) for v in row],ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).digest())
    assert len(hashes)==table['exact_rows'];digest=hashlib.sha256(b''.join(sorted(hashes))).hexdigest()
    result['fingerprints'].append({'schema':schema,'table':name,'rows':len(hashes),'columns':[c['column_name'] for c in included],'excluded_columns':excluded,'sha256':digest})
    print(json.dumps({'table':schema+'.'+name,'rows':len(hashes),'fingerprinted':True}),flush=True)
   result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat();output.parent.mkdir(parents=True,exist_ok=True);output.write_text(json.dumps(result,indent=2,ensure_ascii=False,allow_nan=False)+'\n');return result
  finally:connection.rollback();connection.close()
 finally:cred.close()

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--server',required=True);p.add_argument('--database',required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--metadata-only',action='store_true');a=p.parse_args();r=inventory(a.server,a.database,a.output,not a.metadata_only);print(json.dumps({'inventory':str(a.output),'tables':len(r['tables']),'rows':sum(t['exact_rows'] for t in r['tables']),'modules':len(r['modules']),'source_mutation_commands':0}))
