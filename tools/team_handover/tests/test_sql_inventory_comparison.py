"""Reject partial or corrupted restore proofs without contacting any service."""
import copy,importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('sql_compare',Path(__file__).resolve().parents[1]/'sql/compare_inventory.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def fixture():
 d={k:[] for k in m.SCHEMA_KEYS};d.update(data_fingerprints_requested=True,identity={'snapshot_isolation':'ON'},tables=[{'schema_name':'dbo','table_name':'reviews','object_id':41,'exact_rows':2}],columns=[{'column_name':'review_text','data_type':'nvarchar'}],database_settings=[{'name':'source','collation_name':'same'}],fingerprints=[{'schema':'dbo','table':'reviews','rows':2,'columns':['review_text'],'excluded_columns':[],'sha256':'a'*64}]);return d
class SqlComparisonTests(unittest.TestCase):
 def test_restore_accepts_only_database_name_and_engine_object_id_changes(self):
  a=fixture();b=copy.deepcopy(a);b['tables'][0]['object_id']=72;b['database_settings'][0]['name']='new';self.assertTrue(m.compare(a,b,True)['verified']);self.assertFalse(m.compare(a,b,False)['verified'])
 def test_same_counts_with_corrupted_data_fail(self):
  a=fixture();b=copy.deepcopy(a);b['fingerprints'][0]['sha256']='b'*64;self.assertFalse(m.compare(a,b,True)['verified'])
 def test_missing_and_duplicate_fingerprints_fail_closed(self):
  for fingerprints in [[],fixture()['fingerprints']*2]:
   a=fixture();b=copy.deepcopy(a);b['fingerprints']=fingerprints
   with self.assertRaises(ValueError):m.compare(a,b,True)
 def test_constraints_and_identity_changes_fail(self):
  for key in ['checks','foreign_keys','identity_columns','permissions']:
   a=fixture();b=copy.deepcopy(a);b[key]=[{'unexpected':'difference'}];self.assertFalse(m.compare(a,b,True)['verified'])
 def test_principal_exception_is_explicit_exact_and_still_not_a_login(self):
  a=fixture();a['principals']=[{'name':'old','type_desc':'EXTERNAL_USER'}];b=copy.deepcopy(a);b['principals']=[{'name':'old','type_desc':'SQL_USER'}]
  exception={'source':a['principals'][0],'target':b['principals'][0],'reason':'Preserved non-login metadata','login_ready':False}
  self.assertFalse(m.compare(a,b,True)['verified']);r=m.compare(a,b,True,[exception]);self.assertTrue(r['verified']);self.assertFalse(r['external_identity_binding_verified'])
  b['permissions']=[{'unexpected':'grant'}];self.assertFalse(m.compare(a,b,True,[exception])['verified'])
  exception['target']={'name':'different'}
  with self.assertRaises(ValueError):m.compare(a,b,True,[exception])
 def test_only_catalog_proven_system_names_can_differ(self):
  a=fixture();a['checks']=[{'name':'generated1','is_system_named':True,'definition':'x>0'}];b=copy.deepcopy(a);b['checks'][0]['name']='generated2';self.assertTrue(m.compare(a,b,True)['verified'])
  b['checks'][0]['definition']='x>=0';self.assertFalse(m.compare(a,b,True)['verified'])
  b=copy.deepcopy(a);b['checks'][0]['name']='different';a['checks'][0]['is_system_named']=False;b['checks'][0]['is_system_named']=False;self.assertFalse(m.compare(a,b,True)['verified'])
 def test_no_consistent_snapshot_or_data_scan_rejected(self):
  for key in ['snapshot','fingerprints']:
   a=fixture();b=copy.deepcopy(a)
   if key=='snapshot':b['identity']['snapshot_isolation']='OFF'
   else:b['data_fingerprints_requested']=False
   with self.assertRaises(ValueError):m.compare(a,b,True)
if __name__=='__main__':unittest.main()
