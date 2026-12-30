from pathlib import Path
import os,json,re,time,threading,subprocess,sys,hashlib,shutil,traceback,ctypes,zipfile,base64,io,collections,secrets
from datetime import datetime,timezone,timedelta
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import xml.etree.ElementTree as ET
P=Path(__file__).resolve().parent
B=P.parent
W=B/'work'
C=B/'Copies'
C.mkdir(exist_ok=True)
K=os.environ.pop('FUNES_PANEL_KEY')
parent=int(os.environ.pop('FUNES_PARENT'))
HOST='127.0.0.1:8787'
def load(p,default):
    try:return json.loads(p.read_bytes())
    except (OSError,ValueError):return default
def write(p,x):
    tmp=p.with_name(p.name+'.tmp')
    tmp.write_text(json.dumps(x,ensure_ascii=False),encoding='utf-8')
    tmp.replace(p)
# Browser grants live outside memory, archives and portable copies.
site_id=hashlib.sha256(str(B).casefold().encode()).hexdigest()[:24]
pair_file=Path(os.environ['LOCALAPPDATA'])/'FunesDesktopAccess'/(site_id+'.json')
pair_lock=threading.Lock()
def grant_id(key):
    return hashlib.sha256(key.encode('ascii')).hexdigest()
def authorized(key):
    if not re.fullmatch(r'[A-Fa-f0-9]{64}',key):return False
    return secrets.compare_digest(key,K) or grant_id(key) in load(pair_file,[])
def pair_device(previous):
    with pair_lock:
        pair_file.parent.mkdir(parents=True,exist_ok=True)
        items=load(pair_file,[])
        if isinstance(previous,str) and re.fullmatch(r'[a-f0-9]{64}',previous) and grant_id(previous) in items:
            return dict(key=previous)
        token=secrets.token_hex(32)
        write(pair_file,items[-7:]+[grant_id(token)])
        return dict(key=token)
def forget_device(token):
    with pair_lock:
        write(pair_file,[i for i in load(pair_file,[]) if i!=grant_id(token)])
    return True
def flag(n,b=True):
    p=B/(n+'.flag')
    if b:p.touch()
    else:p.unlink(missing_ok=True)
def has(n):return (B/(n+'.flag')).exists()
def now():return datetime.now().isoformat(timespec='seconds')
def log(text):
    with (B/'events.log').open('a',encoding='utf8') as f:f.write(now()+' '+text+'\n')
def tail(p):
    if not p.exists():return ''
    with p.open('rb') as f:
        f.seek(max(0,p.stat().st_size-6000))
        return f.read().decode('utf8','replace')
cfg=load(B/'settings.json',{'sync':False,'seconds':60})
def source():
    if cfg.get('source'):return Path(cfg['source'])
    items=[p for p in Path.home().glob('.*') if (p/'sessions').is_dir() and (p/'config.toml').is_file()]
    if len(items)==1:return items[0]
    return None
sys.path.insert(0,str(P))
from backups import Backups,pick
import connector,updates
updater=updates.Manager(B)
trial=os.environ.pop('FUNES_UPDATE_TRIAL','')
restarting=False
UPGRADE='Обновление панели'
changes=threading.Lock()
plans=Backups(B,source,write,log,lambda *args:fun(*args))
def run(args,home=W,timeout=3600):
    env=dict(os.environ,FUNES_HOME=str(home),HF_HUB_CACHE=str(B/'models'),HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
    env.pop('FUNES_MEMORY',None)
    r=subprocess.run(args,cwd=B,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,timeout=timeout)
    out=r.stdout.decode('utf8','replace')
    if r.returncode:
        log('Ошибка процесса '+str(r.returncode)+' '+out[-400:])
        raise ValueError('Операция не выполнена. Проверьте журнал.')
    return out
def fun(*args,home=W):return run([B/'funes-x86_64-windows.exe',*args],home)
def index(folder,home=W):
    if any(folder.glob('*.funes.jsonl')):fun('index','--yes','--multilingual',folder,home=home)
cache={}
catalog=[]
data={}
metrics={}
def refresh():
    global catalog,data,metrics
    groups=collections.defaultdict(list)
    days=collections.Counter()
    total=0
    for folder in ('chats','inbox'):
        for p in (W/folder).glob('*.funes.jsonl'):
            t=p.stat().st_mtime_ns
            if p not in cache or cache[p][0]!=t:
                rows=[]
                for l in p.read_bytes().splitlines():
                    if not l.strip():continue
                    r=json.loads(l)
                    rows.append(dict(ts=r['ts'],role=r['role'],text='\n'.join(x['text'] for x in r['blocks'] if x.get('block_type')=='text'),id=r['session_id'],seq=r['seq']))
                cache[p]=(t,rows)
            for row in cache[p][1]:
                key=row['id'][:36] if folder=='chats' else row['id']
                groups[key].append(row)
                days[datetime.fromisoformat(row['ts']).astimezone().date().isoformat()]+=1
                total+=1
    items=[]
    for k,rows in groups.items():
        rows.sort(key=lambda r:r['ts'])
        first=next((x for x in rows if x['role']=='user'),rows[0])
        title=' '.join(first['text'].split())[:110] or 'Без названия'
        items.append(dict(id=k,title=title,doc=k.startswith('doc-'),n=len(rows),ts=rows[-1]['ts']))
    data=dict(groups)
    catalog=sorted(items,key=lambda r:r['ts'],reverse=True)
    stats=fun('status')
    chunks=re.search(r'chunks:\s*(\d+)',stats)
    metrics=dict(messages=total,chats=sum(not it['doc'] for it in items),docs=sum(it['doc'] for it in items),days=days,chunks=int(chunks[1]) if chunks else 0,size=sum(f.stat().st_size for f in W.rglob('*') if f.is_file()))
def pack(full):
    name=('Funes-Work-' if full else 'Memory-')+datetime.now().strftime('%Y%m%d-%H%M%S')
    dst=C/name
    tmp=C/(name+'.partial')
    if full:
        tmp.mkdir()
        for d in ['work','models','runtime','panel']:
            shutil.copytree(B/d,tmp/d,ignore=shutil.ignore_patterns('__pycache__','.locks','*.tmp'))
        for f in ('Funes.exe','funes-x86_64-windows.exe','sync.py','Work.cmd','Transfer.cmd','START.txt'):
            shutil.copy2(B/f,tmp/f)
    else:
        dst=dst.with_suffix('.zip')
        with plans.export_files('atif' in plans.cfg['parts']) as exported:
            try:
                with zipfile.ZipFile(tmp,'x',zipfile.ZIP_DEFLATED,compresslevel=2) as z:
                    for p in W.rglob('*'):
                        if p.is_file():z.write(p,p.relative_to(B))
                    for f,n in exported:z.write(f,n)
                with zipfile.ZipFile(tmp) as z:
                    if z.testzip():raise ValueError('Не удалось проверить архив')
            except Exception:
                tmp.unlink(missing_ok=True)
                raise
            finally:plans.details=''
    tmp.rename(dst)
    return dst.name
def import_doc(d):
    name=Path(d['name']).name
    ext=Path(name).suffix.lower()
    raw=base64.b64decode(d['file'],validate=True)
    if len(raw)>5*1024**2:raise ValueError('Файл больше 5 МБ')
    if ext=='.docx':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if z.getinfo('word/document.xml').file_size>15*1024**2:raise ValueError('Слишком большой документ')
            xml=z.read('word/document.xml')
            if b'<!DOCTYPE' in xml:raise ValueError('Недопустимый XML')
            root=ET.fromstring(xml)
            txt='\n'.join(''.join(n.text or '' for n in p.findall('.//{*}t')) for p in root.findall('.//{*}p'))
    elif ext in ('.md','.txt','.log','.json','.csv'):
        try:txt=raw.decode('utf-8-sig')
        except UnicodeError:txt=raw.decode('cp1251')
    else:raise ValueError('Формат не поддерживается')
    if not txt.strip() or '\0' in txt:raise ValueError('Нет читаемого текста')
    sid='doc-'+hashlib.sha256(txt.encode()).hexdigest()[:32]
    out=W/'inbox'/(sid+'.funes.jsonl')
    if out.exists():raise ValueError('Этот документ уже есть в памяти')
    ts=datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
    lines=[]
    for i,pos in enumerate(range(0,len(txt),3500)):
        lines.append(json.dumps(dict(session_id=sid,turn_uuid=str(i),seq=i,ts=ts,role='user',harness='documents',blocks=[dict(block_type='text',text=name+'\n'+txt[pos:pos+3500])]),ensure_ascii=False))
    tmp=out.with_suffix('.tmp')
    tmp.write_text('\n'.join(lines)+'\n',encoding='utf8')
    tmp.rename(out)
    index(out.parent)
    return 'Документ добавлен'
def remove(k):
    if k not in data:raise ValueError('Запись не найдена')
    if any(not p.name.startswith('doc-') for p in (W/'inbox').glob('*.funes.jsonl')):raise ValueError('В папке импорта есть сторонние записи. Нужна ручная проверка.')
    old=C/('Before-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
    new=B/('rebuild-'+secrets.token_hex(4))
    new.mkdir()
    for folder in ['chats','inbox']:
        shutil.copytree(W/folder,new/folder)
        for f in (new/folder).glob('*.funes.jsonl'):
            if f.name.removesuffix('.funes.jsonl') in {r['id'] for r in data[k]}:f.unlink()
    excluded=set(load(W/'excluded.json',[]))
    if not k.startswith('doc-'):excluded.add(k)
    write(new/'excluded.json',sorted(excluded))
    for folder in ['chats','inbox']:index(new/folder,new)
    W.rename(old)
    try:new.rename(W)
    except Exception:
        old.rename(W)
        raise
    cache.clear()
    return 'Исключено из памяти. Старая база сохранена в Copies.'
gate=threading.Lock()
job=''
result=''
last=''
seq=0
def perform(action,d):
    global job,result,last,seq
    if not gate.acquire(False):return False
    job={'upgrade':UPGRADE,'scheduled':'Резервное копирование','sync':'Синхронизация','import':'Импорт документа','remove':'Пересборка памяти','backup':'Создание архива','transfer':'Подготовка переноса','start':'Проверка памяти'}[action]
    def worker():
        global job,result,last,seq,restarting
        try:
            flag('busy')
            message=''
            if action=='upgrade':
                updater.handoff(d.get('commit'),parent)
                restarting=True
                result=''
                return
            if action=='scheduled':message=plans.run(bool(d.get('auto')))
            elif action=='sync':
                src=source()
                if not cfg['sync'] or not src or not (src/'sessions').is_dir():raise ValueError('Папка чатов не найдена. Проверьте подключение.')
                run([B/'runtime/python.exe','-B',B/'sync.py',src,'--once'])
                report=load(B/'sync-status.json',{})
                if report.get('status')!='ok':raise ValueError('Проверьте журнал синхронизации')
                last=report['time']
                message='Синхронизация завершена'
                flag('problem',False)
            elif action=='import':message=import_doc(d)
            elif action=='remove':message=remove(d['id'])
            elif action in ('backup','transfer'):message='Готово: '+pack(action=='transfer')
            if action!='scheduled':refresh()
            result=message
            if message and (action!='sync' or not d.get('auto')):log(message)
        except Exception as e:
            result='Ошибка: '+str(e)[:280]
            log(result)
            if action=='upgrade' and (B/'.updates').is_dir():
                updates.report(B,result)
            if action in ('sync','start'):flag('problem')
        finally:
            flag('busy',False)
            seq+=1
            job=''
            gate.release()
    threading.Thread(target=worker,daemon=True).start()
    return True
def scheduler():
    global last
    last=load(B/'sync-status.json',{}).get('time','')
    if not trial:perform('start',{})
    due=0
    while True:
        time.sleep(1)
        if restarting or has('exit'):
            if not job:server.shutdown();return
            continue
        if not job and not plans.lock.locked() and plans.due():
            if perform('scheduled',{'auto':True}):continue
        if has('now'):flag('now',False);due=0
        if cfg['sync'] and not has('pause-sync') and not job and time.monotonic()>=due:
            if perform('sync',{'auto':True}):due=time.monotonic()+cfg['seconds']
def search(d):
    q=d['q'].strip()[:300]
    if not q:return []
    matches=[]
    if d.get('semantic'):
        out=fun('recall','--oneline','-k','12','--candidates','12','--',q)
        ids={r['id']:k for k,rows in data.items() for r in rows}
        for sid,a,b in re.findall(r'→ get (\S+) --from (\d+) --to (\d+)',out):
            k=ids.get(sid)
            if not k:continue
            rows=[r for r in data[k] if r['id']==sid and int(a)<=r['seq']<=int(b)]
            if rows:matches.append((k,next((r for r in rows if q.casefold() in r['text'].casefold()),rows[len(rows)//2])))
    else:
        for it in catalog:
            for r in reversed(data[it['id']]):
                if q.casefold() in r['text'].casefold():matches.append((it['id'],r))
                if len(matches)>=100:break
            if len(matches)>=100:break
    hits=[]
    for k,r in matches:
        i=max(0,r['text'].casefold().find(q.casefold())-80)
        hits.append(dict(id=k,ts=r['ts'],seq=r['seq'],sid=r['id'],text=r['text'][i:i+330]))
    return hits
def api(a,d):
    global cfg
    if a=='status':
        return dict(**metrics,update=updater.info(),plan=plans.info(),job=job,seq=seq,result=result,last=last,paused=has('pause-sync'),error=has('problem'),sync=cfg['sync'],interval=cfg['seconds'],folder=str(W),startup=(Path(os.environ['APPDATA'])/'Microsoft/Windows/Start Menu/Programs/Startup/Funes Admin.lnk').exists(),items=catalog,copies=[dict(name=p.name,time=datetime.fromtimestamp(p.stat().st_mtime).isoformat()) for p in sorted(C.iterdir(),key=lambda x:x.stat().st_mtime,reverse=True) if p.suffix!='.partial'])
    if a=='update-check':return updater.check()
    if a=='connection':return connector.inspect(B,source)
    if a=='connect':
        state=connector.connect(B,source)
        log('Проверено подключение MCP')
        return state
    if a=='pick-folder':return pick()
    if a=='save-plan':
        if plans.lock.locked():raise ValueError('Дождитесь завершения резервного копирования')
        return plans.save(d)
    if a=='make-archive':
        if not perform('scheduled',{'auto':False}):raise ValueError('Идет другая операция')
        return True
    if a=='show-backups':
        os.startfile(str(plans.target(plans.cfg['folder'])))
        return True
    if a=='read':return data[d['id']]
    if a=='search':return search(d)
    if a=='logs':return tail(B/'events.log')+'\n'+tail(B/'sync.log')+'\n'+str(load(B/'sync-status.json',{}).get('errors',[]))
    if a=='pause':flag('pause-sync',d['on']);flag('now');log('Пауза' if d['on'] else 'Синхронизация включена')
    elif a=='startup':flag('startup-on' if d['on'] else 'startup-off')
    elif a=='folder':flag('open-folder')
    elif a=='settings':
        if d['seconds'] not in [60,180,300,900]:raise ValueError('Недопустимый интервал')
        if d['on'] and not source():raise ValueError('Не найдена папка с чатами на этом ПК')
        cfg.update(sync=bool(d['on']),seconds=d['seconds'])
        write(B/'settings.json',cfg)
        flag('now')
        log('Настройки обновлены')
    elif a in ('import','backup','transfer','sync','remove','upgrade'):
        if a=='sync' and (not cfg['sync'] or has('pause-sync')):raise ValueError('Сначала включите синхронизацию')
        if not perform(a,d):raise ValueError('Сейчас идет другая операция')
    else:raise ValueError('Неизвестный запрос')
    return True
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def reply(self,code,blob,mime='application/json'):
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(blob)))
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('X-Content-Type-Options','nosniff')
        self.end_headers()
        self.wfile.write(blob)
    def do_GET(self):
        if self.headers.get('Host')!=HOST or self.path not in ['/','/ui.js','/ui.css']:return self.reply(404,b'{}')
        p=P/('index.html' if self.path=='/' else self.path[1:])
        blob=p.read_bytes()
        if self.path=='/' and has('work-profile'):
            blob=blob.replace('Локальная память'.encode(),'Рабочая память'.encode()).replace('ЛОКАЛЬНАЯ ПАМЯТЬ'.encode(),'РАБОЧАЯ ПАМЯТЬ'.encode())
        self.reply(200,blob,{'.js':'text/javascript','.css':'text/css','.html':'text/html'}[p.suffix])
    def do_POST(self):
        if trial and not has('ready'):return self.reply(503,b'{}')
        key=self.headers.get('X-Panel','')
        if self.headers.get('Host')!=HOST or self.headers.get('Origin')!='http://'+HOST or not authorized(key):return self.reply(403,b'{}')
        try:
            n=int(self.headers.get('Content-Length',0))
            if not 0<n<7500000:raise ValueError('Неверный размер запроса')
            d=json.loads(self.rfile.read(n))
            if self.path=='/pair':
                if not secrets.compare_digest(key,K):return self.reply(403,b'{}')
                v=pair_device(d.get('previous'))
            elif self.path=='/forget':v=forget_device(key)
            elif self.path in ('/status','/read','/logs','/search','/connection','/update-check','/pick-folder'):
                v=api(self.path[1:],d)
            else:
                with changes:
                    if restarting or job==UPGRADE:raise ValueError('Дождитесь обновления панели.')
                    v=api(self.path[1:],d)
            self.reply(200,json.dumps(v,ensure_ascii=False).encode())
        except Exception as e:self.reply(400,json.dumps(dict(error=str(e)[:250])).encode())
def watch():
    kernel=ctypes.WinDLL('kernel32')
    kernel.OpenProcess.restype=ctypes.c_void_p
    h=kernel.OpenProcess(0x100000,False,parent)
    if not h:return
    if kernel.WaitForSingleObject(ctypes.c_void_p(h),-1)==0:
        while job:time.sleep(1)
        server.shutdown()
if __name__=='__main__':
    try:
        server=ThreadingHTTPServer(('127.0.0.1',8787),Handler)
        threading.Thread(target=watch,daemon=True).start()
        if trial:
            if not re.fullmatch('[a-f0-9]{24}',trial):raise ValueError('Неверный номер обновления')
            stage=B/'.updates'/trial
            refresh()
            (stage/'ready').touch()
            def accept():
                for _ in range(300):
                    if (stage/'accepted').exists():
                        shutil.rmtree(stage,ignore_errors=True)
                        flag('ready')
                        scheduler()
                        return
                    if has('exit'):break
                    time.sleep(.25)
                server.shutdown()
        else:flag('ready')
        threading.Thread(target=accept if trial else scheduler,daemon=True).start()
        server.serve_forever()
        flag('ready',False)
    except Exception:
        (B/'panel-error.log').write_text(traceback.format_exc(),encoding='utf8')
        sys.exit(1)
