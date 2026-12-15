import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
spec=importlib.util.spec_from_file_location('hub',ROOT/'tools/team_handover/hub.py')
hub=importlib.util.module_from_spec(spec);spec.loader.exec_module(hub)

class PortableHandoverTests(unittest.TestCase):
    def test_clean_copy_doctor_needs_no_home_credentials_or_original_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)/'different-machine'
            for part in ['tools/team_handover','tools/provider_runtime/config','.agents/skills','docs/handover']:
                shutil.copytree(ROOT/part,root/part)
            result=subprocess.run([sys.executable,str(root/'tools/team_handover/hub.py'),'doctor'],cwd=tmp,env={'PATH':os.defpath,'HOME':tmp},capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
            data=json.loads(result.stdout)
            self.assertTrue(data['paid_collection_paused'])
            self.assertTrue(data['amazon_paused'])
            self.assertFalse(data['live_end_to_end_ready'])
            self.assertFalse(data['transfer_complete'])
            self.assertEqual(len(data['repo_skills']),3)
    def test_historical_backup_matches_manifest(self):
        manifest=json.loads((ROOT/'docs/handover/assets.json').read_text())
        archive=next(x for x in manifest['assets'] if x['name']=='Historical Power BI recovery package')
        for item in archive['files']:
            p=ROOT/item['path']
            self.assertEqual(p.stat().st_size,item['bytes'])
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),item['sha256'])
    def test_skill_files_and_portable_sources_do_not_pin_original_mac(self):
        paths=list((ROOT/'.agents/skills').rglob('*'))+[ROOT/'tools/team_handover/hub.py',ROOT/'tools/support_service/bridge/install-launch-agent.py',ROOT/'tools/support_service/bridge/listener.mjs']
        for p in paths:
            if p.is_file():self.assertNotIn('/Users/millicenthillson',p.read_text(),str(p))
    def test_no_secret_or_live_state_shipped_in_support_source(self):
        for name in ['.secrets','.bridge-state','node_modules']:
            self.assertFalse((ROOT/'tools/support_service'/name).exists())
        self.assertFalse((ROOT/'tools/support_service/scripts/publish-source.py').exists())

if __name__=='__main__':unittest.main()
