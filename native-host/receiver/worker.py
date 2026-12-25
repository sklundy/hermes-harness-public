# TIMESTAMP START 2026-12-20T10:24:32-05:00 | REVISION R005303
# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
"""Guarded queue shared by the portable worker and the optional Apple silicon runner."""
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
import argparse
import contextlib
import ctypes
# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
if __import__("os").name != "nt":
    import fcntl
PORTABLE=None
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import socket
import socketserver
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time

HOME = Path.home()
ROOT = HOME/'.local/share/hermes-handoff'
SOCK = ROOT/'queue.sock'
MODEL = 'Inkling-2-Mini-UD-IQ3_XXS'
def payload(home):
    app = 'Hermes Agent.app/Contents/Resources/agent-payload'
    first = home/'Applications'/app
    return first if first.is_dir() else Path('/Applications')/app

def backend(local):
    paths=sorted((local/'tools').glob('llamacpp-metal-*-darwin-arm64/llama-server'))
    return paths[-1] if paths else local/'tools/llama-server'

APP = payload(HOME)
LOCAL = HOME/'.hermes'
BINARY = backend(LOCAL)
WEIGHTS = (LOCAL/'models'/(MODEL+'.gguf')).resolve()
SCRIPT = Path(__file__).resolve().with_name('inkling.py')
KINDS = ('extract','classify','summarize','compare','translate','proofread','draft')
LIMIT = 128000
WAKE = threading.Event()
LOCK = threading.RLock()
STOP = threading.Event()
SECRET = re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-[A-Za-z0-9_-]{18,}|gh[pousr]_[A-Za-z0-9]{22,}|AKIA[0-9A-Z]{16}|(?:bearer|api[_ -]?key|password|passphrase|secret[_ -]?key)\s*[:= ]\s*["\x27]?[^\s"]{8,})',re.I)
FIELDS = 'id,kind,state,attempts,reason,created,updated'
DB = None
os.umask(0o077)

def now():
    return int(time.time())

def canon(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',',':'))

def parsed(job):
    if type(job) is not dict or set(job) != {'kind','task','text'}:
        raise ValueError('Use exactly kind, task, text')
    if job['kind'] not in KINDS:
        raise ValueError('Unsupported kind')
    for key,limit in [('task',800),('text',6000)]:
        val = job[key]
        if type(val) is not str or not val.strip() or '\x00' in val or len(val)>limit:
            raise ValueError(key+' missing or too long. Split input into smaller pieces.')
        if SECRET.search(val):
            raise ValueError('Remove credentials before submitting')
    return canon(job)

def connection():
    global DB
    DB = sqlite3.connect(ROOT/'jobs.sqlite3',timeout=5,check_same_thread=False)
    DB.row_factory = sqlite3.Row
    DB.execute('PRAGMA secure_delete=ON')
    DB.executescript("""
        CREATE TABLE IF NOT EXISTS jobs(
          id TEXT PRIMARY KEY, kind TEXT, state TEXT, attempts INTEGER, reason TEXT,
          created INTEGER, updated INTEGER, payload TEXT, result TEXT);
        CREATE TABLE IF NOT EXISTS control(id INTEGER PRIMARY KEY, paused INTEGER);
        INSERT OR IGNORE INTO control VALUES(1,0);
    """)

    if 'plugin_grant' not in {r[1] for r in DB.execute('PRAGMA table_info(jobs)')}:
        DB.execute("ALTER TABLE jobs ADD COLUMN plugin_grant TEXT")
    with DB:
        DB.execute("UPDATE jobs SET state=CASE WHEN attempts>=2 THEN 'failed' ELSE 'queued' END, reason='worker restarted' WHERE state='running'")

        purge()

def purge():
    DB.execute("DELETE FROM jobs WHERE state!='running' AND created < ?",(now()-7*86400,))

def paused():
    return bool(DB.execute('SELECT paused FROM control WHERE id=1').fetchone()[0])

def row(jid, result=False):
    if not isinstance(jid,str) or not re.fullmatch('[0-9a-f]{20}',jid):
        raise ValueError('Invalid job ID')
    rec = DB.execute('SELECT '+FIELDS+(',result' if result else '')+' FROM jobs WHERE id=?',(jid,)).fetchone()
    if not rec:
        raise ValueError('Unknown or expired job')
    one = dict(rec)
    if result:
        output = one.pop('result')
        if output:
            one['unverified_output'] = json.loads(output)
    return one

PLUGIN_STATE = HOME/'.local/share/hermes-local-jobs'

@contextlib.contextmanager
def plugin_policy():
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    """Serialize admission and the queued-to-running transition with owner edits."""
    if PORTABLE:
        with PORTABLE.policy() as policy:
            yield policy
        return
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    with contextlib.ExitStack() as stack:
        policy = {}
        try:
            directory=os.open(PLUGIN_STATE,os.O_DIRECTORY|os.O_NOFOLLOW|os.O_RDONLY)
            stack.callback(os.close,directory)
            fcntl.flock(directory,fcntl.LOCK_SH)
            fd=os.open('permissions.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK,dir_fd=directory)
            src=stack.enter_context(os.fdopen(fd,'rb'))
            d,s=os.fstat(directory),os.fstat(fd)
            if (all(x.st_uid==os.getuid() and not x.st_mode & 0o077 for x in (d,s))
                    and stat.S_ISREG(s.st_mode) and s.st_nlink==1 and s.st_size<2048):
                p=json.load(src)
                if (isinstance(p,dict) and p.get('version')==1 and type(p.get('chars')) is int
                        and 1<=p['chars']<=6000 and re.fullmatch('[a-f0-9]{32}',str(p.get('text','')))):
                    policy=p
        except (OSError,ValueError,TypeError):
            pass
        yield policy

def peer_rules():
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    """Read inside plugin_policy's directory lock. Unreadable rules revoke only peer jobs."""
    if PORTABLE:
        return PORTABLE.incoming()
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    try:
        fd=os.open(PLUGIN_STATE/'incoming.json',os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as f:
            s=os.fstat(fd)
            if not (stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and
                    not s.st_mode & 0o077 and s.st_nlink==1 and 0<s.st_size<=65536):
                return {}
            rules=json.load(f)
        return rules if type(rules) is dict else {}
    except (OSError,ValueError,TypeError,RecursionError):
        return {}

def peer_scope(p, rules, peer, kind, size):
    r=rules.get(peer)
    if (not p.get('text') or not re.fullmatch('[a-f0-9]{32}',peer) or type(r) is not dict
            or type(r.get('grant')) is not str or not re.fullmatch('[a-f0-9]{32}',r['grant'])
            or type(r.get('kinds')) is not list or kind not in KINDS or kind not in r['kinds']
            or type(r.get('chars')) is not int or not 1<=size<=min(r['chars'],p['chars'])):
        return None
    return 'peer:'+peer+':'+p['text']+':'+r['grant']+':'

def block_revoked(policy):
    DB.execute("""UPDATE jobs SET state='blocked',payload=NULL,reason='Local permission revoked',updated=?
                  WHERE state='queued' AND plugin_grant IS NOT NULL AND plugin_grant NOT LIKE 'peer:%'
                  AND plugin_grant<>?""",(now(),policy.get('text','')))
    rows=DB.execute("""SELECT id,plugin_grant,kind,payload FROM jobs
                       WHERE state='queued' AND plugin_grant LIKE 'peer:%'""").fetchall()
    if not rows: return
    rules=peer_rules()
    for row_ in rows:
        tag=row_['plugin_grant']
        scope=peer_scope(policy,rules,tag.split(':')[1],row_['kind'],len(json.loads(row_['payload'])['text']))
        if not scope or not tag.startswith(scope):
            DB.execute("UPDATE jobs SET state='blocked',payload=NULL,reason='Peer permission revoked',updated=? WHERE id=?",
                       (now(),row_['id']))

def peer_request(q,p):
    peer=q.get('peer')
    rid=q.get('request_id')
    if not all(type(v) is str and re.fullmatch('[a-f0-9]{32}',v) for v in (peer,rid)):
        raise ValueError('Invalid peer receipt')
    rules=peer_rules()
    old=DB.execute("SELECT id,kind,plugin_grant FROM jobs WHERE plugin_grant LIKE ?",
                   ('peer:'+peer+':%:'+rid,)).fetchone()
    if q['action']=='peer-submit':
        item=q.get('item')
        body=parsed(item)
        kind=item['kind']
        size=len(item['text'])
    elif old:
        kind,size=old['kind'],1
    else:
        raise ValueError('No accessible receipt')
    scope=peer_scope(p,rules,peer,kind,size)
    if not scope or q.get('grant')!=rules[peer]['grant'] or q.get('local')!=p.get('text'):
        raise ValueError('Peer permission denied')
    tag=scope+rid
    if old and old['plugin_grant']!=tag:
        raise ValueError('Previous permission expired')
    if q['action']=='peer-result':
        return row(old['id'],True)
    if q['action']=='peer-ack':
        DB.execute("UPDATE jobs SET result=NULL,payload=NULL,state='reviewed',updated=? WHERE id=? AND state='review'",
                   (now(),old['id']))
        return row(old['id'])
    jid=hashlib.sha256((tag+body).encode()).hexdigest()[:20]
    if old:
        if old['id']!=jid: raise ValueError('Receipt conflict')
        return row(jid)
    if paused() or not worker_thread.is_alive():
        raise ValueError('Worker unavailable')
    count=DB.execute("""SELECT count(*) FROM jobs WHERE plugin_grant LIKE ?
                        AND state IN ('running','queued','review','failed')""",('peer:'+peer+':%',)).fetchone()[0]
    recent=DB.execute("SELECT count(*) FROM jobs WHERE plugin_grant LIKE ? AND created>=?",
                      ('peer:'+peer+':%',now()-3600)).fetchone()[0]
    if count>=4 or recent>=24 or DB.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running','review','failed')").fetchone()[0]>=128:
        raise ValueError('Queue limit reached')
    DB.execute("INSERT INTO jobs VALUES(?,?,'queued',0,'',?,?,?,NULL,?)",
               (jid,kind,now(),now(),body,tag))
    WAKE.set()
    return row(jid)

# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
def plugin_info():
    if PORTABLE:
        return PORTABLE.info()
    missing=[]
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    requirements={
        'Hermes Agent': (APP/'bin/hermes').is_file() and (APP/'hermes-agent/run_agent.py').is_file(),
        'Hermes Python': any((APP/'tools').glob('python-3.14.*/bin/python3')),
        'Hermes libraries': (APP/'venv/lib/python3.14/site-packages').is_dir(),
        'isolated runner': SCRIPT.is_file(),
        'local llama.cpp engine': os.access(BINARY,os.X_OK),
        'mounted Inkling 2 Mini weights': WEIGHTS.is_file() and (LOCAL/'models'/WEIGHTS.name).resolve()==WEIGHTS,
    }
    missing=[k for k,v in requirements.items() if not v]
    reason='Install or reconnect '+', '.join(missing) if missing else ready()[0]

    return dict(guard=1,peer_guard=1,checks=requirements,reason=reason)

def request(q):

    action = q.get('action')
    jid = q.get('id')

    info=plugin_info() if action=='plugin-status' else {}
    with LOCK, plugin_policy() as policy, DB:
        block_revoked(policy)

        if action in ('peer-submit','peer-result','peer-ack'):
            return peer_request(q,policy)
        if action=='plugin-status':

            return dict(**info,paused=paused(),worker=worker_thread.is_alive(),model=MODEL,
                        running=DB.execute("SELECT count(*) FROM jobs WHERE state='running' AND plugin_grant IS NOT NULL").fetchone()[0])
        if action == 'status':

            return dict(paused=paused(),model=MODEL,worker=worker_thread.is_alive(),
                        counts=dict(DB.execute('SELECT state,count(*) FROM jobs GROUP BY state')),
                        current=[dict(r) for r in DB.execute("SELECT "+FIELDS+" FROM jobs WHERE state IN ('queued','running','review','failed') ORDER BY created,rowid LIMIT 20")])
        if action == 'list':
            return [dict(r) for r in DB.execute('SELECT '+FIELDS+' FROM jobs ORDER BY created DESC,rowid DESC LIMIT 128')]
        if action in ('pause','resume'):
            DB.execute('UPDATE control SET paused=?',(int(action=='pause'),))
            WAKE.set()
            return {'paused':paused()}

        if action in ('submit','plugin-submit'):
            grant=None
            items=q.get('items')
            if action=='plugin-submit':
                grant=q.get('grant')
                if not grant or grant!=policy.get('text') or paused() or not worker_thread.is_alive():
                    raise ValueError('Local text jobs disabled or worker unavailable')
                if not isinstance(items,list) or len(items)!=1 or not re.fullmatch('[0-9a-f]{32}',str(q.get('request_id',''))):
                    raise ValueError('Expected one plugin request')

            if not isinstance(items,list) or not 1<=len(items)<=12:
                raise ValueError('Submit 1 to 12 tasks at a time')
            payloads = [parsed(x) for x in items]
            ids = []
            for item,body in zip(items,payloads):

                if grant and len(item['text'])>policy['chars']:
                    raise ValueError('Owner input limit exceeded')
                key=('plugin/'+q['request_id']+'/'+body) if grant else body
                jid=hashlib.sha256(key.encode()).hexdigest()[:20]
                DB.execute("INSERT OR IGNORE INTO jobs VALUES(?,?,'queued',0,'',?,?,?,NULL,?)",
                           (jid,item['kind'],now(),now(),body,grant))

                ids.append(jid)
            if DB.execute("SELECT count(*) FROM jobs WHERE state IN ('queued','running','review','failed')").fetchone()[0]>128:
                raise ValueError('Queue full. Review pending jobs first.')
            WAKE.set()
            return [row(j) for j in ids]
        if action == 'result':
            return row(jid,True)
        current = row(jid)
        if action == 'ack' and current['state']=='review':
            DB.execute("UPDATE jobs SET result=NULL,payload=NULL,state='reviewed',reason='',updated=? WHERE id=?",(now(),jid))
        elif action == 'cancel' and current['state'] in ('queued','running','failed','review'):
            DB.execute("DELETE FROM jobs WHERE id=?",(jid,))
            WAKE.set()
            return {'id':jid,'state':'cancelled'}
        elif action == 'retry' and current['state']=='failed':
            DB.execute("UPDATE jobs SET attempts=0,state='queued',reason='',updated=? WHERE id=?",(now(),jid))
            WAKE.set()
        else:
            raise ValueError('Action unavailable for that state')
        return row(jid)

def local_get(port, token, path):
    c = http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    try:
        c.request('GET',path,headers={'Authorization':'Bearer '+token})
        resp=c.getresponse()
        if resp.status!=200: raise ValueError('local model status')
        return json.loads(resp.read(1000000))
    finally:
        c.close()

def managed():
    runtime = LOCAL/'runtimes/llamacpp'
    infofile = runtime/'server.json'
    if not infofile.exists(): return 0
    info=json.loads(infofile.read_text())
    url=re.fullmatch(r'http://127\.0\.0\.1:([0-9]{1,5})/v1',info['base_url'])
    if not url: raise ValueError('Nonlocal endpoint')
    port=int(url.group(1))
    path=ctypes.create_string_buffer(4096)
    proc=ctypes.CDLL('/usr/lib/libproc.dylib')
    if proc.proc_pidpath(int(info['pid']),path,len(path))<=0:
        try: os.kill(int(info['pid']),0)
        except ProcessLookupError: return 0
        raise ValueError('Unable to verify Hermes')
    exe=Path(os.fsdecode(path.value))
    if exe != Path(info['executable']) or not exe.is_relative_to(LOCAL/'tools') or exe.name!='llama-server':
        raise ValueError('Unexpected runtime')
    token=(runtime/'.api_key').read_text().strip()
    models=local_get(port,token,'/v1/models')['data']
    for entry in models:
        value=entry.get('status',{}).get('value')
        if value=='unloaded': continue
        if entry['id']!=MODEL or value!='loaded': return -1
        slots=local_get(port,token,'/slots?model='+MODEL+'&autoload=false')
        if not slots or any(slot.get('is_processing',True) for slot in slots): return -1
        return port
    return 0

def memory_ok(minimum):
    pressure=subprocess.run(['/usr/bin/memory_pressure','-Q'],capture_output=True,timeout=15,text=True)
    percent=re.search(r'(\d+)%',pressure.stdout)
    return bool(percent and int(percent[1])>=minimum)

# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
def ready():
    if PORTABLE:
        return PORTABLE.ready()
    try:
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
        link=LOCAL/'models'/(MODEL+'.gguf')
        if link.resolve()!=WEIGHTS or WEIGHTS.stat().st_size!=11663310784:
            return 'waiting for the local Inkling 2 Mini weights',None
        with WEIGHTS.open('rb') as f:
            if f.read(4)!=b'GGUF': return 'unexpected model file',None
    except PermissionError: return 'macOS blocked external volume access',None
    except OSError: return 'waiting for the local Inkling 2 Mini weights',None
    try:
        python=next((APP/'tools').glob('python-3.14.*/bin/python3'))
        if not python.is_file() or not SCRIPT.is_file(): raise FileNotFoundError
    except (StopIteration,OSError): return 'Hermes installation unavailable',None
    try:
        port=managed()
        if port<0: return 'Hermes is busy',None
        if not port and not BINARY.is_file(): return 'check local engine version',None
        if not memory_ok(26 if port else 40): return 'waiting for memory',None
        return '',(python,port)
    except Exception as error: return 'waiting for local runtime / '+type(error).__name__,None

def still_running(jid):
    return DB.execute("SELECT 1 FROM jobs WHERE id=? AND state='running'",(jid,)).fetchone() is not None

def run_job(jid,payload,python,port):
    # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
    if PORTABLE:
        return PORTABLE.run(json.loads(payload))
    # An isolated home excludes the user's Hermes plugins, session history, and API configuration.
    # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    with tempfile.TemporaryDirectory(prefix='job-',dir=ROOT) as td:
        env=dict(HOME=td,HERMES_HOME=td+'/hermes',PATH='/usr/bin:/bin:/usr/sbin:/sbin',
                 NO_PROXY='*',HERMES_QUIET='1',HERMES_IGNORE_RULES='1',HERMES_DISABLE_PLUGINS='1',
                 HERMES_SKIP_DOTENV='1',HF_HUB_OFFLINE='1',HERMES_SKIP_UPDATE_CHECK='1',TMPDIR=td)
        data=canon(dict(json.loads(payload),port=port)).encode()
        process=subprocess.Popen([str(python),'-IB',str(SCRIPT)],cwd=td,env=env,
                   stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,start_new_session=True)
        start=time.monotonic()
        check=start+8
        try:
            while True:
                try:
                    answer,_=process.communicate(input=data,timeout=1.5)
                    break
                except subprocess.TimeoutExpired:
                    data=None
                with LOCK:
                    if STOP.is_set() or paused() or not still_running(jid):
                        return {'defer':'paused or stopped'}
                if time.monotonic()-start>315:
                    return {'error':'job timed out'}
                if time.monotonic()>check:
                    check=time.monotonic()+10
                    if not WEIGHTS.is_file():
                        return {'defer':'waiting for the local Inkling 2 Mini weights'}
                    if not memory_ok(20):
                        return {'defer':'waiting for memory'}
                    if not port and managed()!=0:
                        return {'defer':'yielding to the Hermes app'}
            if process.returncode or len(answer)>60000:
                return {'error':'Hermes worker stopped'}
            result=json.loads(answer)
            if 'error' in result: return result
            if (result.get('model')!=MODEL or result.get('tools')!=0 or
                    not isinstance(result.get('text'),str) or not result['text'].strip()):
                return {'error':'invalid local response'}
            return result
        finally:
            if process.poll() is None:
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid,signal.SIGTERM)
                try: process.wait(timeout=6)
                except subprocess.TimeoutExpired: pass
                with contextlib.suppress(ProcessLookupError, PermissionError):
                    os.killpg(process.pid,signal.SIGKILL)
                if process.poll() is None: process.kill()
                process.wait()

def tick():

    with LOCK,plugin_policy() as policy,DB:
        purge()
        block_revoked(policy)
        if paused(): return 300

        item=DB.execute("SELECT id,payload FROM jobs WHERE state='queued' ORDER BY created,rowid LIMIT 1").fetchone()
        if not item: return 300
    jid,payload=item
    with LOCK,DB:
        DB.execute("UPDATE jobs SET reason='checking SSD and local runtime' WHERE id=? AND state='queued' AND reason=''",(jid,))
    reason,params=ready()

    with LOCK,plugin_policy() as policy,DB:
        block_revoked(policy)
        if paused() or STOP.is_set(): return 60
        if not DB.execute("SELECT 1 FROM jobs WHERE id=? AND state='queued'",(jid,)).fetchone():
            return 0

        if reason:
            DB.execute("UPDATE jobs SET reason=?,updated=? WHERE id=? AND state='queued' AND reason<>?",(reason,now(),jid,reason))
            return 30
        if not DB.execute("UPDATE jobs SET state='running',attempts=attempts+1,updated=?,reason='' WHERE id=? AND state='queued'",(now(),jid)).rowcount:
            return 0
    try:
        output=run_job(jid,payload,*params)
    except Exception as exc:
        import traceback
        trace=[f.name+':'+str(f.lineno) for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).name=='hermes-handoff']
        output={'error':type(exc).__name__+' '+' '.join(trace[-4:])}
    with LOCK,DB:
        if not still_running(jid): return 0
        if 'defer' in output:
            DB.execute("UPDATE jobs SET state='queued',reason=?,updated=?,attempts=max(attempts-1,0) WHERE id=?",
                       (output['defer'],now(),jid))
            return 30
        # TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
        if 'error' in output:
            if PORTABLE:
                DB.execute("UPDATE jobs SET state='failed',reason=?,updated=? WHERE id=?",
                           (output['error'][:140],now(),jid))
                return 1
            DB.execute("UPDATE jobs SET state=CASE WHEN attempts<2 THEN 'queued' ELSE 'failed' END,reason=?,updated=? WHERE id=?",
        # TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
                       (output['error'][:140],now(),jid))
            return 20
        DB.execute("UPDATE jobs SET state='review',payload=NULL,result=?,updated=? WHERE id=?",(canon(output),now(),jid))
    return 1

def worker():
    while not STOP.is_set():
        WAKE.clear()
        delay=tick()
        WAKE.wait(delay)

class API(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(6)
        try:
            if hasattr(self.connection,'getpeereid') and self.connection.getpeereid()[0]!=os.getuid():
                return
            buf=self.rfile.readline(LIMIT+1)
            if len(buf)>LIMIT: raise ValueError('Batch too large')
            q=json.loads(buf)
            if not isinstance(q,dict): raise ValueError('Invalid job')
            resp={'ok':request(q)}
        except (OSError,ValueError,TypeError) as exc:
            resp={'error':str(exc)[:160]}
        except Exception:
            resp={'error':'Queue unavailable'}
        with contextlib.suppress(OSError):
            self.wfile.write((canon(resp)+'\n').encode())

# TIMESTAMP START 2026-12-20T10:36:34-05:00 | REVISION R005304
def serve():
    global worker_thread
    if sys.platform!="darwin":
        raise RuntimeError("Use setup.py --start for the portable worker.")
# TIMESTAMP END 2026-12-20T10:36:34-05:00 | REVISION R005304
    if os.path.lexists(HOME/'.local/bin/hermes-handoff'):
        raise RuntimeError('Use the existing local worker.')
    if ROOT.is_symlink() or ROOT.stat().st_uid!=os.getuid() or ROOT.stat().st_mode & 0o077:
        raise RuntimeError('Queue folder must be private')
    with (ROOT/'worker.lock').open('a') as lease:
        fcntl.flock(lease,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if os.path.lexists(SOCK): raise RuntimeError('Queue socket already present')
        connection()
        with socketserver.UnixStreamServer(str(SOCK),API) as server:
            SOCK.chmod(0o600)
            def end(*_):
                STOP.set()
                WAKE.set()
            signal.signal(signal.SIGTERM,end)
            signal.signal(signal.SIGINT,end)
            server.timeout=1.0
            worker_thread=threading.Thread(target=worker,daemon=True)
            worker_thread.start()
            try:
                while not STOP.is_set() and worker_thread.is_alive():
                    server.handle_request()
            finally:
                end()
                worker_thread.join(timeout=11)
                if SOCK.is_socket(): SOCK.unlink()
                DB.close()

def call(action,**args):
    raw=(canon(dict(action=action,**args))+'\n').encode()
    if len(raw)>LIMIT: raise ValueError('Batch too large')
    s=SOCK.lstat()
    if not stat.S_ISSOCK(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode & 0o077:
        raise ValueError('Unexpected local socket')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(22)
        client.connect(str(SOCK))
        client.sendall(raw)
        with client.makefile('rb') as f:
            reply=json.loads(f.readline(256000))
    if 'error' in reply: raise ValueError(reply['error'])
    return reply['ok']

def await_job(jid,seconds):
    until=time.monotonic()+seconds
    while True:
        item=call('result',id=jid)
        if item['state'] not in ('queued','running') or time.monotonic()>=until:
            return item
        time.sleep(min(2,max(.01,until-time.monotonic())))

def main():
    p=argparse.ArgumentParser(description='Optional owner-operated Hermes worker for a new computer.')
    sub=p.add_subparsers(dest='action',required=True)

    for name in ('status','list','pause','resume','submit','run','result','wait','ack','retry','cancel','serve','plugin-status','plugin-submit','peer-submit','peer-result','peer-ack'):

        cmd=sub.add_parser(name)
        if name in ('wait','ack','retry','result','cancel'): cmd.add_argument('id')
        if name in ('run','wait'): cmd.add_argument('--seconds',type=int,default=180)
    args=p.parse_args()
    action=args.action
    if action=='serve':
        serve()
        return
    try:

        if action in ('peer-submit','peer-result','peer-ack'):
            data=json.loads(sys.stdin.buffer.read(LIMIT+1))
            result=call(action,**data)
        elif action=='plugin-submit':
            data=json.loads(sys.stdin.buffer.read(LIMIT+1))

            result=call(action,items=[data['item']],grant=data['grant'],request_id=data['request_id'])
        elif action in ('run','submit'):
            if Path.cwd().is_relative_to(PLUGIN_STATE):
                raise ValueError('Reload Hermes Local Jobs to use permission-aware submission')
            data=json.loads(sys.stdin.buffer.read(LIMIT+1))

            if action=='run' and isinstance(data,list): raise ValueError('Use submit for a batch')
            jobs=call('submit',items=data if isinstance(data,list) else [data])
            result=await_job(jobs[0]['id'],args.seconds) if action=='run' else jobs
        elif action=='wait':
            result=await_job(args.id,args.seconds)
        else:
            result=call(action,**({'id':args.id} if hasattr(args,'id') else {}))
        print(canon(result))
    except (OSError,ValueError,TypeError) as exc:
        print(canon({'error':str(exc)[:190]}),file=sys.stderr)
        sys.exit(2)

if __name__=='__main__':
    main()
# TIMESTAMP END 2026-12-20T10:24:32-05:00 | REVISION R005303
