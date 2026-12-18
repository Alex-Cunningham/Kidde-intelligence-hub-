import importlib.util,json,tempfile,unittest,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('contract',ROOT/'tools/team_handover/setup_contract.py');c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class CurrentSetupContractTests(unittest.TestCase):
 def test_word_prompt_matches_both_github_sources(self):
  body=(ROOT/'docs/handover/CODEX_SETUP_PROMPT.txt').read_text();self.assertEqual(c.word_prompt(ROOT/'docs/operating_manual/Kidde_Intelligence_Hub_Operating_Manual.docx'),body);self.assertIn('```text\n'+body+'```',(ROOT/'CODEX_SETUP_PROMPT.md').read_text())
 def test_exact_handoff_message_matches_word_and_markdown(self):
  text=(ROOT/'HANDOFF.md').read_text().replace('**','').replace('`','');plain='\n'.join(line.rstrip() for line in text.splitlines())+'\n';self.assertEqual(plain,(ROOT/'docs/handover/HANDOFF_MESSAGE.txt').read_text());self.assertEqual(plain,c.word_prompt(ROOT/'docs/operating_manual/Kidde_Intelligence_Hub_Operating_Manual.docx','exact_handoff_message_text'))
 def test_bookmark_required_and_unique(self):
  for xml in ['<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"/>','<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'+('<w:p><w:bookmarkStart w:name="exact_codex_setup_prompt_text"/></w:p>'*2)+'</w:document>']:
   with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp)/'bad.docx'
    with zipfile.ZipFile(p,'w') as z:z.writestr('word/document.xml',xml)
    with self.assertRaises(ValueError):c.word_prompt(p)
 def test_sealed_published_prompt_and_sop_are_required(self):
  index=json.loads((ROOT/'docs/handover/setup-prompt-index.json').read_text())
  with tempfile.TemporaryDirectory() as tmp:
   d=Path(tmp)
   for item in index['files']:
    src=ROOT/'docs/handover/CODEX_SETUP_PROMPT.txt' if item['file']==index['prompt_file'] else ROOT/'docs/handover/HANDOFF_MESSAGE.txt' if item['file']==index.get('handoff_file') else ROOT/'docs/operating_manual/Kidde_Intelligence_Hub_Operating_Manual.docx';(d/item['file']).write_bytes(src.read_bytes())
   self.assertTrue(c.verify_prompt(ROOT,d,index)['github_plain_text_markdown_and_word_identical'])
   (d/index['prompt_file']).write_text('changed')
   with self.assertRaises(ValueError):c.verify_prompt(ROOT,d,index)
if __name__=='__main__':unittest.main()
