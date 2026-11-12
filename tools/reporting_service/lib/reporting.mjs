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
 const q=result.conditions, W=842,H=595,M=40, tableW=W-2*M;
 const ascii=s=>String(s??'').normalize('NFKD').replace(/[^\x20-\x7e]/g,' ');
 const esc=s=>ascii(s).replace(/[\\()]/g,'\\$&');
 const wrap=(s,n)=>{const words=ascii(s).split(/\s+/),lines=[];let line='';for(let w of words){while(w.length>n){if(line){lines.push(line);line='';}lines.push(w.slice(0,n));w=w.slice(n);}if(line.length+w.length+1>n){lines.push(line);line='';}line+=(line?' ':'')+w;}if(line)lines.push(line);return lines.length?lines:[''];};
 const fmt=(v,percent=false)=>v==null?'--':percent?(v*100).toFixed(1)+'%':Number(v).toFixed(2);
 const dims=q.group_by,dw=dims.length===2?180:260,metricW=(tableW-dw*dims.length)/5;
 const cols=[...dims.map(g=>({label:g==='product'?'Source listing':g[0].toUpperCase()+g.slice(1),width:dw,key:g})),...['Total Ratings','Total Reviews','Rating Score','4-5 Stars','1-2 Stars'].map((label,i)=>({label,width:metricW,key:['total_ratings','total_reviews','rating_score','top_two_box','bottom_two_box'][i]}))];
 const streams=[];let stream='',y=0,page=0;
 const text=(x,yy,t,size=10,bold=false,color='0.13 0.15 0.18')=>{stream+=`${color} rg BT /${bold?'F2':'F1'} ${size} Tf ${x} ${yy} Td (${esc(t)}) Tj ET\n`;};
 const rect=(x,yy,w,h,color)=>{stream+=`${color} rg ${x} ${yy} ${w} ${h} re f\n`;};
 const finish=()=>{text(M,35,'Release '+RELEASE+' | Partial source coverage | Page '+page,8);text(M,23,'Source dates retain their recorded basis. Scores are out of five; no observations appear as --.',8);streams.push(stream);};
 const begin=()=>{stream='';page++;rect(M,H-35,tableW,4,'0.80 0.04 0.12');text(M,H-64,'KIDDE INTELLIGENCE HUB',11,true,'0.80 0.04 0.12');let yy=H-97;for(const l of wrap(q.title||'Retailer Rating Report',54)){text(M,yy,l,23,true);yy-=27;}text(M,yy-3,q.start+' through '+q.end,12);yy-=26;for(const l of wrap('Brands: '+q.brands.join(', ')+' | Retailers: '+q.retailers.join(', '),130)){text(M,yy,l,9);yy-=12;}const filters=Object.fromEntries(Object.entries(q).filter(([k])=>!['start','end','brands','retailers','group_by','title'].includes(k)));if(Object.keys(filters).length)for(const l of wrap('Conditions: '+JSON.stringify(filters),130)){text(M,yy,l,9);yy-=12;}y=yy-16;rect(M,y-35,tableW,35,'0.12 0.18 0.25');let x=M;for(const c of cols){const ls=wrap(c.label,Math.floor(c.width/6));ls.forEach((l,i)=>text(x+8,y-14-i*11,l,9,true,'1 1 1'));x+=c.width;}y-=35;};
 begin();let index=0;for(const row of result.groups){const cellLines=dims.map(g=>wrap(row[g],Math.floor(dw/6)));const rh=Math.max(34,Math.max(...cellLines.map(v=>v.length))*13+16);if(rh>H-285)throw Error('A group label is too long for the PDF; narrow or regroup the report');if(y-rh<65){finish();begin();}if(index++%2===0)rect(M,y-rh,tableW,rh,'0.95 0.96 0.97');let x=M;for(let i=0;i<cols.length;i++){const c=cols[i];const values=i<dims.length?cellLines[i]:[c.key==='rating_score'?fmt(row[c.key]):['top_two_box','bottom_two_box'].includes(c.key)?fmt(row[c.key],true):String(row[c.key])];values.forEach((v,j)=>text(x+8,y-20-j*13,v,10,c.key==='rating_score'));x+=c.width;}y-=rh;}
 finish();
 const objects=['<< /Type /Catalog /Pages 2 0 R >>','','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>','<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>'];const refs=[];
 for(const content of streams){const pid=objects.length+1,cid=pid+1;refs.push(pid+' 0 R');objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${W} ${H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${cid} 0 R >>`,`<< /Length ${new TextEncoder().encode(content).length} >>\nstream\n${content}endstream`);}
 objects[1]=`<< /Type /Pages /Kids [${refs.join(' ')}] /Count ${refs.length} >>`;let out='%PDF-1.4\n';const offsets=[0];for(let i=0;i<objects.length;i++){offsets.push(out.length);out+=(i+1)+' 0 obj\n'+objects[i]+'\nendobj\n';}const pos=out.length;out+='xref\n0 '+(objects.length+1)+'\n0000000000 65535 f \n'+offsets.slice(1).map(n=>String(n).padStart(10,'0')+' 00000 n \n').join('')+'trailer\n<< /Size '+(objects.length+1)+' /Root 1 0 R >>\nstartxref\n'+pos+'\n%%EOF';return new TextEncoder().encode(out);
}
export function csv(result){const cols=[...result.conditions.group_by,'total_ratings','total_reviews','rating_score','top_two_box','bottom_two_box'];const cell=v=>'"'+String(v??'').replace(/^[=+@-]/,"'$&").replaceAll('"','""')+'"';return [cols,...result.groups.map(r=>cols.map(c=>r[c]))].map(row=>row.map(cell).join(',')).join('\r\n');}
