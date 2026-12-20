import csv, io, os, re, secrets, sqlite3, hmac, argparse, getpass
from pathlib import Path
from datetime import date
from functools import wraps
from flask import Flask, g, session, request, redirect, url_for, render_template, abort, flash, jsonify, Response
from werkzeug.security import generate_password_hash, check_password_hash

ROOT=Path(__file__).resolve().parent
ROLES={'admin','sales','marketing','projects','support'}
SPECS={
'customers':('Customers','Customer',[('name','Name','text',1),('company','Company','text',0),('email','Email','email',0),('phone','Phone','text',0),('owner_id','Owner','users',0),('notes','Notes','textarea',0)],['name','company','email','phone','owner_id'],{'admin','sales','marketing'},{'admin','sales'}),
'leads':('Sales pipeline','Lead',[('name','Lead name','text',1),('company','Company','text',0),('email','Email','email',0),('customer_id','Customer','customers',0),('owner_id','Owner','users',0),('stage','Stage',['New','Qualified','Proposal','Won','Lost'],1),('value','Value (USD)','number',1),('notes','Notes','textarea',0)],['name','company','stage','value','owner_id','customer_id'],{'admin','sales','marketing'},{'admin','sales','marketing'}),
'projects':('Projects','Project',[('name','Project name','text',1),('customer_id','Customer','customers',1),('owner_id','Owner','users',0),('status','Status',['Planned','Active','Blocked','Completed'],1),('due','Due date','date',0),('notes','Description','textarea',0)],['name','customer_id','owner_id','status','due'],{'admin','sales','projects'},{'admin','projects'}),
'tasks':('Tasks','Task',[('name','Task name','text',1),('project_id','Project','projects',1),('owner_id','Assignee','users',0),('status','Status',['Todo','In progress','Done'],1),('due','Due date','date',0),('notes','Description','textarea',0)],['name','project_id','owner_id','status','due'],{'admin','projects'},{'admin','projects'}),
'tickets':('Support tickets','Ticket',[('name','Subject','text',1),('customer_id','Customer','customers',1),('owner_id','Assignee','users',0),('status','Status',['Open','In progress','Resolved','Closed'],1),('priority','Priority',['Low','Normal','High','Urgent'],1),('notes','Description','textarea',0)],['name','customer_id','owner_id','status','priority'],{'admin','support'},{'admin','support'}),
}
SCHEMA="""
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,password TEXT NOT NULL,role TEXT NOT NULL,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS customers(id INTEGER PRIMARY KEY,name TEXT NOT NULL,company TEXT,email TEXT,phone TEXT,owner_id INTEGER REFERENCES users(id),notes TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS leads(id INTEGER PRIMARY KEY,name TEXT NOT NULL,company TEXT,email TEXT,customer_id INTEGER REFERENCES customers(id),owner_id INTEGER REFERENCES users(id),stage TEXT NOT NULL,value REAL NOT NULL DEFAULT 0,notes TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS projects(id INTEGER PRIMARY KEY,name TEXT NOT NULL,customer_id INTEGER NOT NULL REFERENCES customers(id),owner_id INTEGER REFERENCES users(id),status TEXT NOT NULL,due TEXT,notes TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY,name TEXT NOT NULL,project_id INTEGER NOT NULL REFERENCES projects(id),owner_id INTEGER REFERENCES users(id),status TEXT NOT NULL,due TEXT,notes TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY,name TEXT NOT NULL,customer_id INTEGER NOT NULL REFERENCES customers(id),owner_id INTEGER REFERENCES users(id),status TEXT NOT NULL,priority TEXT NOT NULL,notes TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS comments(id INTEGER PRIMARY KEY,ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,user_id INTEGER NOT NULL REFERENCES users(id),body TEXT NOT NULL,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,user_id INTEGER REFERENCES users(id),action TEXT NOT NULL,entity TEXT NOT NULL,record_id INTEGER,created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
CREATE INDEX IF NOT EXISTS idx_tickets_customer ON tickets(customer_id);
CREATE INDEX IF NOT EXISTS idx_projects_customer ON projects(customer_id);
"""
def connect(path):
    db=sqlite3.connect(path, timeout=10); db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON'); db.execute('PRAGMA busy_timeout=10000')
    return db

def create_app(config=None):
    app=Flask(__name__)
    data=Path(os.environ.get('AXCRM_DATA', ROOT/'data')); data.mkdir(parents=True,exist_ok=True,mode=0o700)
    secret=os.environ.get('AXCRM_SECRET')
    if not secret:
        key=data/'secret.key'
        try:
            fd=os.open(key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,'w') as f:f.write(secrets.token_hex(32))
        except FileExistsError:pass
        secret=key.read_text().strip()
    app.config.update(SECRET_KEY=secret,DATABASE=str(data/'crm.sqlite3'),SESSION_COOKIE_HTTPONLY=True,SESSION_COOKIE_SAMESITE='Lax',SESSION_COOKIE_SECURE=os.environ.get('AXCRM_HTTPS')=='1',MAX_CONTENT_LENGTH=1024*1024)
    if config:app.config.update(config)
    with connect(app.config['DATABASE']) as db:db.executescript(SCHEMA)
    def db():
        if 'db' not in g:g.db=connect(app.config['DATABASE'])
        return g.db
    @app.teardown_appcontext
    def close(_):
        if 'db' in g:g.db.close()
    def audit(action,entity,record=None):
        db().execute('INSERT INTO audit(user_id,action,entity,record_id) VALUES(?,?,?,?)',(g.user['id'],action,entity,record))
    @app.before_request
    def guard():
        g.user=db().execute('SELECT id,name,email,role FROM users WHERE id=? AND active=1',(session.get('uid'),)).fetchone()
        if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(32)
        if request.method=='POST' and not hmac.compare_digest(str(request.form.get('csrf','')),session['csrf']):abort(400,'Invalid CSRF token.')
        if request.endpoint not in {'login','static','health'} and not g.user:
            if request.path.startswith('/api/'):return jsonify(error='Authentication required'),401
            return redirect(url_for('login'))
    @app.after_request
    def headers(r):
        r.headers.update({'X-Content-Type-Options':'nosniff','X-Frame-Options':'DENY','Referrer-Policy':'same-origin','Cache-Control':'no-store','Content-Security-Policy':"default-src 'self'; style-src 'self' 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})
        return r
    def spec(entity,write=False):
        if entity not in SPECS:abort(404)
        s=SPECS[entity]
        if g.user['role'] not in s[5 if write else 4]:abort(403)
        return s
    def admin():
        if g.user['role']!='admin':abort(403)
    def record(entity,i):
        r=db().execute(f'SELECT * FROM {entity} WHERE id=?',(i,)).fetchone()
        if not r:abort(404)
        return r
    def options(fields):
        out={}
        for k,_,t,_ in fields:
            if isinstance(t,list):out[k]=[(v,v) for v in t]
            elif t in {'users','customers','projects'}:
                out[k]=[(v['id'],v['name']) for v in db().execute(f'SELECT id,name FROM {t} ORDER BY name')]
        return out
    def validate(fields):
        data={}
        for k,label,t,required in fields:
            v=request.form.get(k,'').strip()
            if required and not v:raise ValueError(label+' is required.')
            if len(v)>(5000 if t=='textarea' else 250):raise ValueError(label+' is too long.')
            if isinstance(t,list):
                if v not in t:raise ValueError('Invalid '+label)
            elif t in {'users','customers','projects'}:
                if v:
                    if not v.isdigit() or not db().execute(f'SELECT 1 FROM {t} WHERE id=?',(v,)).fetchone():raise ValueError('Invalid '+label)
                    v=int(v)
                else:v=None
            elif t=='number':
                from decimal import Decimal,InvalidOperation
                try:
                    val=Decimal(v)
                    if not val.is_finite() or val<0 or val>100000000 or val!=val.quantize(Decimal('.01')):raise ValueError(label+' must be a valid nonnegative currency amount.')
                    v=float(val)
                except (InvalidOperation,ValueError):raise ValueError(label+' must be a valid nonnegative currency amount.')
            elif t=='date' and v:
                try:date.fromisoformat(v)
                except ValueError:raise ValueError('Invalid '+label)
            elif t=='email' and v and not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v):raise ValueError('Invalid email.')
            data[k]=v
        return data
    def listrows(entity,s):
        q=request.args.get('q','').strip()[:250]; status=request.args.get('status','')
        clauses=[]; params=[]
        if q:
            cols=[k for k,_,t,_ in s[2] if t in ('text','textarea','email')]
            clauses.append('('+' OR '.join(f'{k} LIKE ?' for k in cols)+')');params.extend(['%'+q+'%']*len(cols))
        statuskey=next((k for k,_,t,_ in s[2] if k in {'status','stage'}),None)
        if status and statuskey:clauses.append(statuskey+'=?');params.append(status)
        sql=f'SELECT * FROM {entity}'+(' WHERE '+' AND '.join(clauses) if clauses else '')+' ORDER BY id DESC'
        return db().execute(sql,params).fetchall()
    @app.context_processor
    def context():
        nav=[(e,s[0]) for e,s in SPECS.items() if g.user and g.user['role'] in s[4]]
        return {'current_user':g.user,'csrf':session.get('csrf'),'nav':nav}
    @app.get('/health')
    def health():
        db().execute('SELECT 1');return jsonify(status='ok',version='1.2.0')
    @app.route('/login',methods=['GET','POST'])
    def login():
        if request.method=='POST':
            email=request.form.get('email','').strip().lower();pw=request.form.get('password','')
            u=db().execute('SELECT * FROM users WHERE email=? AND active=1',(email,)).fetchone()
            if u and len(pw)<=256 and check_password_hash(u['password'],pw):
                session.clear();session['uid']=u['id'];session['csrf']=secrets.token_urlsafe(32);return redirect('/')
            flash('Invalid email or password.','error')
        return render_template('login.html')
    @app.post('/logout')
    def logout():
        session.clear();return redirect('/login')
    @app.get('/')
    def dashboard():
        allowed={e:s for e,s in SPECS.items() if g.user['role'] in s[4]}
        counts=[(s[0],db().execute(f'SELECT COUNT(*) FROM {e}').fetchone()[0],e) for e,s in allowed.items()]
        stages=[]
        if 'leads' in allowed:
            by={r['stage']:r['n'] for r in db().execute('SELECT stage,COUNT(*) n FROM leads GROUP BY stage')}
            stages=[(s,by.get(s,0)) for s in ['New','Qualified','Proposal','Won','Lost']]
        overdue=[]
        for e in ('tasks','projects'):
            if e in allowed:
                overdue.extend([(e,r) for r in db().execute(f"SELECT id,name,due FROM {e} WHERE due != '' AND due < date('now') AND status NOT IN ('Done','Completed') ORDER BY due LIMIT 10")])
        recent=[]
        if g.user['role']=='admin':
            recent=db().execute('SELECT a.*,u.name actor FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 10').fetchall()
        return render_template('dashboard.html',counts=counts,stages=stages,maxstage=max([n for _,n in stages]+[1]),overdue=overdue,recent=recent)
    @app.get('/records/<entity>')
    def listing(entity):
        s=spec(entity);fields=s[2]; opt=options(fields)
        statuses=next((t for k,_,t,_ in fields if k in {'stage','status'}),[])
        return render_template('list.html',entity=entity,s=s,rows=listrows(entity,s),labels={k:l for k,l,_,_ in fields},lookups={k:dict(v) for k,v in opt.items()},statuses=statuses,canwrite=g.user['role'] in s[5])
    @app.route('/records/<entity>/new',methods=['GET','POST'])
    @app.route('/records/<entity>/<int:i>/edit',methods=['GET','POST'])
    def form(entity,i=None):
        s=spec(entity,True); current=record(entity,i) if i else {}
        if request.method=='POST':
            try:
                d=validate(s[2]);keys=list(d)
                if i:db().execute(f'UPDATE {entity} SET '+','.join(k+'=?' for k in keys)+' WHERE id=?',list(d.values())+[i]);action='update'
                else:
                    i=db().execute(f'INSERT INTO {entity}('+','.join(keys)+') VALUES('+','.join('?' for _ in keys)+')',list(d.values())).lastrowid;action='create'
                audit(action,entity,i);db().commit();flash('Record saved.');return redirect(url_for('detail',entity=entity,i=i))
            except (ValueError,sqlite3.IntegrityError) as exc:db().rollback();flash(str(exc),'error');current=request.form
        return render_template('form.html',entity=entity,s=s,current=dict(current),i=i,opts=options(s[2]))
    @app.get('/records/<entity>/<int:i>')
    def detail(entity,i):
        s=spec(entity);r=record(entity,i)
        comments=db().execute('SELECT c.*,u.name author FROM comments c JOIN users u ON c.user_id=u.id WHERE ticket_id=? ORDER BY c.id',(i,)).fetchall() if entity=='tickets' else []
        history=db().execute('SELECT a.*,u.name actor FROM audit a LEFT JOIN users u ON u.id=a.user_id WHERE a.entity=? AND a.record_id=? ORDER BY a.id DESC LIMIT 30',(entity,i)).fetchall()
        return render_template('detail.html',entity=entity,s=s,r=r,comments=comments,history=history,lookups={k:dict(v) for k,v in options(s[2]).items()},canwrite=g.user['role'] in s[5])
    @app.post('/records/<entity>/<int:i>/delete')
    def delete(entity,i):
        spec(entity,True);admin();record(entity,i)
        try:
            db().execute(f'DELETE FROM {entity} WHERE id=?',(i,));audit('delete',entity,i);db().commit();flash('Record deleted.')
        except sqlite3.IntegrityError:db().rollback();flash('Remove or reassign linked records first.','error')
        return redirect(url_for('listing',entity=entity))
    @app.post('/leads/<int:i>/convert')
    def convert(i):
        spec('leads',True);spec('customers',True);r=record('leads',i)
        conn=db()
        try:
            conn.execute('BEGIN IMMEDIATE'); r=record('leads',i)
            if r['customer_id']:conn.rollback();return redirect(url_for('detail',entity='customers',i=r['customer_id']))
            cid=conn.execute('INSERT INTO customers(name,company,email,owner_id,notes) VALUES(?,?,?,?,?)',(r['name'],r['company'],r['email'],r['owner_id'],r['notes'])).lastrowid
            conn.execute("UPDATE leads SET customer_id=?,stage='Won' WHERE id=?",(cid,i));audit('convert','leads',i);audit('create','customers',cid);conn.commit();return redirect(url_for('detail',entity='customers',i=cid))
        except:conn.rollback();raise
    @app.post('/tickets/<int:i>/comment')
    def comment(i):
        spec('tickets',True);record('tickets',i);body=request.form.get('body','').strip()
        if not 1<=len(body)<=5000:abort(400,'Invalid comment')
        db().execute('INSERT INTO comments(ticket_id,user_id,body) VALUES(?,?,?)',(i,g.user['id'],body));audit('comment','tickets',i);db().commit();return redirect(url_for('detail',entity='tickets',i=i))
    @app.get('/export/<entity>.csv')
    def export(entity):
        s=spec(entity);f=io.StringIO();w=csv.writer(f);keys=['id']+[k for k,*_ in s[2]];w.writerow(keys)
        def safe(v):
            s='' if v is None else str(v)
            return "'"+s if s.lstrip().startswith(('=','+','-','@')) or s.startswith(('\t','\r','\n')) else s
        for r in listrows(entity,s):w.writerow([safe(r[k]) for k in keys])
        return Response(f.getvalue(),mimetype='text/csv',headers={'Content-Disposition':f'attachment; filename="{entity}.csv"'})
    @app.get('/api/v1/customers')
    def api_customers():
        s=spec('customers');return jsonify([dict(r) for r in listrows('customers',s)])
    @app.get('/api/v1/customers/<int:i>')
    def api_customer(i):
        spec('customers');return jsonify(dict(record('customers',i)))
    @app.route('/users',methods=['GET','POST'])
    def users():
        admin()
        if request.method=='POST':
            name=request.form.get('name','').strip();email=request.form.get('email','').strip().lower();pw=request.form.get('password','');role=request.form.get('role')
            try:
                if not name or len(name)>250 or len(email)>250 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email) or not 12<=len(pw)<=256 or role not in ROLES:raise ValueError('Enter a valid name, email, role and 12+ character password.')
                i=db().execute('INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)',(name,email,generate_password_hash(pw),role)).lastrowid;audit('create','users',i);db().commit();flash('Staff account created.')
            except (ValueError,sqlite3.IntegrityError):db().rollback();flash('Invalid details or email already exists. Password must be 12+ characters.','error')
            return redirect('/users')
        return render_template('users.html',users=db().execute('SELECT id,name,email,role,active FROM users ORDER BY name').fetchall(),roles=sorted(ROLES))
    @app.post('/users/<int:i>/update')
    def user_update(i):
        admin();r=record('users',i);role=request.form.get('role');active=request.form.get('active')=='1';pw=request.form.get('password','')
        if role not in ROLES or (pw and not 12<=len(pw)<=256) or (i==g.user['id'] and (role!='admin' or not active)):abort(400,'Invalid change; cannot disable or demote yourself.')
        if pw:db().execute('UPDATE users SET role=?,active=?,password=? WHERE id=?',(role,active,generate_password_hash(pw),i))
        else:db().execute('UPDATE users SET role=?,active=? WHERE id=?',(role,active,i))
        audit('update','users',i);db().commit();flash('Staff account updated.');return redirect('/users')
    @app.get('/audit')
    def audit_page():
        admin();return render_template('audit.html',rows=db().execute('SELECT a.*,u.name actor FROM audit a LEFT JOIN users u ON u.id=a.user_id ORDER BY a.id DESC LIMIT 500').fetchall())
    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def errors(e):return render_template('error.html',error=e),e.code
    import research, controls
    with connect(app.config["DATABASE"]) as con: con.executescript(research.SCHEMA+controls.SCHEMA)
    research.register(app,db,admin,audit)
    controls.register(app,db,admin,audit)
    return app

def main():
    p=argparse.ArgumentParser();p.add_argument('command',choices=['init','serve','backup','reset-password']);p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8780);p.add_argument('--email');p.add_argument('--name',default='Administrator');p.add_argument('--output');a=p.parse_args();app=create_app()
    with connect(app.config['DATABASE']) as d:
        if a.command in {'init','reset-password'}:
            email=(a.email or input('Admin email: ')).strip().lower()
            if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):p.error('Valid email required')
            password=getpass.getpass('Password (12+ characters): ')
            if not 12<=len(password)<=256 or password!=getpass.getpass('Confirm password: '):p.error('Password invalid or confirmation mismatch')
            if a.command=='init':
                if d.execute('SELECT 1 FROM users LIMIT 1').fetchone():p.error('Already initialized; use reset-password')
                d.execute('INSERT INTO users(name,email,password,role) VALUES(?,?,?,?)',(a.name,email,generate_password_hash(password),'admin'))
            else:
                if not d.execute("UPDATE users SET password=? WHERE email=? AND role='admin'",(generate_password_hash(password),email)).rowcount:p.error('Admin not found')
            print('Administrator saved.')
        elif a.command=='backup':
            if not a.output:p.error('--output is required')
            dest=Path(a.output).resolve()
            if dest.exists():p.error('Backup path already exists')
            fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600);os.close(fd)
            with sqlite3.connect(dest) as b:d.backup(b);assert b.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            print('Backup created:',dest)
        elif a.command=='serve':
            if not d.execute('SELECT 1 FROM users LIMIT 1').fetchone():p.error('Run init first')
    if a.command=='serve':app.run(host=a.host,port=a.port,debug=False)
if __name__=='__main__':main()
