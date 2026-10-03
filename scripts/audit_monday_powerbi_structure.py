#!/usr/bin/env python3
"""Offline report definition audit; no DAX, refresh, render, or production execution."""
import json,hashlib,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
P=ROOT/'powerbi/KiddeV2UnifiedLocal';R=P/'KiddeV2UnifiedLocal.Report/definition';M=P/'KiddeV2UnifiedLocal.SemanticModel/definition'
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
 errors=[];pages=[];allrefs=[];overlaps=[];model={}
 for p in (M/'tables').glob('*.tmdl'):
  model[p.stem]={m.group(2).strip("'") for m in re.finditer(r'^\t(column|measure) (.+?)(?: =|\n)',p.read_text(),re.M)}
 order=json.loads((R/'pages/pages.json').read_text())['pageOrder']
 for p in (R/'pages').glob('*/page.json'):
  spec=json.loads(p.read_text());items=[json.loads(v.read_text()) for v in p.parent.rglob('visual.json')];pages.append({'page':spec['displayName'],'visuals':len(items)})
  if spec['name'] not in order:errors.append('Unordered page '+spec['name'])
  for item in items:
   pos=item['position']
   if min(pos['x'],pos['y'])<0 or pos['x']+pos['width']>spec['width'] or pos['y']+pos['height']>spec['height']:errors.append('Out of bounds '+item['name'])
  for i,a in enumerate(items):
   for b in items[i+1:]:
    x,y=a['position'],b['position'];w=min(x['x']+x['width'],y['x']+y['width'])-max(x['x'],y['x']);h=min(x['y']+x['height'],y['y']+y['height'])-max(x['y'],y['y'])
    if w>0 and h>0:overlaps.append([spec['displayName'],a['name'],b['name']])
  def walk(o):
   if isinstance(o,dict):
    for k,v in o.items():
     if k in ('Column','Measure') and isinstance(v,dict) and 'Property' in v:
      t=v.get('Expression',{}).get('SourceRef',{}).get('Entity')
      if t:
       allrefs.append((t,v['Property']))
       if v['Property'] not in model.get(t,set()):errors.append('Unbound field '+t+'.'+v['Property'])
     walk(v)
   elif isinstance(o,list):
    for v in o:walk(v)
  walk(spec)
  for item in items:walk(item)
 if len(pages)!=6 or len(order)!=6:errors.append('Expected six local pages')
 if overlaps:errors.append('Overlapping visual rectangles')
 paths=[p for p in P.rglob('*') if p.is_file() and (p.suffix in {'.tmdl','.pbip','.pbir','.pbism'} or '/definition/' in str(p))]
 out={'pages':pages,'page_count':len(pages),'visual_count':sum(p['visuals'] for p in pages),'bound_field_references':len(allrefs),'unique_field_references':len(set(allrefs)),'overlap_pairs':overlaps,'errors':errors,'files_sha256':{str(p.relative_to(P)):digest(p) for p in sorted(paths)},'rendered':False,'dax_executed':False,'network_governance':'frozen separate observations; no original-consumer date claim','unsupported_comparisons':['approved Model','approved Generation'],'native_time_basis':'UI Posted proxy; actual submission equivalence unverified','seventh_page':'absent in local V2; older Service report is a separate baseline'}
 (ROOT/'exports/monday_powerbi_structure_2026-10-03.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps({k:out[k] for k in ['page_count','visual_count','bound_field_references','errors']}));return bool(errors)
if __name__=='__main__':raise SystemExit(main())
