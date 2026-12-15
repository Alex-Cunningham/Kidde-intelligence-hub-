"""Local stdio MCP facade. Remote hosting and OAuth are deliberately not enabled."""
import json,os,uuid
from pathlib import Path
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from report_engine import load_snapshot,run_report,export_report,BRANDS,APPROVED,THEMES
mcp=FastMCP('Kidde release reporting')

def configured():
    snapshot=os.environ.get('KIDDE_REPORT_SNAPSHOT')
    if not snapshot: raise ValueError('Administrator must configure KIDDE_REPORT_SNAPSHOT')
    return load_snapshot(snapshot)

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=False))
def reporting_status()->dict:
    """Return the sealed dataset version and supported filters. No live SQL or source requests."""
    rows,meta,seal=configured()
    return {'release':meta,'seal':seal,'brands':list(BRANDS),'retailers':list(APPROVED),'themes':list(THEMES),
            'categories':sorted({r.get('ProductClass') for r in rows if r.get('ProductClass')}),
            'models':sorted({r.get('Model') for r in rows if r.get('Model')}),
            'min_date':min(r['SourceDate'] for r in rows),'max_date':max(r['SourceDate'] for r in rows)}

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True,destructiveHint=False,openWorldHint=False))
def preview_report(conditions:dict)->dict:
    """Calculate exact period KPIs by brand/retailer/month/category/listing. No arbitrary SQL, score overrides or raw text."""
    rows,meta,seal=configured();result,_=run_report(rows,meta,seal,conditions);return result

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False,destructiveHint=False,openWorldHint=False))
def create_report(conditions:dict)->dict:
    """Write a new local PDF CSV JSON audit bundle. Reads dataset only. Never overwrites or sends reports."""
    root=os.environ.get('KIDDE_REPORT_OUTPUT_ROOT')
    if not root: raise ValueError('Administrator must configure KIDDE_REPORT_OUTPUT_ROOT')
    rows,meta,seal=configured();result,selected=run_report(rows,meta,seal,conditions)
    output=Path(root).resolve()/('report-'+uuid.uuid4().hex)
    manifest=export_report(result,selected,output)
    return {'pdf':str(output/'report.pdf'),'metrics_csv':str(output/'metrics.csv'),'json':str(output/'report.json'),'manifest':manifest,'overall':result['overall']}

if __name__=='__main__':mcp.run(transport='stdio')
