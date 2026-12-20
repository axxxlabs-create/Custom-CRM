import os,tempfile,unittest
from pathlib import Path
from werkzeug.security import generate_password_hash
from app import create_app,connect
class CRMTest(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.path=Path(self.tmp.name)/'test.sqlite';os.environ['AXCRM_DATA']=self.tmp.name
  self.app=create_app({'TESTING':True,'DATABASE':str(self.path),'SECRET_KEY':'testing-only'})
  with connect(self.path) as db:
   db.execute('INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)',('Admin','admin@example.com',generate_password_hash('test-password-123'),'admin'))
   db.execute('INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)',('Sales','sales@example.com',generate_password_hash('test-password-123'),'sales'))
  self.client=self.app.test_client()
 def tearDown(self):self.tmp.cleanup()
 def post(self,path,**data):
  with self.client.session_transaction() as s: data['csrf']=s['csrf']
  return self.client.post(path,data=data)
 def login(self,email='admin@example.com'):
  self.client.get('/login');r=self.post('/login',email=email,password='test-password-123');self.assertEqual(r.status_code,302)
 def test_workflow(self):
  self.login();self.assertEqual(self.client.get('/').status_code,200)
  r=self.post('/records/leads/new',name='Northwind',stage='Qualified',value='1000',email='lead@example.com');self.assertEqual(r.status_code,302)
  self.assertEqual(self.client.get(r.location).status_code,200)
  self.assertEqual(self.post('/leads/1/convert').status_code,302)
  self.assertEqual(self.post('/leads/1/convert').status_code,302)
  self.assertEqual(self.post('/records/projects/new',name='Website',customer_id='1',status='Active',due='2026-12-01').status_code,302)
  self.assertEqual(self.post('/records/tasks/new',name='Build',project_id='1',status='Todo').status_code,302)
  self.assertEqual(self.post('/records/tickets/new',name='Support',customer_id='1',status='Open',priority='Normal').status_code,302)
  self.assertEqual(self.post('/tickets/1/comment',body='Working on it').status_code,302)
  for x in ['customers','leads','projects','tasks','tickets']:
   self.assertEqual(self.client.get('/records/'+x).status_code,200)
   self.assertEqual(self.client.get('/records/'+x+'/1').status_code,200)
   self.assertEqual(self.client.get('/records/'+x+'/1/edit').status_code,200)
  self.assertIn(b'Working on it',self.client.get('/records/tickets/1').data)
  self.assertEqual(len(self.client.get('/api/v1/customers').json),1)
  self.assertIn(b'Northwind',self.client.get('/export/customers.csv').data)
  self.assertEqual(self.client.get('/audit').status_code,200)
  self.assertEqual(self.client.get('/users').status_code,200)
  self.assertEqual(self.post('/records/customers/1/delete').status_code,302)
  self.assertEqual(len(self.client.get('/api/v1/customers').json),1)
 def test_roles_and_csrf(self):
  self.assertEqual(self.client.get('/api/v1/customers').status_code,401)
  self.login('sales@example.com')
  self.assertEqual(self.client.get('/users').status_code,403)
  self.assertEqual(self.client.get('/records/tickets').status_code,403)
  self.assertEqual(self.client.post('/records/customers/new',data={'name':'Unauthorized'}).status_code,400)
  self.assertEqual(self.post('/records/customers/new',name='Approved').status_code,302)
  self.assertEqual(self.post('/records/customers/1/delete').status_code,403)
  self.assertEqual(self.post('/records/projects/new',name='No').status_code,403)
 def test_validation_and_export(self):
  self.login()
  self.assertEqual(self.post('/records/leads/new',name='Bad',stage='New',value='NaN').status_code,200)
  self.assertEqual(self.post('/records/customers/new',name='=1+1').status_code,302)
  self.assertIn(b"'=1+1",self.client.get('/export/customers.csv').data)
  self.assertEqual(self.post('/records/projects/new',name='Invalid',customer_id='99',status='Active').status_code,200)
  self.assertEqual(self.post('/records/customers/1/edit',name='Edited').status_code,302)
  self.assertEqual(self.client.get('/api/v1/customers/1').json['name'],'Edited')
if __name__=='__main__':unittest.main()
