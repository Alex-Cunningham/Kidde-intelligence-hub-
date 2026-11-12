import html,json,sys
from pathlib import Path
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from manual_content import TITLE,SUBTITLE,SECTIONS
ROOT=Path(__file__).resolve().parent
D=Document();sec=D.sections[0];sec.page_width=Inches(8.5);sec.page_height=Inches(11)
sec.top_margin=sec.bottom_margin=Inches(.65);sec.left_margin=sec.right_margin=Inches(.75)
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3']:
 s=D.styles[name];s.font.name='Aptos';s.font.color.rgb=RGBColor(0,0,0)
 s.paragraph_format.space_after=Pt(8);s.paragraph_format.line_spacing=1.08
D.styles['Normal'].font.size=Pt(11)
D.styles['Title'].font.size=Pt(28);D.styles['Subtitle'].font.size=Pt(16)
D.styles['Heading 1'].font.size=Pt(20);D.styles['Heading 1'].paragraph_format.space_after=Pt(14)
for s in ['Title','Subtitle','Heading 1','Heading 2']:
 D.styles[s].paragraph_format.keep_with_next=True
h=sec.header.paragraphs[0];h.text='KIDDE INTELLIGENCE HUB  |  OPERATING MANUAL';h.style='Caption';h.runs[0].font.size=Pt(8)
f=sec.footer.paragraphs[0];f.text='Internal operations  •  Version 1.2  •  November 12 2026                                          '
f.runs[0].font.size=Pt(8)
field=OxmlElement('w:fldSimple');field.set(qn('w:instr'),'PAGE');f._p.append(field)
D.add_paragraph(TITLE,'Title');D.add_paragraph(SUBTITLE,'Subtitle');D.add_paragraph('Version 1.2  |  November 12 2026')
D.add_paragraph('For the authorized project team. This guide covers the six-page replacement dashboard, its data and release controls, the reporting skill, weekly operations and failure recovery. Use it to transfer the work to a trained backup operator.')
D.add_paragraph('Start with the session procedure for ordinary dashboard use. For an outage, go directly to When the dashboard is offline or wrong. For a requested PDF, use Create a report in minutes. For automation work, read Implementation register and next build gates before enabling anything.')
D.add_paragraph('Current state','Heading 2');D.add_paragraph('Replacement dashboard and private ChatGPT reporting are available. The prepaid provider cloud pilot captured 60 schema-valid records across three routes. They remain unqualified evidence; Walmart and other unattended routes remain blocked or pending. Candidate-to-release publication remains separate.')
D.add_paragraph('Accountability','Heading 2');D.add_paragraph('Ownership remains under the existing account. Procedures use operator, analyst, technical operator and release approver roles. Independent handoff acceptance still needs to be demonstrated.')
D.add_page_break();D.add_paragraph('Contents','Heading 1')
for i,(title,_) in enumerate(SECTIONS,1):D.add_paragraph(f'{i:02d}   {title}')
for title,paragraphs in SECTIONS:
 D.add_page_break();D.add_paragraph(title,'Heading 1')
 for p in paragraphs:D.add_paragraph(p)
D.core_properties.title=TITLE;D.core_properties.subject=SUBTITLE;D.core_properties.author='TruePoint Agency';D.core_properties.version='1.2'
for node in list(D.styles.element.iter(qn('w:pBdr'))):
 node.getparent().remove(node)
for node in list(D.element.iter(qn('w:pBdr'))):
 node.getparent().remove(node)
for part in [sec.header,sec.footer]:
 for p in part.paragraphs:
  for r in p.runs:r.font.color.rgb=RGBColor(0,0,0)
D.save(ROOT/'Kidde_Intelligence_Hub_Operating_Manual.docx')
# Identical body for the existing Word web document, with semantic headings.
body=[f'<h1 style="font-size:28pt;color:#000">{html.escape(TITLE)}</h1>',f'<p style="font-size:16pt">{SUBTITLE}</p>','<p>Version 1.2 | November 12 2026 | Internal operations</p>','<p>For authorized team members. Account ownership unchanged. No named backup assigned.</p>','<h2>Contents</h2>']
body.extend('<p>'+html.escape(t)+'</p>' for t,_ in SECTIONS)
for title,paragraphs in SECTIONS:
 body.append('<h1 style="page-break-before:always;font-size:20pt;color:#000">'+html.escape(title)+'</h1>')
 body.extend('<p>'+html.escape(p)+'</p>' for p in paragraphs)
(ROOT/'manual.html').write_text('<html><body style="font-family:Aptos,Arial,sans-serif;color:#000;font-size:11pt;line-height:1.25">'+''.join(body)+'</body></html>')
(ROOT/'manual-content.json').write_text(json.dumps({'title':TITLE,'sections':SECTIONS},indent=2))
print({'sections':len(SECTIONS),'words':sum(len(p.split()) for _,pp in SECTIONS for p in pp),'html_bytes':(ROOT/'manual.html').stat().st_size})
