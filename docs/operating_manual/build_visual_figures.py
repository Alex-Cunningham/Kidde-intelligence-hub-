"""Compose document figures from unchanged screenshots and vector callouts.

Original UI captures remain byte-identical. All highlights are separate PDF
vector objects above the original screenshot; no UI text or values are edited.
"""
from pathlib import Path
from io import BytesIO
import hashlib,json
from PIL import Image
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
import pypdfium2 as pdfium
ROOT=Path(__file__).resolve().parent
ASSETS=ROOT/'visual-guide-assets';OUT=ASSETS/'figures';OUT.mkdir(exist_ok=True)
FIGURES=[
 dict(id='overview',section=5,title='Choose the portfolio scope and read the correct cards',source='overview.png',crop=[280,185,1280,365],boxes=[(787,200,286,50),(290,280,285,44),(1100,191,451,68),(290,409,1260,133)],keys=['Keep All captured products for the full Kidde portfolio; CORE17 is a separate subset.','Use Retailer Name for one retailer or a combination.','Check the Source Date range before reading any score.','Total Ratings and Total Reviews have different denominators.'],url='https://app.powerbi.com/groups/me/reports/b4918716-5cb3-4644-bacd-a541bd3f8935/55df9ec20035a054cd3d?experience=power-bi'),
 dict(id='retailers',section=5,title='Open the retailer selector',source='retailer-dropdown.png',crop=[280,265,660,385],boxes=[(291,286,285,38),(291,318,285,250)],keys=['Open the Retailer Name dropdown.','Use its selection list for combinations; close it and verify the coverage sentence.'],url='same dashboard Overview page'),
 dict(id='compare',section=6,title='Compare Kidde with one competitor using shared filters',source='compare.png',crop=[280,250,1280,290],boxes=[(945,257,606,47),(595,326,359,45),(290,475,1260,53)],keys=['Kidde stays fixed on the left; select one competitor on the right.','Retailer and date conditions apply to both sides.','Choose actual source listings independently. A similar name is not verified model equivalence.'],url='dashboard Compare page'),
 dict(id='compare-review-links',section=6,title='Read the reviews behind each side of a comparison',source='compare-review-links.png',crop=None,boxes=[],keys=['Use the side-specific blue review link after setting the comparison filters.','On Reviews, check brand, retailer, date and listing context before interpreting the returned rows.'],url='dashboard Compare page lower section'),
 dict(id='products',section=7,title='Use product and category controls without narrowing the portfolio by accident',source='products.png',crop=[280,188,1280,250],boxes=[(286,278,625,51),(920,278,627,51),(286,335,1260,53)],keys=['Use the priority-model subset only when the question calls for CORE17.','Use the category control for smoke, CO or combination products.','Read the listing label and source identity; do not infer competitor model mappings.'],url='dashboard Products page'),
 dict(id='voice',section=8,title='Move from a recurring theme to the underlying evidence',source='customer-voice-details.png',crop=None,boxes=[],keys=['Select a theme to investigate recurring feedback. Theme counts can overlap.','The matching-review table supplies evidence; select a row to read the full comment.','Read matching written reviews opens Reviews with the relevant context.'],url='dashboard Customer Voice page'),
 dict(id='reviews',section=9,title='Find and select an individual review',source='reviews-table.png',crop=None,boxes=[],keys=['Apply the intended timeframe and filters on Reviews; other pages can have different saved date ranges.','Select a review row once to inspect it. Select it again to clear that selection.'],url='dashboard Reviews page'),
 dict(id='review-detail',section=9,title='Read the full selected review and retain its provenance',source='review-detail.png',crop=None,boxes=[],keys=['Read the selected comment rather than relying on the rating alone.','Keep its source identity, retailer, product and date basis when preparing an insight.'],url='dashboard Reviews page selected review example'),
 dict(id='insights',section=10,title='Read themes as evidence signals and follow them to reviews',source='insights.png',crop=[280,180,1280,600],boxes=[(286,194,1260,149),(286,492,1260,275)],keys=['Confirm the retailer, competitor and date selection.','Investigate a recurring theme and read the corresponding review evidence before drawing a conclusion.'],url='dashboard Insights page'),
 dict(id='reporting',section=11,title='Build a report from the sealed reporting release',source='reporting.png',crop=[350,165,950,650],boxes=[(425,324,780,119),(425,540,780,225)],keys=['Confirm the database is ready and note its release.','Choose dates, one competitor and retailers. Preview before creating PDF and CSV.'],url='https://kidde-intelligence-reporting.truepoint-co-5031.chatgpt.site'),
 dict(id='downloads',section=11,title='Download the report and its calculation record',source='report-downloads.png',crop=None,boxes=[],keys=['The PDF is the formatted deliverable; CSV provides the results table.','Keep the calculation record with the delivered file so the result can be reproduced.'],url='private reporting site results section'),
 dict(id='repository',section=20,title='Find the correct repository areas',source='github-repository.png',crop=[0,20,1654,715],boxes=[(416,55,106,45),(284,606,430,31),(284,378,430,31)],keys=['Actions shows executions and results.','The isolated weekly runtime is under tools/provider_runtime.','The current operating walkthrough is under docs; older root instructions may describe a different deployment stage.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-'),
 dict(id='actions',section=12,title='Choose the active workflow and distinguish validation from collection',source='github-actions.png',crop=[5,105,1620,330],boxes=[(10,190,292,41),(1445,122,125,38),(370,283,1240,144)],keys=['Choose Kidde prepaid provider capture. The legacy browser workflow is manual only.','Run workflow opens the settings panel. Opening the panel does not start a job.','Open a specific run to see its mode, summary and artifacts. Green validation does not establish successful acquisition.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/workflows/kidde-provider-weekly.yml'),
 dict(id='run-form',section=12,title='Run validation before any paid capture',source='github-run-form.png',crop=[1237,155,337,337],boxes=[(1255,198,115,38),(1255,248,295,65),(1255,348,297,43),(1427,435,124,41)],keys=['Use main unless a reviewed branch is intentionally under test.','Leave the prepaid checkbox off for validation only.','Choose one provider route when diagnosing it.','Submit once. Do not use another run to clear an unresolved outcome.'],url='GitHub provider workflow manual run panel'),
 dict(id='run-summary',section=17,title='Interpret a red run using its actual source disposition',source='github-run-summary.png',crop=[350,300,1250,495],boxes=[(369,600,1210,176)],keys=['Read the job summary before treating a red run as no data.','This real example captured three schema-valid feeds but stayed partial because the observations were unqualified and Walmart was held.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/43266759995'),
 dict(id='job-log',section=17,title='Find the failed step and read the exact message',source='github-job-log.png',crop=[365,429,1265,253],boxes=[(378,434,1237,112),(377,550,1237,117)],keys=['Tests, capture and evidence preservation can pass independently.','Expand the first red step and read its message. In this example, the final disposition deliberately prevents an unqualified success claim.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/actions/runs/43266759995/job/131352284210'),
 dict(id='artifacts',section=17,title='Preserve the evidence before trying to fix a run',source='github-artifacts.png',crop=None,boxes=[],keys=['Download the run artifact and preserve its original files and hashes.','Read provider_run_report.json and each route audit before changing code. Archive before the 30-day artifact retention expires.'],url='GitHub pilot run Artifacts section'),
 dict(id='checkpoint',section=17,title='Check dispatch state without editing the budget',source='github-checkpoint.png',crop=[375,345,750,220],boxes=[(447,419,255,42),(447,498,245,62)],keys=['Each request reserves units before network activity. captured means a response was retained; dispatching without a verified outcome requires reconciliation.','Compare reported charge, HTTP status and schema result. Never delete attempts or reset the branch to unblock a run.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/blob/weekly-provider-state/provider-credit-state.json'),
 dict(id='secrets',section=18,title='Verify secret names without revealing their values',source='github-secrets.png',crop=[350,115,1130,585],boxes=[],keys=['Settings → Secrets and variables → Actions shows the two approved repository secret names.','A missing or expired credential requires the authorized account owner. Never paste a key into code, chat, logs or screenshots.'],url='https://github.com/Alex-Cunningham/Kidde-intelligence-hub-/settings/secrets/actions'),
 dict(id='scaling',section=16,title='Fix the reading scale before diagnosing the data',source='reading-scale.png',crop=[70,45,775,365],boxes=[(282,85,155,125)],keys=['Use Zoom → Fit to width for ordinary reading. Use Fit to page to see the whole canvas.','Reset to default clears unintended report selections. A disabled Reset indicates the author’s saved default is already active.'],url='Power BI Viewing ribbon Zoom menu'),
]


# Focused crops keep the on-screen labels readable in Word.
for f in FIGURES:
 if f['id']=='products':
  f['crop']=[280,266,1280,203];f['boxes']=[(595,280,635,44),(1250,280,300,44),(290,417,1260,46)]
 if f['id']=='reporting':
  f['crop']=[250,290,1150,505];f['boxes']=[(255,305,1145,125),(279,537,1096,232)]
 if f['id']=='downloads':
  f['crop']=[270,8,1110,405];f['boxes']=[(280,100,240,38),(540,100,145,38)]
 if f['id']=='repository':
  f['crop']=[215,52,925,765];f['boxes']=[(424,55,101,43),(225,775,895,38),(225,488,895,39)]
 if f['id']=='voice':
  f['crop']=[280,128,1280,425];f['boxes']=[(291,128,1258,120),(291,264,1258,35),(291,309,1258,240)]
  f['keys']=[f['keys'][0],f['keys'][2],f['keys'][1]]
 if f['id']=='reviews':
  f['crop']=[285,365,1275,417];f['boxes']=[(297,437,1233,40),(297,476,1233,38)]
 if f['id']=='review-detail':
  f['crop']=[285,488,1275,350];f['boxes']=[(294,498,710,146),(294,769,1252,61)]
  f['keys']=['The full-feedback card shows the selected comment. This historical example is a navigation demonstration, not a new 2026 observation.','The footer describes the selected retailer, date and observation count. Scroll in the blank page margin to reach this card; scrolling over the table moves its rows.']
 if f['id']=='artifacts':
  f['crop']=[365,570,1266,220];f['boxes']=[(378,718,575,58),(988,718,578,58)]
 if f['id']=='secrets':
  f['crop']=[203,540,1235,257];f['boxes']=[(210,727,266,69),(515,631,919,95)]
 if f['id']=='compare-review-links':
  f['crop']=[280,483,1280,380];f['boxes']=[(291,703,603,51),(946,703,604,51)]
 if f['id']=='insights':
  f['crop']=[280,275,1280,548];f['boxes']=[(289,280,1259,47),(289,489,1259,49),(289,567,1259,244)]
  f['keys']=['Match the retailer, product and category scope to the business question.','Choose the brand and theme, then confirm the selected population.','Use recurring themes as investigation leads. Open the corresponding reviews before claiming a cause.']

def compose(f):
 source=ASSETS/f['source']
 if not source.exists():raise FileNotFoundError(source)
 iw,ih=Image.open(source).size
 crop=f['crop'] or [0,0,iw,ih]
 x,y,w,h=crop
 assert min(x,y)>=0 and x+w<=iw and y+h<=ih,(f['id'],crop,iw,ih)
 output=BytesIO();pad=28;c=canvas.Canvas(output,pagesize=(w+2*pad,h+2*pad));c.translate(pad,pad);c.saveState();p=c.beginPath();p.rect(0,0,w,h);c.clipPath(p,stroke=0,fill=0)
 c.drawImage(ImageReader(str(source)),-x,h+y-ih,width=iw,height=ih)
 c.restoreState();c.setStrokeColorRGB(.77,.05,.12);c.setLineWidth(4)
 for i,(bx,by,bw,bh) in enumerate(f['boxes'],1):
  c.rect(bx-x,h-(by-y)-bh,bw,bh,stroke=1,fill=0)
  # The number is a document annotation, not part of the application's UI.
  cx=bx-x+14;cy=h-(by-y)+2;c.setFillColorRGB(.77,.05,.12);c.circle(cx,cy,19,stroke=0,fill=1);c.setFillColorRGB(1,1,1);c.setFont('Helvetica-Bold',25);c.drawCentredString(cx,cy-8,str(i))
 c.showPage();c.save();pdf=OUT/(f['id']+'.pdf');pdf.write_bytes(output.getvalue())
 doc=pdfium.PdfDocument(pdf);im=doc[0].render(scale=1.5).to_pil();im.save(OUT/(f['id']+'.png'));doc.close()
 return {'id':f['id'],'source':f['source'],'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'figure_sha256':hashlib.sha256((OUT/(f['id']+'.png')).read_bytes()).hexdigest(),'crop':crop,'vector_highlight_count':len(f['boxes']),'url':f['url']}
if __name__=='__main__':
 manifest=[compose(f) for f in FIGURES];(ASSETS/'figure-provenance.json').write_text(json.dumps(manifest,indent=2)+'\n');print('Composed',len(manifest),'figures from retained screenshots.')
