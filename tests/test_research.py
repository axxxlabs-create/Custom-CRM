import os,tempfile,unittest
from unittest.mock import patch
from app import create_app,connect
import research as r

class ResearchTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env=patch.dict(os.environ,{'AXCRM_DATA':tmp.name},clear=True)
        env.start()
        self.addCleanup(env.stop)
        app=create_app({'TESTING':True})
        self.db=connect(app.config['DATABASE'])
        self.addCleanup(self.db.close)
        self.db.executescript("""
        INSERT INTO users VALUES(1,'A','a','x','admin',1);
        INSERT INTO customers(id,name) VALUES(1,'C');
        INSERT INTO projects(id,name,customer_id,status) VALUES(1,'P',1,'Active');
        """)
        self.client=app.test_client()
        with self.client.session_transaction() as s:
            s['uid']=1
            s['csrf']='test'
        self.form=dict(csrf='test',action='add',url='https://example.org/',goal='Improve booking',terms='book',hours='1',depth='1',threshold='70')
        self.client.post('/research',data=self.form)
    def test_scan(self):
        def fetch(url,robots=False):
            if robots: return 'User-agent: *\nAllow: /'
            return '<script>ignore</script>Book a visit online <a href="/info">visit</a><a href="https://other.org">Other</a>'
        with patch.object(r,'fetch',side_effect=fetch),patch.object(r.time,'sleep'):
            r.tick(self.db)
            self.db.execute('UPDATE watches SET due=0')
            r.tick(self.db)
        rows=self.db.execute('select * from findings').fetchall()
        self.assertEqual(len(rows),2)
        self.assertNotIn('ignore',rows[0]['quote'])
        for path in ('/','/research'):
            self.assertIn(b'Matched terms',self.client.get(path).data)
        task=dict(action='task',id=1,csrf='test',project=1)
        self.assertEqual(self.client.post('/research',data=task).status_code,302)
        self.assertEqual(self.client.post('/research',data=task).status_code,409)
        self.assertEqual(self.db.execute('select count(*) from tasks').fetchone()[0],1)
    def test_permissions(self):
        self.assertEqual(self.client.post('/research',data={}).status_code,400)
        for role,status in [('sales',200),('marketing',200),('support',403)]:
            with self.db:self.db.execute('update users set role=?',(role,))
            self.assertEqual(self.client.get('/research').status_code,status)
            self.assertEqual(self.client.post('/research',data=self.form).status_code,403)
    def test_limits(self):
        for url in ['http://example.org','https://user@x','https://127.0.0.1','https://[::1]','https://169.254.169.254']:
            with self.assertRaises(ValueError): r.fetch(url)
        with patch.object(r,'fetch',return_value='User-agent: *\nDisallow: /') as fetch:
            r.tick(self.db)
            self.assertEqual(fetch.call_count,1)
        self.assertIn('Blocked',self.db.execute('select state from watches').fetchone()[0])
    def test_ai(self):
        os.environ.update(RESEARCH_ENDPOINT='http://localhost',RESEARCH_MODEL='test')
        page='Book a visit online<a href="/a">a</a><a href="/b">b</a>'
        item=dict(score=89,quote='Book a visit online',summary='Online',adjustment='Measure bookings')
        for valid in [True,False]:
            if not valid:item['quote']='Invented findings'
            with patch.object(r,'model',side_effect=[dict(index=1),item]):
                _,links,res,bad=r.evaluate(self.form,self.form['url'],page)
                self.assertEqual(links[0],'https://example.org/b')
                self.assertEqual(bad,not valid)
                self.assertEqual(res[0],89 if valid else 100)
    def test_delivery(self):
        os.environ.update(SMTP_TO='test@example.org',NTFY_TOPIC='test')
        with patch.object(r,'fetch',side_effect=['','book now']),patch.object(r.time,'sleep'),patch.object(r,'send',side_effect=[RuntimeError(),None]):
            r.tick(self.db)
        self.assertEqual(sorted(x[0] for x in self.db.execute('select state from deliveries')),['Pending','Sent'])
        with self.db:self.db.execute('update deliveries set due=0')
        with patch.object(r,'send') as send:
            r.deliver(self.db)
            self.assertEqual(send.call_count,1)
    def test_transports(self):
        os.environ.update(SMTP_HOST='smtp.example.org',SMTP_USER='test',SMTP_PASSWORD='dummy',
            SMTP_FROM='a@example.org',SMTP_TO='b@example.org',NTFY_TOPIC='private',NTFY_TOKEN='dummy',
            NTFY_SERVER='https://push.example.org/')
        row=dict(score=80,method='AI',summary='Test',quote='Book a visit online',adjustment='Try',url=self.form['url'])
        with patch.object(r.smtplib,'SMTP_SSL') as server,patch.object(r,'post') as post:
            r.send('email',row)
            r.send('mobile',row)
            msg=server.return_value.__enter__.return_value.send_message.call_args.args[0]
            self.assertIn(row['quote'],msg.get_content())
            self.assertIn(row['url'],post.call_args.args[1]['message'])
