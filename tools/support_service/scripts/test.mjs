import {DatabaseSync} from 'node:sqlite';import assert from 'node:assert/strict';import{readFileSync}from'node:fs';import{handle}from'../worker/index.js';
const sql=new DatabaseSync(':memory:');sql.exec(readFileSync('drizzle/0000_support_queue.sql','utf8'));sql.exec(readFileSync('drizzle/0001_webhook_delivery.sql','utf8'));
class Query{constructor(s,a=[]){this.s=s;this.a=a}bind(...a){return new Query(this.s,a)}async first(){return sql.prepare(this.s).get(...this.a)||null}async all(){return{results:sql.prepare(this.s).all(...this.a)}}async run(){return sql.prepare(this.s).run(...this.a)}}
const env={SUPPORT_ADMIN_EMAIL:'support-test@truepointagency.com',DB:{prepare:s=>new Query(s),async batch(xs){sql.exec('BEGIN');try{const r=[];for(const x of xs)r.push(await x.run());sql.exec('COMMIT');return r}catch(e){sql.exec('ROLLBACK');throw e}}},BUCKET:{async put(){},async get(){return null}}};
async function call(path,body,user='staff',email='staff@truepointagency.com',origin='https://test.local'){let r=await handle(new Request('https://test.local'+path,{method:body?'POST':'GET',headers:{'oai-authenticated-user-id':user,'oai-authenticated-user-email':email,'Origin':origin,'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined}),env);return {status:r.status,data:await r.json()}}
const body={kind:'Bug',page:'Overview',name:'Test person',email:'staff@truepointagency.com',title:'Fix a broken filter',description:'The retailer filter does not update the chart.',expected:'The chart should match the selected retailer.',conditions:'January 2026',idempotencyKey:'test-idempotency-1234'};
assert.equal((await call('/api/requests',body,'a','outsider@example.com')).status,403);
assert.equal((await call('/api/requests',body,'a','staff@truepointagency.com','https://evil.test')).status,403);
const first=await call('/api/requests',body);assert.equal(first.status,201);const id=first.data.id;
assert.equal((await call('/api/requests',body)).data.id,id);
assert.equal((await call('/api/requests/'+id,undefined,'other')).status,404);
assert.equal((await call('/api/admin/claim',{})).status,403);
const own=(path,b)=>call(path,b,'owner','support-test@truepointagency.com');let r=await own('/api/admin/claim',{});assert.equal(r.data.request.id,id);const lease=r.data.request.lease;
assert.equal((await own('/api/admin/claim',{})).status,409);
assert.equal((await own('/api/admin/update',{id,lease:'bad',status:'verified'})).status,409);
assert.equal((await own('/api/admin/email-sent',{id,receipt:'not-a-real-message'})).status,409);
assert.equal((await own('/api/admin/update',{id,lease,status:'verified',summary:'The filter is now working.'})).status,400);
assert.equal((await own('/api/admin/update',{id,lease,status:'verified',summary:'The filter was repaired and saved.',verification:'Retested the saved report with Home Depot plus Walmart and all retailers.',resultUrl:'https://app.powerbi.com/groups/me/reports/test'})).status,200);
assert.equal((await call('/api/requests/'+id)).data.email_state,'pending');
assert.equal((await own('/api/admin/email-sent',{id,receipt:'test-message-123'})).status,200);
assert.equal((await own('/api/admin/email-sent',{id,receipt:'duplicate-message-123'})).status,409);
const list=(await call('/api/requests')).data.requests;assert.equal(list.length,1);assert.equal('lease' in list[0],false);
assert.equal((await call('/api/requests',{...body,idempotencyKey:'another-123456',screenshot:{type:'image/png',data:'aGVsbG8='}})).status,400);
console.log('17 queue, authorization, replay, completion and notification checks passed.');
// Webhook service authentication and replay rejection.
const {createHmac}=await import('node:crypto');env.WEBHOOK_KEY='11'.repeat(32);
async function signed(action,data={},nonce=crypto.randomUUID(),stamp=String(Date.now())){const path='/api/worker/'+action,body=JSON.stringify(data),sig=createHmac('sha256',Buffer.from(env.WEBHOOK_KEY,'hex')).update('worker:v1:POST:'+path+':'+stamp+':'+nonce+':'+body).digest('hex');const req=new Request('https://test.local'+path,{method:'POST',headers:{'X-Kidde-Time':stamp,'X-Kidde-Nonce':nonce,'X-Kidde-Signature':sig,'Content-Type':'application/json'},body});return handle(req,env)}
assert.equal((await handle(new Request('https://test.local/api/worker/pending',{method:'POST',body:'{}'}),env)).status,401);
const n=crypto.randomUUID();assert.equal((await signed('pending',{},n)).status,200);assert.equal((await signed('pending',{},n)).status,401);
assert.equal((await signed('pending',{},crypto.randomUUID(),String(Date.now()-600000))).status,401);
assert.equal((await signed('unrelated')).status,401);
// Actual event publishing encrypts request identifiers and saves the relay receipt.
const oldFetch=globalThis.fetch;let envelope;globalThis.fetch=async(url,options)=>{assert.ok(String(url).startsWith('https://ntfy.sh/'));envelope=JSON.parse(options.body);return Response.json({id:'fixture-relay-receipt'})};env.WEBHOOK_TOPIC='fixture-only';
const fresh=await call('/api/requests',{...body,idempotencyKey:'encrypted-event-123456'});assert.equal(fresh.status,201);assert.equal(JSON.stringify(envelope).includes(fresh.data.id),false);
const aes=await crypto.subtle.importKey('raw',Buffer.from(env.WEBHOOK_KEY,'hex'),'AES-GCM',false,['decrypt']);const plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:Buffer.from(envelope.iv,'base64'),additionalData:new TextEncoder().encode('kidde-request-v1')},aes,Buffer.from(envelope.cipher,'base64'));assert.equal(JSON.parse(new TextDecoder().decode(plain)).requestId,fresh.data.id);
assert.equal(sql.prepare('SELECT status FROM webhook_deliveries WHERE request_id=?').get(fresh.data.id).status,'delivered');globalThis.fetch=oldFetch;
console.log('9 additional webhook authentication, replay, encryption and delivery checks passed.');

assert.equal((await handle(new Request('https://test.local/health'),{})).status,503);
console.log('Missing team administrator fails closed.');
