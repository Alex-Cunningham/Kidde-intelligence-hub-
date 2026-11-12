export const RETAILERS=['Amazon','Best Buy','Home Depot US','Kidde.com',"Lowe's",'Target','Walmart'];
export const BRANDS=['Kidde','First Alert','BRK','X-Sense','USI'];
export const GROUPS={brand:'brand',retailer:'retailer',month:"substr(date,1,7)",product:'listing',category:"coalesce(category,'Unavailable')"};
export const THEMES={'Chirping':'chirping','False alarms':'false_alarms','Support':'support','Ease of use':'ease','Setup':'setup'};
export const RELEASE='rebuilt-35465-nov11';
export const SOURCE_SHA='baedb952479a36e52b5517e90193509fc3cd1bacad6b377776bc96ac2c3e6186';
export function validateConditions(input){
 if(!input||typeof input!=='object'||Array.isArray(input))throw Error('Conditions must be an object');
 const fields=['start','end','brands','retailers','product_classes','models','listings','themes','written_only','group_by','title'];
 if(Object.keys(input).some(k=>!fields.includes(k)))throw Error('Unsupported condition; arbitrary SQL and rating overrides are unavailable');
 const q={brands:['Kidde'],retailers:[...RETAILERS],group_by:['brand','retailer'],...input};
 for(const f of ['start','end'])if(typeof q[f]!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(q[f])||!Number.isFinite(Date.parse(q[f]))||new Date(q[f]).toISOString().slice(0,10)!==q[f])throw Error('Use real YYYY-MM-DD dates');
 if(q.start>q.end)throw Error('Start date exceeds end date');
 for(const f of ['brands','retailers','product_classes','models','listings','themes','group_by'])if(q[f]&&(!Array.isArray(q[f])||!q[f].length||q[f].length>100||q[f].some(v=>typeof v!=='string'||v.length>500)||new Set(q[f]).size!==q[f].length))throw Error('Invalid '+f);
 if(q.brands.some(b=>!BRANDS.includes(b))||q.brands.length>2||(q.brands.length===2&&!q.brands.includes('Kidde')))throw Error('Choose one brand or Kidde and one competitor');
 if(q.retailers.some(r=>!RETAILERS.includes(r)))throw Error('Retailer outside approved scope');
 if(q.group_by.length>2||q.group_by.some(g=>!GROUPS[g])||(q.group_by.includes('product')&&!q.group_by.includes('retailer')))throw Error('Choose up to two supported groups; product grouping needs retailer');
 if(q.themes?.some(t=>!THEMES[t]))throw Error('Unknown theme');
 if(q.written_only!==undefined&&typeof q.written_only!=='boolean')throw Error('written_only must be boolean');
 if(q.title!==undefined&&(typeof q.title!=='string'||q.title.length>160))throw Error('Invalid title');
 return q;
}
export function filterSQL(q){
 const args=[RELEASE,q.start,q.end],clauses=['release=?','date>=?','date<=?'];
 for(const [key,column] of [['brands','brand'],['retailers','retailer'],['product_classes','category'],['models','model'],['listings','listing']])if(q[key]){clauses.push(`${column} IN (${q[key].map(()=>'?').join(',')})`);args.push(...q[key]);}
 if(q.written_only)clauses.push('written=1');
 if(q.themes)clauses.push('('+q.themes.map(t=>THEMES[t]+'=1').join(' OR ')+')');
 return {where:clauses.join(' AND '),args};
}
export function metrics(raw){const n=Number(raw?.n||0);return {total_ratings:n,total_reviews:Number(raw?.written||0),rating_score:n?Number(raw.sum)/n:null,top_two_box:n?Number(raw.high)/n:null,bottom_two_box:n?Number(raw.low)/n:null};}
export function textPDF(result){
 const q=result.conditions;const escape=s=>String(s).normalize('NFKD').replace(/[^\x20-\x7e]/g,' ').replace(/[\\()]/g,'\\$&');
 const fmt=(v,p=false)=>v===null?'Unavailable':p?(100*v).toFixed(1)+'%':Number(v).toFixed(2);
 const lines=[q.title||'Kidde Intelligence Rating Report',q.start+' through '+q.end,'Release '+RELEASE,'Brands: '+q.brands.join(', '),'Retailers: '+q.retailers.join(', '),'Partial source coverage - eligible captured destination observations only','',q.group_by.map(g=>g.toUpperCase().padEnd(19)).join(' ')+' RATINGS REVIEWS SCORE 4-5% 1-2%'];
 for(const r of result.groups)lines.push(q.group_by.map(g=>String(r[g]).slice(0,19).padEnd(19)).join(' ')+' '+String(r.total_ratings).padStart(6)+' '+String(r.total_reviews).padStart(6)+' '+fmt(r.rating_score).padStart(5)+' '+fmt(r.top_two_box,true).padStart(6)+' '+fmt(r.bottom_two_box,true).padStart(6));
 lines.push('','Scores out of five. Overall scores weight individual eligible observations.','Submission/publication meaning follows retained source date basis.','No NPS or verified completeness claim.');
 const pages=[];for(let i=0;i<lines.length;i+=43)pages.push(lines.slice(i,i+43));
 const objects=['<< /Type /Catalog /Pages 2 0 R >>','', '<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>'];const pageRefs=[];
 for(let i=0;i<pages.length;i++){const pageId=objects.length+1,contentId=pageId+1;pageRefs.push(pageId+' 0 R');const content='BT /F1 9 Tf 35 555 Td 12 TL '+pages[i].map((l,j)=>(j?'T* ':'')+'('+escape(l)+') Tj').join('\n')+'\nET';objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 3 0 R >> >> /Contents ${contentId} 0 R >>`,`<< /Length ${new TextEncoder().encode(content).length} >>\nstream\n${content}\nendstream`);}
 objects[1]=`<< /Type /Pages /Kids [${pageRefs.join(' ')}] /Count ${pages.length} >>`;let out='%PDF-1.4\n';const offsets=[0];for(let i=0;i<objects.length;i++){offsets.push(out.length);out+=(i+1)+' 0 obj\n'+objects[i]+'\nendobj\n';}const start=out.length;out+='xref\n0 '+(objects.length+1)+'\n0000000000 65535 f \n'+offsets.slice(1).map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size '+(objects.length+1)+' /Root 1 0 R >>\nstartxref\n'+start+'\n%%EOF';return new TextEncoder().encode(out);
}
export function csv(result){const cols=[...result.conditions.group_by,'total_ratings','total_reviews','rating_score','top_two_box','bottom_two_box'];const cell=v=>'"'+String(v??'').replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"';return [cols,...result.groups.map(r=>cols.map(c=>r[c]))].map(row=>row.map(cell).join(',')).join('\r\n');}
