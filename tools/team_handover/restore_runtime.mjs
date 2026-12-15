// Imported only into a newly prepared host. Manifest pins every accepted restore batch.
const json=(data,status=200)=>Response.json(data,{status,headers:{'Cache-Control':'private,no-store'}});
const sha=async bytes=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),x=>x.toString(16).padStart(2,'0')).join('');
const enc=new TextEncoder();
export async function restoreRequest(req,env,manifest,email){
 try{
  if(!env.RESTORE_ADMIN_EMAIL||email.toLowerCase()!==env.RESTORE_ADMIN_EMAIL.toLowerCase())return json({error:'Restore administrator sign-in required'},403);
  if(req.method==='GET')return json({dataset:manifest.dataset,tables:manifest.tables.map(x=>({name:x.name,rows:x.rows,batches:x.hashes.length})),objects:manifest.objects.length});
  if(req.method!=='POST'||req.headers.get('origin')!==new URL(req.url).origin)return json({error:'Same-origin restore required'},403);
  const raw=await req.text();if(raw.length>2000000)return json({error:'Restore chunk too large'},413);const b=JSON.parse(raw);
  if(b.finalize===true){
   const checks=[];
   for(const t of manifest.tables){let r=await env.DB.prepare('SELECT count(*) n FROM "'+t.name+'"').first();if(r.n!==t.rows)throw Error('Restored table count mismatch: '+t.name);checks.push({table:t.name,rows:r.n});}
   const n=await env.DB.prepare('SELECT count(*) n FROM restore_batches WHERE dataset=?').bind(manifest.dataset).first();
   if(n.n!==manifest.tables.reduce((a,t)=>a+t.hashes.length,0)+manifest.objects.length)throw Error('Restore receipts are incomplete');
   return json({verified:true,dataset:manifest.dataset,tables:checks,objects:manifest.objects.length,live_dashboard_verified:false});
  }
  let table,batch,digest;
  if(b.object){
   const spec=manifest.objects.find(x=>x.key===b.object.key);if(!spec)throw Error('Unapproved restore object');
   const bytes=Uint8Array.from(atob(b.object.base64),x=>x.charCodeAt(0));digest=await sha(bytes);if(digest!==spec.sha256||bytes.length!==spec.bytes)throw Error('Restore object seal mismatch');
   table='__objects__';batch=manifest.objects.indexOf(spec);
   const prior=await env.DB.prepare('SELECT sha FROM restore_batches WHERE dataset=? AND table_name=? AND batch=?').bind(manifest.dataset,table,batch).first();
   if(prior){if(prior.sha!==digest)throw Error('Conflicting restore receipt');return json({replayed:true,table,batch});}
   const existing=await env.BUCKET.get(spec.key);
   if(existing){if(await sha(await existing.arrayBuffer())!==digest)throw Error('Existing object differs; no overwrite');}
   else await env.BUCKET.put(spec.key,bytes,{httpMetadata:{contentType:spec.key.endsWith('.pdf')?'application/pdf':'text/csv'}});
   const stored=await env.BUCKET.get(spec.key);if(!stored||await sha(await stored.arrayBuffer())!==digest)throw Error('Object readback mismatch');
   await env.DB.prepare('INSERT INTO restore_batches VALUES(?,?,?,?)').bind(manifest.dataset,table,batch,digest).run();return json({restored:true,table,batch});
  }
  const t=manifest.tables.find(x=>x.name===b.table);if(!t||!Number.isInteger(b.batch)||b.batch<0||b.batch>=t.hashes.length)throw Error('Unapproved restore table or batch');
  if(!Array.isArray(b.rows)||b.rows.length>100)throw Error('Invalid restore rows');
  for(const row of b.rows)if(Object.keys(row).sort().join(',')!==[...t.columns].sort().join(','))throw Error('Restore columns mismatch');
  digest=await sha(enc.encode(JSON.stringify(b.rows)));if(digest!==t.hashes[b.batch])throw Error('Restore batch seal mismatch');
  table=t.name;batch=b.batch;
  const prior=await env.DB.prepare('SELECT sha FROM restore_batches WHERE dataset=? AND table_name=? AND batch=?').bind(manifest.dataset,table,batch).first();
  if(prior){if(prior.sha!==digest)throw Error('Conflicting restore receipt');return json({replayed:true,table,batch});}
  const count=await env.DB.prepare('SELECT count(*) n FROM "'+table+'"').first();if(count.n!==batch*100)throw Error('Destination is not empty or restore order differs; no overwrite');
  const statements=b.rows.map(row=>env.DB.prepare('INSERT INTO "'+table+'"('+t.columns.map(c=>'"'+c+'"').join(',')+') VALUES('+t.columns.map(()=>'?').join(',')+')').bind(...t.columns.map(c=>row[c])));
  statements.push(env.DB.prepare('INSERT INTO restore_batches VALUES(?,?,?,?)').bind(manifest.dataset,table,batch,digest));
  await env.DB.batch(statements);return json({restored:true,table,batch,rows:b.rows.length});
 }catch(e){return json({error:e.message},409)}
}
export function restoreHTML(endpoint){return `<!doctype html><html><head><meta charset="utf-8"><title>Restore the approved backup</title><style>body{font:17px system-ui;max-width:780px;margin:60px auto;padding:20px}button,input{font:inherit;margin:12px 0}pre{white-space:pre-wrap}</style></head><body><h1>Restore the approved backup</h1><p>Use your own signed-in administrator account. Choose the prepared restore payload. This only accepts the sealed dataset configured for this new host; existing records are never overwritten.</p><input type="file" id="file" accept="application/json"><br><button id="start">Restore or resume</button><pre id="status"></pre><script>document.querySelector('#start').onclick=async()=>{const button=document.querySelector('#start'),status=document.querySelector('#status');button.disabled=true;try{const file=document.querySelector('#file').files[0];if(!file)throw Error('Choose the prepared restore payload');const p=JSON.parse(await file.text());const send=async b=>{const r=await fetch(${JSON.stringify(endpoint)},{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b)});const j=await r.json();if(!r.ok)throw Error(j.error);return j};let i=0;for(const t of p.tables)for(let n=0;n<t.batches.length;n++){status.textContent='Restoring '+t.name+' batch '+(n+1)+' of '+t.batches.length;await send({table:t.name,batch:n,rows:t.batches[n]});i++}for(const object of p.objects){status.textContent='Restoring '+object.key;await send({object})}status.textContent=JSON.stringify(await send({finalize:true}),null,2)}catch(e){status.textContent='Stopped: '+e.message+'. No automatic retry. Correct the problem, then use Restore or resume with the same sealed file.'}finally{button.disabled=false}};</script></body></html>`;}
