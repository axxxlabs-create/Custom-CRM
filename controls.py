"""Admin-only research controls. The worker and web process share a private settings file."""
import hashlib, json, os, re, time, tempfile, fcntl
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from flask import abort, request, render_template, redirect, flash
from werkzeug.local import LocalProxy

GROUPS = {
 'ai': ('AI models', [('RESEARCH_ENDPOINT','Chat completions URL','url'),('RESEARCH_MODEL','Evaluator model','text'),('GUIDE_MODEL','Guide model (optional)','text'),('RESEARCH_KEY','API key (optional for local models)','password')]),
 'email': ('Email', [('SMTP_HOST','SMTP host','text'),('SMTP_PORT','TLS port','number'),('SMTP_USER','Username','text'),('SMTP_FROM','Sender','email'),('SMTP_TO','Recipient','email'),('SMTP_PASSWORD','SMTP password','password')]),
 'mobile': ('Mobile push', [('NTFY_SERVER','ntfy server URL','url'),('NTFY_TOPIC','Private topic','text'),('NTFY_TOKEN','Access token','password')]),
}
SECRET={k for _,fields in GROUPS.values() for k,_,kind in fields if kind=='password'}
DEFAULT={'SMTP_PORT':'465'}
RUNTIME=ContextVar('research_settings',default=None)
ENV=LocalProxy(lambda: os.environ if RUNTIME.get() is None else RUNTIME.get())
SCHEMA="""
CREATE TABLE IF NOT EXISTS alert_targets(finding INTEGER REFERENCES findings(id) ON DELETE CASCADE,channel TEXT,target TEXT,PRIMARY KEY(finding,channel));
CREATE TABLE IF NOT EXISTS worker_status(id INTEGER PRIMARY KEY, seen INTEGER, mode TEXT);
CREATE TABLE IF NOT EXISTS admin_checks(id INTEGER PRIMARY KEY, kind TEXT, result TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP);
"""

def target(channel):
    keys=('SMTP_TO','SMTP_HOST') if channel=='email' else ('NTFY_SERVER','NTFY_TOPIC')
    return hashlib.sha256(json.dumps([ENV.get(k) for k in keys]).encode()).hexdigest()

def location(db):
    return Path(db.execute('PRAGMA database_list').fetchone()[2]).with_suffix('.providers.json')

def read(db):
    try: return json.loads(location(db).read_text())
    except FileNotFoundError: return {}

@contextmanager
def runtime(db):
    env=dict(os.environ)
    for group,record in read(db).items():
        for key,_,_ in GROUPS[group][1]: env.pop(key,None)
        if record['enabled']: env.update(record['values'])
    token=RUNTIME.set(env)
    try: yield env
    finally: RUNTIME.reset(token)

def validate(group,v):
    for key,_,_ in GROUPS[group][1]:
        if not v[key] and key not in ('GUIDE_MODEL','RESEARCH_KEY'):
            raise ValueError('Complete all required fields.')
    if group=='email':
        if not re.fullmatch('[A-Za-z0-9.-]+',v['SMTP_HOST']) or not v['SMTP_PORT'].isdigit() or not 1<=int(v['SMTP_PORT'])<=65535:
            raise ValueError('Enter a valid SMTP host and port.')
        for k in ('SMTP_TO','SMTP_FROM'):
            if not re.fullmatch(r'[^\s,;<>@]+@[^\s,;<>@]+\.[^\s,;<>@]+',v[k]):
                raise ValueError('Enter a single email address.')
    else:
        endpoint=v['NTFY_SERVER' if group=='mobile' else 'RESEARCH_ENDPOINT']
        u=urlsplit(endpoint)
        local=group=='ai' and u.hostname in ('localhost','127.0.0.1','::1')
        if (not u.hostname or u.username is not None or u.query or u.fragment or u.port==0
                or '\\' in endpoint or ' ' in endpoint or not endpoint.isascii()
                or not (u.scheme=='https' or (local and u.scheme=='http'))):
            raise ValueError('Use HTTPS without credentials or query parameters. Local AI may use HTTP.')
        if group=='mobile' and (u.path not in ('','/') or not re.fullmatch('[A-Za-z0-9_-]{1,64}',v['NTFY_TOPIC'])):
            raise ValueError('Use the ntfy server root and a valid topic.')

def save(db,group,form):
    path=location(db)
    with open(str(path)+'.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        config=read(db)
        old=config.get(group,{}).get('values',{})
        if form['action']=='disable':
            config[group]={'values':old,'enabled':False}
        elif form['action']=='reset':
            config.pop(group,None)
        else:
            values={}
            destination={'ai':'RESEARCH_ENDPOINT','mobile':'NTFY_SERVER','email':'SMTP_HOST'}[group]
            changed=any(old.get(k)!=form.get(k,'').strip() for k in ([destination,'SMTP_PORT','SMTP_USER'] if group=='email' else [destination]))
            for k,_,kind in GROUPS[group][1]:
                val=form.get(k,'').strip()
                if len(val)>1024 or any(ord(c)<32 for c in val): raise ValueError('Invalid field.')
                if kind=='password' and not val and not changed and not form.get('clear'):
                    val=old.get(k,'')
                values[k]=val
            validate(group,values)
            config[group]={'values':values,'enabled':True}
        with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,delete=False) as f:
            json.dump(config,f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(f.name,path)

def next_run(w,now):
    if not w['active']: return 'Paused'
    if w['due']<=now: return 'Due now'
    return datetime.fromtimestamp(w['due'],timezone.utc).strftime('%Y-%m-%d %H:%M UTC')

def probe(group):
    import research as r
    if group=='ai':
        guide=ENV.get('GUIDE_MODEL') or ENV['RESEARCH_MODEL']
        pick=r.model(guide,'Return only {"index": 0}',{'links':['https://example.org/']})
        if pick.get('index')!=0: raise ValueError()
        answer=r.model(ENV['RESEARCH_MODEL'],'Return JSON with score as integer 0 to 100 and quote exactly matching text.',{'text':'Booking is available online.'})
        if answer.get('quote')!='Booking is available online.' or type(answer.get('score'))!=int or not 0<=answer['score']<=100:
            raise ValueError()
        return 'Guide and evaluator returned valid test responses.'
    r.send(group,dict(score=100,method='Configuration test',summary='AxxxCRM test notification',
                      quote='No customer data included.',adjustment='Confirm receipt on your device.',url='https://example.org/'))
    return 'Test accepted by provider. Check delivery on your device.'

def register(app,db,admin,audit):
    import research as r
    @app.route('/research/settings',methods=['GET','POST'])
    def settings():
        admin()
        con=db()
        if request.method=='GET':
            cfg=read(con)
            groups=[]
            for key,(name,fields) in GROUPS.items():
                rec=cfg.get(key)
                vals=rec['values'] if rec else {}
                groups.append((key,name,fields,{k:vals.get(k,DEFAULT.get(k,'')) for k,_,t in fields if t!='password'},
                    'Environment defaults' if rec is None else ('Enabled' if rec['enabled'] else 'Disabled'),
                    any(vals.get(k) for k in SECRET)))
            worker=con.execute('SELECT * FROM worker_status WHERE id=1').fetchone()
            return render_template('settings.html',groups=groups,worker=worker,
                age=int(time.time()-worker['seen']) if worker else None,
                checks=con.execute('SELECT * FROM admin_checks ORDER BY id DESC LIMIT 8').fetchall(),
                watches=[(w,next_run(w,time.time())) for w in con.execute('SELECT * FROM watches ORDER BY id DESC')])
        form=request.form
        group=form['group']
        action=form['action']
        if group not in (*GROUPS,'source'): abort(400)
        try:
            if group=='source':
                i=form.get('id',type=int)
                w=con.execute('SELECT * FROM watches WHERE id=?',(i,)).fetchone()
                if not w: abort(404)
                if action=='save':
                    url=form['url'].strip()
                    r.check(url)
                    goal,terms=form['goal'].strip(),form['terms'].strip()
                    h,d,s=(int(form[k]) for k in ('hours','depth','threshold'))
                    if not (1<=h<=720 and 0<=d<=3 and 0<=s<=100 and 1<=len(goal)<=400 and len(terms)<=300 and any(t.strip() for t in terms.split(','))):
                        raise ValueError()
                    with con:
                        con.execute("""UPDATE watches SET url=?,goal=?,terms=?,hours=?,depth=?,threshold=?,due=?,
                        state=CASE WHEN active THEN 'Scheduled' ELSE 'Paused' END WHERE id=?""",
                        (url,goal,terms,h,d,s,int(time.time())+3600*h,i))
                    message='Saved. Active schedules restart from now.'
                elif action=='preview':
                    now=time.time()
                    start=max(now,w['due'])
                    message=('Paused. ' if not w['active'] else '')+'Interval forecast (UTC) · '+', '.join(
                        datetime.fromtimestamp(start+n*w['hours']*3600,timezone.utc).strftime('%b %d %H:%M') for n in range(3))
                elif action=='scrape':
                    try:
                        page=r.sample(w)
                        message=f"Fetched {len(page.parts)} text blocks and {len(page.links)} links. No findings or alerts created."
                    except PermissionError: message='Blocked by robots.txt.'
                    except Exception as e: message='Source check failed · '+type(e).__name__
                else: abort(400)
            elif action in ('save','disable','reset'):
                save(con,group,form)
                message='Updated. Worker loads settings on its next pass.'
            elif action=='test':
                if group!='ai' and form.get('confirm')!='yes': abort(400)
                if not read(con).get(group,{}).get('enabled'):
                    raise ValueError()
                try:
                    with runtime(con): message=probe(group)
                except Exception as e: message='Provider check failed · '+type(e).__name__+'. Verify credentials and settings.'
            else: abort(400)
        except (ValueError,OverflowError):
            flash('Check required fields, limits and destination. Re-enter secrets when changing provider. Save and enable before testing.','error')
            return redirect('/research/settings')
        with con:
            audit(action,'research-'+group,form.get('id',type=int) if group=='source' else None)
            if action in ('test','scrape','preview'):
                label=group if group!='source' else f'{action} #{i}'
                con.execute('INSERT INTO admin_checks(kind,result) VALUES(?,?)',(label,message))
        flash(message,'error' if 'failed' in message or 'Blocked' in message else 'success')
        return redirect('/research/settings')
