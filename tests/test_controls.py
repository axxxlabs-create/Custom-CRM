import os,tempfile,unittest,stat
from unittest.mock import patch
from app import create_app,connect
import research as r
import controls as c

class ControlsTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        environ=patch.dict(os.environ,{'AXCRM_DATA':tmp.name},clear=True)
        environ.start()
        self.addCleanup(environ.stop)
        app=create_app({'TESTING':True})
        self.db=connect(app.config['DATABASE'])
        self.addCleanup(self.db.close)
        self.db.executescript("""
        INSERT INTO users VALUES(1,'Admin','admin','x','admin',1);
        INSERT INTO watches(url,goal,terms,hours,depth,threshold) VALUES('https://example.org/','Bookings','book',12,1,75);
        """)
        self.web=app.test_client()
        self.path='/research/settings'
        with self.web.session_transaction() as s:
            s['uid']=1
            s['csrf']='ok'
        self.ai=dict(RESEARCH_ENDPOINT='http://localhost:11434/v1/chat/completions',RESEARCH_MODEL='judge',GUIDE_MODEL='guide',RESEARCH_KEY='sensitive-value')
        self.mobile=dict(NTFY_SERVER='https://push.example.org/',NTFY_TOPIC='alerts',NTFY_TOKEN='sensitive-value')
        self.email=dict(SMTP_HOST='smtp.example.org',SMTP_PORT='465',SMTP_FROM='from@example.org',SMTP_USER='test',SMTP_PASSWORD='sensitive-value',SMTP_TO='to@example.org')
    def post(self,group,action='save',**kw):
        return self.web.post(self.path,data=dict(group=group,action=action,csrf='ok',**kw),follow_redirects=True)
    def test_admin(self):
        self.assertEqual(self.web.get(self.path).status_code,200)
        self.assertEqual(self.web.post(self.path).status_code,400)
        for role in ('marketing','sales','projects','support'):
            with self.db:self.db.execute('UPDATE users SET role=?',(role,))
            self.assertEqual(self.web.get(self.path).status_code,403)
            self.assertEqual(self.post('ai',**self.ai).status_code,403)
    def test_model(self):
        self.assertNotIn(b'sensitive-value',self.post('ai',**self.ai).data)
        self.assertEqual(stat.S_IMODE(c.location(self.db).stat().st_mode),0o600)
        self.ai['RESEARCH_KEY']=''
        self.post('ai',**self.ai)
        with patch.object(r,'model',side_effect=[{'index':0},{'score':90,'quote':'Booking is available online.'}]) as m:
            self.assertIn(b'valid test responses',self.post('ai','test').data)
            self.assertEqual([call.args[0] for call in m.call_args_list],['guide','judge'])
        self.assertEqual(c.read(self.db)['ai']['values']['RESEARCH_KEY'],'sensitive-value')
        self.ai['RESEARCH_ENDPOINT']='https://another.example.org/v1/chat/completions'
        self.post('ai',**self.ai)
        self.assertEqual(c.read(self.db)['ai']['values']['RESEARCH_KEY'],'')
        with patch.object(r,'model',side_effect=RuntimeError('sensitive-value')):
            result=self.post('ai','test').data
            self.assertIn(b'check failed',result)
            self.assertNotIn(b'sensitive-value',result)
    def test_channels(self):
        for name in ('email','mobile'):
            self.assertNotIn(b'sensitive-value',self.post(name,**getattr(self,name)).data)
            with patch.object(r,'send') as send:
                self.assertEqual(self.post(name,'test').status_code,400)
                send.assert_not_called()
                self.assertIn(b'Test accepted',self.post(name,'test',confirm='yes').data)
                send.assert_called_once()
        self.assertNotIn(b'sensitive-value',open_db(self.db))
    def test_worker_reload(self):
        os.environ['SMTP_TO']='original@example.org'
        self.post('email',**self.email)
        with patch.object(r,'process',side_effect=lambda db:self.assertEqual(r.ENV.get('SMTP_TO'),'to@example.org')):
            r.tick(self.db)
        self.assertIn(b'Pass finished',self.web.get(self.path).data)
        self.post('email','disable')
        with c.runtime(self.db):self.assertNotIn('email',r.channels())
        self.post('email','reset')
        with c.runtime(self.db):self.assertEqual(r.ENV.get('SMTP_TO'),'original@example.org')
    def test_schedule(self):
        args=dict(id=1,hours=5,threshold=80,depth=2,goal='Check',terms='book',url='https://example.org/one')
        with patch.object(c,'time') as clock:
            clock.time.return_value=1000
            self.post('source',**args)
            self.assertEqual(self.db.execute('SELECT due FROM watches').fetchone()[0],19000)
            self.assertIn(b'Interval forecast',self.post('source','preview',id=1).data)
        with patch.object(r.time,'sleep'),patch.object(r,'fetch',side_effect=['','<p>book</p>']),patch.object(r,'send') as send:
            self.assertIn(b'Fetched 1 text',self.post('source','scrape',id=1).data)
            send.assert_not_called()
        self.assertEqual(self.db.execute('SELECT count(*) FROM findings').fetchone()[0],0)
        args['hours']=0
        self.assertIn(b'Check required',self.post('source',**args).data)
    def test_recipient_change(self):
        self.post('email',**self.email)
        with patch.object(r,'fetch',side_effect=['','book now']),patch.object(r.time,'sleep'),patch.object(r,'send',side_effect=RuntimeError()):
            r.tick(self.db)
        self.email['SMTP_TO']='new@example.org'
        self.post('email',**self.email)
        with self.db:self.db.execute('UPDATE deliveries SET due=0')
        with patch.object(r,'send') as send:
            r.tick(self.db)
            send.assert_not_called()
        self.assertEqual(self.db.execute('SELECT state FROM deliveries').fetchone()[0],'Held')

    def test_loopback(self):
        import threading,json
        from http.server import HTTPServer,BaseHTTPRequestHandler
        models=[]
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def do_POST(self):
                payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                models.append(payload['model'])
                result={'index':0} if payload['model']=='guide' else {'score':90,'quote':'Booking is available online.'}
                self.send_response(200)
                self.end_headers()
                self.wfile.write(json.dumps({'choices':[{'message':{'content':json.dumps(result)}}]}).encode())
        with HTTPServer(('127.0.0.1',0),Handler) as service:
            threading.Thread(target=service.serve_forever,daemon=True).start()
            try:
                self.ai['RESEARCH_ENDPOINT']=f'http://127.0.0.1:{service.server_port}/v1/chat/completions'
                self.post('ai',**self.ai)
                self.assertIn(b'valid test responses',self.post('ai','test').data)
                self.assertEqual(models,['guide','judge'])
            finally: service.shutdown()

    def test_invalid(self):
        self.mobile['NTFY_SERVER']='http://push.example.org/'
        self.email['SMTP_TO']='one@example.org\nBcc: bad'
        self.ai['RESEARCH_ENDPOINT']='https://user:pass@example.org/'
        for name in ('email','mobile','ai'):
            self.assertIn(b'Check required',self.post(name,**getattr(self,name)).data)
        self.assertEqual(c.read(self.db),{})

def open_db(db):
    from pathlib import Path
    return Path(db.execute('PRAGMA database_list').fetchone()[2]).read_bytes()
