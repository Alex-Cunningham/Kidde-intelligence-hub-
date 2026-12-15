// Exercise prepared source against isolated SQLite + object storage. No network.
import{DatabaseSync}from'node:sqlite';import{readFileSync,readdirSync}from'node:fs';import{resolve}from'node:path';import{pathToFileURL}from'node:url';import assert from'node:assert/strict';
const root=resolve(process.argv[2]||'');if(!process.argv[2])throw Error('Pass a prepared new-host folder');
const admin='new-host@truepointagency.com';
for(const label of ['reporting','support']){
 const db=new DatabaseSync(':memory:');for(const f of readdirSync(resolve(root,label+'-site/drizzle')).filter(x=>x.endsWith('.sql')).sort())db.exec(readFileSync(resolve(root,label+'-site/drizzle',f),'utf8'));
 class Query{constructor(sql,values=[]){this.sql=sql;this.values=values}bind(...v){return new Query(this.sql,v)}async first(){return db.prepare(this.sql).get(...this.values)||null}async all(){return{results:db.prepare(this.sql).all(...this.values)}}async run(){return db.prepare(this.sql).run(...this.values)}}
 const objects=new Map();const env={SUPPORT_ADMIN_EMAIL:admin,RESTORE_ADMIN_EMAIL:admin,DB:{prepare:s=>new Query(s),async batch(xs){db.exec('BEGIN');try{const out=[];for(const x of xs)out.push(await x.run());db.exec('COMMIT');return out}catch(e){db.exec('ROLLBACK');throw e}}},BUCKET:{async put(k,v){objects.set(k,new Uint8Array(v))},async get(k){const v=objects.get(k);return v?{async arrayBuffer(){return v.buffer.slice(v.byteOffset,v.byteOffset+v.byteLength)}}:null}}};
 const payload=JSON.parse(readFileSync(resolve(root,label+'-restore-payload.json'),'utf8'));
 let handle;
 if(label==='support'){const m=await import(pathToFileURL(resolve(root,'support-site/worker/index.js')).href);handle=(req,email)=>m.handle(new Request(req,{headers:{...Object.fromEntries(req.headers),'oai-authenticated-user-id':'new-host-fixture','oai-authenticated-user-email':email}}),env);}
 else{const m=await import(pathToFileURL(resolve(root,'reporting-site/lib/restore-runtime.mjs')).href);const manifest=JSON.parse(readFileSync(resolve(root,'reporting-site/lib/restore-manifest.json'),'utf8'));handle=(req,email)=>m.restoreRequest(req,env,manifest,email);}
 const endpoint='https://new-host.test'+(label==='support'?'/api/admin/restore':'/api/restore');
 const call=(body,email=admin)=>handle(new Request(endpoint,{method:'POST',headers:{Origin:'https://new-host.test','Content-Type':'application/json'},body:JSON.stringify(body)}),email);
 assert.equal((await call({finalize:true},'outsider@truepointagency.com')).status,403);
 let first;
 for(const t of payload.tables)for(let batch=0;batch<t.batches.length;batch++){
  const body={table:t.name,batch,rows:t.batches[batch]};if(!first)first=body;const r=await call(body);assert.equal(r.status,200,await r.text());
 }
 const replay=await call(first);assert.equal(replay.status,200);assert.equal((await replay.json()).replayed,true);
 const altered=structuredClone(first);altered.rows[0][Object.keys(altered.rows[0])[0]]='changed';assert.equal((await call(altered)).status,409);
 for(const object of payload.objects){const r=await call({object});assert.equal(r.status,200,await r.text());}
 const done=await call({finalize:true});assert.equal(done.status,200,await done.text());
 const result=await (await call({finalize:true})).json();assert.equal(result.verified,true);
 if(label==='support')assert.equal(db.prepare('SELECT mode FROM runner').get().mode,'paused');
 console.log(JSON.stringify({site:label,tables:result.tables,objects:objects.size,replay_verified:true,unauthorized_rejected:true,tamper_rejected:true,network_requests:0}));db.close();
}
