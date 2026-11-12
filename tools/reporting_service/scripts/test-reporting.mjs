import assert from 'node:assert/strict';import {readFileSync} from 'node:fs';import {createHash} from 'node:crypto';import {validateConditions,filterSQL,metrics,textPDF,csv} from '../lib/reporting.mjs';
let n=0;function test(name,f){f();n++;console.log('PASS '+name)}
const q={start:'2026-10-01',end:'2026-10-31'};
test('Explicit dates required',()=>assert.throws(()=>validateConditions({})));
test('Real canonical dates',()=>assert.throws(()=>validateConditions({...q,start:'2026-02-30'})));
test('Reject score overrides',()=>assert.throws(()=>validateConditions({...q,rating_score:4.5})));
test('Reject unapproved retailer',()=>assert.throws(()=>validateConditions({...q,retailers:['Costco']})));
test('One competitor',()=>assert.throws(()=>validateConditions({...q,brands:['Kidde','BRK','USI']})));
test('No arbitrary grouping SQL',()=>assert.throws(()=>validateConditions({...q,group_by:['drop table']})));
test('Empty selection fails',()=>assert.throws(()=>validateConditions({...q,retailers:[]})));
test('Namespace needed for product groups',()=>assert.throws(()=>validateConditions({...q,group_by:['product']})));
test('Filters remain bound parameters',()=>{const x=filterSQL(validateConditions({...q,listings:["'; DROP TABLE observations; --"]}));assert(!x.where.includes('DROP'));assert(x.args.includes("'; DROP TABLE observations; --"))});
test('OR theme semantics',()=>assert(filterSQL(validateConditions({...q,themes:['Support','Chirping']})).where.includes('support=1 OR chirping=1')));
test('Empty populations have null scores',()=>assert.equal(metrics(null).rating_score,null));
test('Ratings and written differ',()=>assert.deepEqual(metrics({n:10,written:8,sum:18,high:2,low:8}),{total_ratings:10,total_reviews:8,rating_score:1.8,top_two_box:.2,bottom_two_box:.8}));
const result={conditions:{...q,brands:['Kidde'],retailers:['Target'],group_by:['brand','retailer']},groups:[{brand:'Kidde',retailer:'Target',...metrics({n:5,written:5,sum:14,high:2,low:3})}]};
test('PDF binary is valid-shaped',()=>{const b=textPDF(result);assert(new TextDecoder().decode(b).startsWith('%PDF-1.4'));assert(new TextDecoder().decode(b).includes('%%EOF'))});
test('CSV count and score are reproducible',()=>assert(csv(result).includes('"2.8"')));
if(process.argv[2]){const rows=JSON.parse(readFileSync(process.argv[2],'utf8'));const release=readFileSync(new URL('../lib/release.ts',import.meta.url),'utf8');const hashes=JSON.parse(release.match(/BATCH_HASHES=(\[.*\]);/)[1]);test('All import batches match exact source projection hashes',()=>{assert.equal(rows.length,35465);for(let i=0;i<rows.length;i+=100)assert.equal(createHash('sha256').update(JSON.stringify(rows.slice(i,i+100))).digest('hex'),hashes[i/100]);});}
console.log(n+' reporting checks passed');
