"""Build the team SOP with deterministic internal links and annotated UI figures."""
from pathlib import Path
import sys
if "--rebuild-legacy-template" not in sys.argv:
    raise SystemExit("Legacy builder stopped: edit the current shared DOCX and preserve its v2.2 links/screenshots. This builder contains historical v1 content. See docs/handover/TEAM_TRANSFER.md.")
import json
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from manual_content import TITLE,SUBTITLE,SECTIONS
from build_visual_figures import FIGURES,ASSETS
ROOT=Path(__file__).resolve().parent
VERSION='1.3.1'
D=Document();sec=D.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.top_margin=Inches(.62);sec.bottom_margin=Inches(.9);sec.left_margin=sec.right_margin=Inches(.7)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption']:
 style=D.styles[name];style.font.name='Arial';style.font.color.rgb=RGBColor(0,0,0)
 style.paragraph_format.space_after=Pt(7);style.paragraph_format.line_spacing=1.08
D.styles['Normal'].font.size=Pt(11)
D.styles['Title'].font.size=Pt(25);D.styles['Subtitle'].font.size=Pt(14)
D.styles['Heading 1'].font.size=Pt(18);D.styles['Heading 1'].paragraph_format.space_before=Pt(17)
D.styles['Heading 2'].font.size=Pt(13);D.styles['Heading 2'].paragraph_format.space_before=Pt(12)
D.styles['Caption'].font.size=Pt(9)
for name in ['Title','Subtitle','Heading 1','Heading 2','Heading 3']:
 D.styles[name].paragraph_format.keep_with_next=True
header=sec.header.paragraphs[0];header.text='KIDDE INTELLIGENCE HUB  |  TEAM OPERATING GUIDE';header.style='Caption';header.runs[0].font.size=Pt(8)
footer=sec.footer.paragraphs[0];footer.text='Internal operations  •  Version '+VERSION+'  •  November 12 2026     |     '
footer.runs[0].font.size=Pt(8)
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');footer._p.append(field)
bookmark_counter=1
links=[];anchors=[];fig_count=0

def bookmark(p,name):
 global bookmark_counter
 start=OxmlElement('w:bookmarkStart');start.set(qn('w:id'),str(bookmark_counter));start.set(qn('w:name'),name)
 end=OxmlElement('w:bookmarkEnd');end.set(qn('w:id'),str(bookmark_counter))
 parent=p._p.getparent();index=parent.index(p._p)
 parent.insert(index,start);parent.insert(index+2,end);bookmark_counter+=1;anchors.append(name)

def internal(p,text,target):
 link=OxmlElement('w:hyperlink');link.set(qn('w:anchor'),target);link.set(qn('w:history'),'1')
 run=OxmlElement('w:r');pr=OxmlElement('w:rPr');color=OxmlElement('w:color');color.set(qn('w:val'),'205B89');pr.append(color)
 under=OxmlElement('w:u');under.set(qn('w:val'),'single');pr.append(under);run.append(pr)
 t=OxmlElement('w:t');t.text=text;run.append(t);link.append(run);p._p.append(link);links.append({'text':text,'target':target})
 return p

def back():
 p=D.add_paragraph();p.paragraph_format.space_after=Pt(9);p.paragraph_format.keep_with_next=True
 internal(p,'Back to contents','toc');p.add_run('  |  ');internal(p,'Find an answer','questions')
 for r in p.runs:r.font.size=Pt(9)

def figure(f):
 global fig_count
 from PIL import Image
 path=ASSETS/'figures'/(f['id']+'.png');im=Image.open(path);w,h=im.size
 maxh=3.15 if f['id']!='repository' else 3.8
 width=min(7.0,maxh*w/h)
 p=D.add_paragraph();p.paragraph_format.keep_with_next=True;p.paragraph_format.space_after=Pt(5)
 p.alignment=WD_ALIGN_PARAGRAPH.CENTER
 pic=p.add_run().add_picture(str(path),width=Inches(width))
 pic._inline.docPr.set('descr',f['title']+' Screenshot with numbered red callouts described immediately below.')
 fig_count+=1
 caption=D.add_paragraph(f'Figure {fig_count}  {f["title"]}','Caption');caption.paragraph_format.keep_with_next=True
 bookmark(caption,'fig_'+f['id'].replace('-','_'))
 for i,key in enumerate(f['keys'],1):
  p=D.add_paragraph();p.paragraph_format.space_after=Pt(4);p.paragraph_format.line_spacing=1.0
  p.paragraph_format.keep_with_next=True
  run=p.add_run(str(i)+'. ');run.bold=True;run.font.color.rgb=RGBColor.from_string('B91E2E')
  p.add_run(key)
  for run in p.runs:run.font.size=Pt(10)
 p=D.add_paragraph('Screen captured November 12 2026. Controls and example values may change.','Caption')
 p.paragraph_format.space_after=Pt(10)

p=D.add_paragraph(TITLE,'Title');bookmark(p,'top')
D.add_paragraph(SUBTITLE,'Subtitle')
D.add_paragraph('Version '+VERSION+'  |  November 12 2026  |  For authorized team members')
D.add_paragraph('Use this as a reference, not a book to read in sequence. Choose a question below or use the linked contents on the next page. Every procedure includes a route back here. The screenshots show the real dashboard and repository; red callouts identify the controls to use.')
p=D.add_paragraph('Find an answer','Heading 1');bookmark(p,'questions')
QUESTIONS=[
 ('Choose one retailer, combine retailers or exclude Amazon',5),
 ('Compare Kidde with one competitor',6),
 ('Drill into a model, category, power source or sensor',7),
 ('Read the full review behind a score',9),
 ('Investigate support, chirping or recurring complaints',8),
 ('Create a PDF or CSV report in minutes',11),
 ('Run the weekly GitHub job safely',12),
 ('Find logs, artifacts and the reason a job is red',17),
 ('Fix a blank page, odd scale or unexpected numbers',16),
 ('Find the right files and test a code fix',20),
 ('Check access or missing credentials',18),
 ('Understand what must happen before new data goes live',14),
]
for text,target in QUESTIONS:
 p=D.add_paragraph();p.paragraph_format.space_after=Pt(5);internal(p,text,'section_'+str(target))
D.add_paragraph('Current status: reporting is live on the sealed approved release. The provider pilot captures evidence; it does not automatically publish accepted data. Source qualification and several unattended retailer routes remain pending. Check the implementation register for the current boundary.','Caption')
D.add_page_break();p=D.add_paragraph('Contents','Heading 1');bookmark(p,'toc')
D.add_paragraph('Click a section title. In Word desktop, Ctrl click may be required; Word for the web shows an Open link action. Use the Navigation pane for the same heading structure.')
for i,(title,_) in enumerate(SECTIONS):
 p=D.add_paragraph();p.paragraph_format.space_after=Pt(7);internal(p,title,'section_'+str(i))
D.add_page_break()
for i,(title,paragraphs) in enumerate(SECTIONS):
 p=D.add_paragraph(title,'Heading 1')
 bookmark(p,'section_'+str(i));back()
 # Keep the procedure's trigger and result next to its visual examples.
 if paragraphs:D.add_paragraph(paragraphs[0])
 figures=[f for f in FIGURES if f['section']==i]
 for f in figures:figure(f)
 for text in paragraphs[1:]:D.add_paragraph(text)
 if i==16:
  D.add_paragraph('Quick checks before escalation','Heading 2')
  for text in [
   'Check the replacement report ID and Viewing mode. An old broken report is not evidence that the replacement model failed.',
   'Clear the selected review row or chart point, check each page’s dates and scope, and allow the remaining tables to finish rendering. KPI cards may load before a review table. A single selected row can temporarily reduce the cards to one observation.',
   'Use Fit to width and the outer page margin to scroll the canvas. The mouse wheel over a table scrolls its rows instead; use its horizontal scrollbar for hidden source and identity columns.',
   'Refresh visuals redraws the current model. It is not a dataset refresh, a scrape or a data deployment. If the error persists, capture the message and request ID and move to the incident procedure. Do not delete or rebuild the model as a first response.'
  ]:D.add_paragraph(text)
 if i==17:
  D.add_paragraph('Choose the next action from the failure','Heading 2')
  rows=[
   ('Tests fail','Open the test step and identify the failing assertion.','Fix code on a reviewed branch and rerun validation only. Do not collect while the required tests fail.'),
   ('401 402 403 or 429','Check the provider account, key expiry, scope and available credits.','Stop that provider. Browser CAPTCHA clearance does not repair a provider credential.'),
   ('Schema or product mismatch','Read the route audit and compare the preserved response with the parser contract.','Hold the route or affected identity. Do not rewrite source IDs, text or product attribution.'),
   ('dispatching without a result','Match the dispatch ID, original evidence and provider charge history.','Keep the units reserved and stop that provider until reconciliation. Do not click Re run jobs.'),
   ('Allowance exhausted or expired','Read allocation.json and the durable state branch.','An authorized owner must verify and approve any new allowance. Do not reset counters or enable top ups.'),
   ('Green run but no new report data','Check whether the run was validation only and whether a candidate was approved.','Capture, accepted ingestion, dashboard publication and reporting mirror publication are separate gates.'),
   ('Report and dashboard disagree','Match release, dates, brand, retailer, product and written only conditions.','Compare counts and star sums before rounded averages. Never adjust a score to make it agree.')]
  table=D.add_table(rows=1, cols=3);table.style='Table Grid'
  for cell,text in zip(table.rows[0].cells,['Symptom','What to check','Safe next action']):cell.text=text
  for row in rows:
   cells=table.add_row().cells
   for cell,text in zip(cells,row):cell.text=text
  for ri,row in enumerate(table.rows):
   for cell in row.cells:
    for p in cell.paragraphs:
     for run in p.runs:run.font.size=Pt(9)
    if ri==0:
     shd=OxmlElement('w:shd');shd.set(qn('w:fill'),'E9E9E9');cell._tc.get_or_add_tcPr().append(shd)
     for run in cell.paragraphs[0].runs:run.bold=True
   trPr=row._tr.get_or_add_trPr();cant=OxmlElement('w:cantSplit');trPr.append(cant)
  trPr=table.rows[0]._tr.get_or_add_trPr();repeat=OxmlElement('w:tblHeader');trPr.append(repeat)
 if i==20:
  D.add_paragraph('Repair a collector without touching accepted data','Heading 2')
  for text in [
   'Start from the exact failed run and save its report, route audit and original response. Record the source, listing, dispatch ID and error code. A screen that says partial is not automatically a code bug.',
   'Open Code and use Go to file. The active scheduler is .github/workflows/kidde-provider-weekly.yml. Runtime entry point: tools/provider_runtime/run.py. Dispatch guards: tools/provider_runtime/control.py. Source parsers: tools/provider_runtime/src/acquisition. Regressions: tools/provider_runtime/tests. The current walkthrough is docs/KIDDE_WEEKLY_AND_REPORTING.md. Root README examples can describe an older stage and are not approval to write SQL. Do not merge weekly-provider-state into main; that branch stores operational history, not a code repair.',
   'An authorized technical operator should clone the repository and make a new repair branch. Add a regression that reproduces the issue before changing the parser. Preserve raw evidence. Do not fix a product mismatch by replacing the source product ID, and do not remove a source hold just to obtain a green status.',
   'From tools/provider_runtime, run python -m unittest discover -s tests -q. Then run python run.py --run-id local-check-YYYYMMDD-HHMM with a fresh identifier and without --collect. These commands validate locally and do not call providers or write accepted data. Use Python 3.12, matching the cloud workflow.',
   'Open a pull request, review the change and test evidence, and merge only after the required review. Run the GitHub workflow with the prepaid checkbox off. When validation passes, use one explicitly scoped provider pilot if permitted by the active allowance and source contract. Inspect its artifact and budget state before any broader capture.',
   'A successful capture still requires identity, source attribution, dates, duplicates, revisions and quarantine checks. Candidate approval and publication use their separate procedure. Record the fix, run ID, result and any remaining limit in the project handoff and update this guide if the controls changed.'
  ]:D.add_paragraph(text)
 if i==22:
  D.add_paragraph('Version 1.3 adds question based quick links, linked section contents, return navigation, 20 annotated live screenshots, and expanded GitHub and incident walkthroughs. Screenshot source files and separate vector callouts are retained with hashes. No figures contain credential values.')
D.core_properties.title=TITLE;D.core_properties.subject=SUBTITLE;D.core_properties.author='TruePoint Agency';D.core_properties.version=VERSION
for node in list(D.styles.element.iter(qn('w:pBdr'))):node.getparent().remove(node)
for node in list(D.element.iter(qn('w:pBdr'))):node.getparent().remove(node)
# Keep anchors outside styled paragraphs for Word web compatibility.
for p in D.paragraphs:
 if p.style.name in ('Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption'):
  for run in p.runs:
   run.font.name='Arial'
   if p.style.font.size is not None:run.font.size=p.style.font.size
   if p.style.font.bold is not None:run.bold=p.style.font.bold
# Word for the web requires paragraph properties before bookmark markers.
assert all(p.pPr is None or p[0] is p.pPr for p in D.element.iter(qn('w:p')))
D.save(ROOT/'Kidde_Intelligence_Hub_Operating_Manual.docx')
import subprocess,sys
subprocess.run([sys.executable,str(ROOT/'apply_brand_format.py'),str(ROOT/'Kidde_Intelligence_Hub_Operating_Manual.docx')],check=True)
assert set(x['target'] for x in links)<=set(anchors)
assert len(anchors)==len(set(anchors))
(ROOT/'navigation-and-figures-verification.json').write_text(json.dumps({'version':VERSION,'section_links':len(SECTIONS),'quick_question_links':len(QUESTIONS),'internal_hyperlinks':len(links),'bookmark_count':len(anchors),'figure_count':fig_count,'all_targets_exist':True,'links':links,'anchors':anchors},indent=2)+'\n')
print({'version':VERSION,'figures':fig_count,'links':len(links),'paragraphs':len(D.paragraphs)})
