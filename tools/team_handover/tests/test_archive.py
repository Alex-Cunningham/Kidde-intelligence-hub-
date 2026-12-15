import importlib.util,json,tempfile,unittest,zipfile
from pathlib import Path
p=Path(__file__).resolve().parents[1]/'archive.py';s=importlib.util.spec_from_file_location('kidde_archive',p);a=importlib.util.module_from_spec(s);s.loader.exec_module(a)
class ArchiveTests(unittest.TestCase):
 def test_roundtrip_and_original_preserved(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);src=p/'src';src.mkdir();(src/'evidence.json').write_text('{"Rating":5,"ReviewText":"Fixture"}')
   before=(src/'evidence.json').read_bytes();result=a.bundle({'roots':[{'alias':'evidence','path':str(src)}]},p/'a.zip')
   report=a.verify(p/'a.zip',result['sha256'],p/'restored');self.assertEqual(report['verified_files'],1)
   self.assertEqual((p/'restored/payload/evidence/evidence.json').read_bytes(),before);self.assertEqual((src/'evidence.json').read_bytes(),before)
 def test_secret_hold_does_not_redact_original(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);src=p/'src';src.mkdir();secret='{"access_token":"'+'x'*40+'"}';(src/'private.json').write_text(secret)
   result=a.bundle({'roots':[{'alias':'x','path':str(src)}]},p/'a.zip');self.assertEqual(result['credential_holds'],1);self.assertEqual((src/'private.json').read_text(),secret)
   with zipfile.ZipFile(p/'a.zip') as z:self.assertEqual(z.namelist(),['manifest.json'])
 def test_tamper_rejected_before_extract(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp);(p/'x').write_text('test');result=a.bundle({'roots':[{'alias':'x','path':str(p/'x')}]},p/'a.zip')
   with (p/'a.zip').open('ab') as f:f.write(b'tamper')
   with self.assertRaisesRegex(ValueError,'SHA-256'):a.verify(p/'a.zip',result['sha256'],p/'out')
   self.assertFalse((p/'out').exists())
 def test_path_escape_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'bad.zip'
   with zipfile.ZipFile(p,'w') as z:z.writestr('../escape','bad');z.writestr('manifest.json','{}')
   with self.assertRaisesRegex(ValueError,'Unsafe'):a.verify(p,a.sha(p))
if __name__=='__main__':unittest.main()
