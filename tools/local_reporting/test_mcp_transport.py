"""Exercise the real local stdio protocol against a synthetic sealed fixture."""
import asyncio,json,os,sys,tempfile,unittest
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client
from report_engine import build_snapshot,sha

class MCPTransportTests(unittest.TestCase):
 def test_protocol_and_export_without_any_external_snapshot(self):
  asyncio.run(self.exercise())
 async def exercise(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp)
   rows=[{'ObservationKey':f'test-{i}','Brand':'Kidde','Retailer':'Target','SourceListing':'fixture-only','SourceDate':'2026-10-01','Rating':star,'ReviewText':'Synthetic test text','Month':'2026-10','ProductClass':'SMOKE'} for i,star in enumerate([5,1])]
   source=root/'source.json';source.write_text(json.dumps(rows));snapshot=root/'fixture.sqlite3'
   build_snapshot(source,snapshot,sha(source),'synthetic-test-only')
   env=dict(os.environ,KIDDE_REPORT_SNAPSHOT=str(snapshot),KIDDE_REPORT_OUTPUT_ROOT=str(root/'reports'))
   params=StdioServerParameters(command=sys.executable,args=[str(Path(__file__).with_name('report_mcp.py'))],env=env)
   async with stdio_client(params) as (read,write):
    async with ClientSession(read,write) as session:
     await session.initialize();tools=await session.list_tools();self.assertEqual({t.name for t in tools.tools},{'reporting_status','preview_report','create_report'})
     status=await session.call_tool('reporting_status',{});self.assertFalse(status.isError)
     request={'start':'2026-10-01','end':'2026-10-31','brands':['Kidde'],'retailers':['Target']}
     result=await session.call_tool('preview_report',{'conditions':request});self.assertFalse(result.isError)
     data=result.structuredContent or json.loads(result.content[0].text)
     self.assertEqual(data['overall']['total_ratings'],2);self.assertEqual(data['overall']['rating_score'],3)
     created=await session.call_tool('create_report',{'conditions':request});self.assertFalse(created.isError)
     self.assertTrue(Path((created.structuredContent or json.loads(created.content[0].text))['pdf']).is_file())
     bad=await session.call_tool('preview_report',{'conditions':dict(request,rating_score=4.5)});self.assertTrue(bad.isError)
     self.assertEqual(sha(snapshot),json.loads(snapshot.with_suffix('.manifest.json').read_text())['database_sha256'])

if __name__=='__main__':unittest.main()
