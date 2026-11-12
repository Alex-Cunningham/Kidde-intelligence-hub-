from pathlib import Path
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile
import hashlib,json
from docx import Document
from docx.shared import Inches,Pt,RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from lxml import etree

import argparse
parser=argparse.ArgumentParser()
parser.add_argument('document',type=Path)
args=parser.parse_args()
O=Path(__file__).resolve().parent
REF=O/'truepoint-format-template.docx'
SRC=args.document
OUT=args.document
refhash=hashlib.sha256(REF.read_bytes()).hexdigest()
source=Document(SRC);d=Document(REF)
body=d.element.body
for child in list(body):
    if child.tag!=qn('w:sectPr'):body.remove(child)
relmap={}
for key,rel in source.part.rels.items():
    if rel.reltype.endswith('/image'):
        relmap[key]=d.part.get_or_add_image(BytesIO(rel.target_part.blob))[0]
    elif rel.is_external:
        relmap[key]=d.part.relate_to(rel.target_ref,rel.reltype,is_external=True)
for original in source.element.body:
    if original.tag==qn('w:sectPr'):continue
    node=deepcopy(original)
    for el in node.iter():
        for attr in [qn('r:id'),qn('r:embed'),qn('r:link')]:
            if el.get(attr) in relmap:el.set(attr,relmap[el.get(attr)])
    body.insert(len(body)-1,node)
teal='0F4761'
for name in ['Normal','Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption']:
    if name not in d.styles:
        from docx.enum.style import WD_STYLE_TYPE
        d.styles.add_style(name,WD_STYLE_TYPE.PARAGRAPH)
    s=d.styles[name];s.font.name='Aptos';s.font.size=Pt(12);s.font.color.rgb=RGBColor.from_string('000000')
    s.paragraph_format.space_before=Pt(12);s.paragraph_format.space_after=Pt(12)
    s.paragraph_format.line_spacing=278/240
    s.font.bold=False
for name,size in [('Title',24),('Heading 1',18),('Heading 2',16),('Heading 3',14)]:
    s=d.styles[name];s.font.size=Pt(size);s.font.bold=True;s.font.color.rgb=RGBColor.from_string(teal)
    s.paragraph_format.keep_with_next=True
    s.paragraph_format.space_before=Pt(15);s.paragraph_format.space_after=Pt(15)
d.styles['Title'].paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
d.styles['Subtitle'].font.size=Pt(12)
d.styles['Subtitle'].paragraph_format.alignment=WD_ALIGN_PARAGRAPH.CENTER
d.styles['Caption'].font.size=Pt(10);d.styles['Caption'].font.bold=False
d.styles['Caption'].paragraph_format.space_before=Pt(4);d.styles['Caption'].paragraph_format.space_after=Pt(8)
for p in d.paragraphs:
    style=p.style.name
    if style=='Title':p.alignment=WD_ALIGN_PARAGRAPH.CENTER
    if p._p.xpath('.//w:hyperlink'):
        p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(5)
        p.paragraph_format.line_spacing=1.0
    if not p.text:
        p.paragraph_format.space_before=Pt(0);p.paragraph_format.space_after=Pt(0)
    # Replace old hard-coded style overrides, preserving bookmarks and hyperlinks.
    for run in p.runs:
        run.font.name='Aptos'
        if style in ('Title','Subtitle','Heading 1','Heading 2','Heading 3','Caption'):
            run.font.size=d.styles[style].font.size
            run.font.color.rgb=d.styles[style].font.color.rgb
            if style!='Caption':run.bold=d.styles[style].font.bold
        elif run.font.size is not None and run.font.size.pt>=10:run.font.size=Pt(12)
    if style in ('Heading 1','Heading 2','Heading 3'):
        p.paragraph_format.space_before=Pt(15);p.paragraph_format.space_after=Pt(15)
    elif style=='Normal' and p.text and not p._p.xpath('.//w:hyperlink'):
        p.paragraph_format.space_before=Pt(12);p.paragraph_format.space_after=Pt(12)
        p.paragraph_format.line_spacing=278/240
    for el in p._p.iter(qn('w:t')):
        if el.text:el.text=el.text.replace('Version 1.3.1','Version 1.4')
    for color in p._p.xpath('.//w:hyperlink/w:r/w:rPr/w:color'):color.set(qn('w:val'),'467886')
for shape in d.inline_shapes:
    if shape.width>Inches(6.5):
        ratio=Inches(6.5)/shape.width;shape.width=Inches(6.5);shape.height=round(shape.height*ratio)
for table in d.tables:
    table.autofit=False
    for col in table.columns:col.width=Inches(6.5/len(table.columns))
    for row in table.rows:
        for cell in row.cells:
            cell.width=Inches(6.5/len(row.cells))
            for p in cell.paragraphs:
                p.paragraph_format.space_before=Pt(4);p.paragraph_format.space_after=Pt(4)
                for r in p.runs:r.font.name='Aptos';r.font.size=Pt(10)
d.core_properties.title='Kidde Intelligence Hub Operating Manual'
d.core_properties.author='TruePoint Agency';d.core_properties.version='1.4'
d.core_properties.subject='Dashboard use data operations recovery and reporting'
d.save(OUT)
# Preserve the reference theme, headers, footers and page system byte-for-byte.
with ZipFile(REF) as z:preserve={n:z.read(n) for n in z.namelist() if n.startswith(('word/header','word/footer','word/theme/'))}
with ZipFile(OUT) as z:parts={n:z.read(n) for n in z.namelist()}
parts.update(preserve)
with ZipFile(OUT,'w') as z:
    for n,b in parts.items():z.writestr(n,b)
print(OUT)
