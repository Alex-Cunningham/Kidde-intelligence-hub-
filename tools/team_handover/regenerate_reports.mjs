// Rebuild downloadable objects from retained calculation records; no network.
import {readFileSync,mkdirSync,writeFileSync,existsSync} from 'node:fs';
import {resolve} from 'node:path';
import {createHash} from 'node:crypto';
import {textPDF,csv} from '../reporting_service/lib/reporting.mjs';
const [input,output]=process.argv.slice(2);
if(!input||!output)throw Error('Use: node regenerate_reports.mjs HOSTED_TABLES_JSON NEW_DIRECTORY');
const out=resolve(output);if(existsSync(out))throw Error('Output directory must be new');
const exports=JSON.parse(readFileSync(input,'utf8'));const rows=exports.reporting.reports;
if(!rows.complete)throw Error('Report table export is incomplete');
mkdirSync(out,{recursive:true});mkdirSync(resolve(out,'reports'));
const objects=[];
for(const report of rows.rows){
 if(!/^[a-f0-9-]{36}$/.test(report.id))throw Error('Invalid report identity');
 const result=JSON.parse(report.result);
 for(const [ext,bytes] of [['pdf',textPDF(result)],['csv',Buffer.from(csv(result))]]){
  const key='reports/'+report.id+'.'+ext;writeFileSync(resolve(out,key),bytes);
  objects.push({key,bytes:bytes.length,sha256:createHash('sha256').update(bytes).digest('hex')});
 }
}
writeFileSync(resolve(out,'objects-manifest.json'),JSON.stringify({kind:'regenerated_from_saved_calculation_records',original_r2_bytes_compared:false,objects},null,2)+'\n');
console.log(JSON.stringify({reports:rows.rows.length,objects:objects.length,original_r2_bytes_compared:false}));
