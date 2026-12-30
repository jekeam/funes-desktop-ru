import os,sys,json,time,subprocess,re,hashlib,msvcrt
from pathlib import Path
from compression import zstd
from datetime import datetime,timezone
base=Path(__file__).resolve().parent
home=base/'work'
dest=home/'chats'
dest.mkdir(exist_ok=True)
root=Path(sys.argv[1])
env=dict(os.environ,FUNES_HOME=str(home),HF_HUB_CACHE=str(base/'models'),HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
env.pop('FUNES_MEMORY',None)
state=base/'sync-state.json'
status=base/'sync-status.json'
def save(p,data):
    tmp=p.with_suffix('.tmp')
    tmp.write_bytes(data)
    tmp.replace(p)
def sync():
    old=json.loads(state.read_bytes()) if state.exists() else {}
    owners={}
    for path,v in old.items():
        if v[2]: owners[v[2]]=Path(path).name.removesuffix('.zst')
    excluded=set(json.loads((home/'excluded.json').read_bytes())) if (home/'excluded.json').exists() else set()
    new={}
    errors=[]
    dirty=False
    for folder in ('sessions','archived_sessions'):
        for p in (root/folder).rglob('*.jsonl*'):
            if not p.name.endswith(('.jsonl','.jsonl.zst')): continue
            try:
                st=p.stat()
                key=str(p.relative_to(root))
                sig=[st.st_size,st.st_mtime_ns]
                if key in old and old[key][:2]==sig and (not old[key][2] or owners[old[key][2]]==p.name.removesuffix('.zst')) and (not old[key][2] or (dest/old[key][2]).exists()):
                    new[key]=old[key]
                    continue
                with (zstd.open if p.suffix=='.zst' else open)(p,'rb') as f:
                    meta=json.loads(next(f))['payload']
                    if isinstance(meta.get('source'),dict) and 'subagent' in meta['source']:
                        new[key]=sig+['',0,'subagent']
                        continue
                    sid=meta.get('session_id') or meta['id']
                    if not re.fullmatch('[a-zA-Z0-9_-]+',sid): raise ValueError()
                    if sid in excluded:
                        new[key]=sig+['',0,'excluded']
                        continue
                    name=p.name.removesuffix('.zst')
                    if owners.setdefault(sid+'.funes.jsonl',name)!=name:
                        sid+='-'+hashlib.sha256(name.encode()).hexdigest()[:12]
                    rows=[]
                    for line in f:
                        if not line.endswith(b'\n'):
                            try: json.loads(line)
                            except ValueError: break
                        r=json.loads(line)
                        m=r.get('payload') or {}
                        if r.get('type')!='response_item' or m.get('type')!='message': continue
                        role=m.get('role')
                        if role!='user' and not (role=='assistant' and m.get('phase') in ('final_answer',None)): continue
                        parts=[c.get('text','') for c in m.get('content',[]) if c.get('type') in ('input_text','output_text','text')]
                        text='\n'.join(parts).strip()
                        if not text or text.startswith(('# AGENTS.md instructions','<environment_context>','<send_user_message_question_reply>','<turn_aborted>','<permissions instructions>','<app-context>','<skill>')): continue
                        text=re.sub(r'(?i)\b(password|passwd|api[_-]?key|token|пароль|secret)\s*[:=]\s*[^\s,;]+',r'\1=[hidden]',text)
                        text=re.sub(r'(?:sk-|hf_|ghp_)[a-zA-Z0-9_-]{16,}|-----BEGIN [^-]*PRIVATE KEY-----.*?-----END [^-]*PRIVATE KEY-----','[hidden]',text,flags=re.S)
                        ts=datetime.fromisoformat(r['timestamp']).astimezone(timezone.utc).isoformat().replace('+00:00','Z')
                        uid=hashlib.sha256((ts+role+text).encode()).hexdigest()[:32]
                        rows.append(json.dumps(dict(session_id=sid,turn_uuid=uid,seq=len(rows),ts=ts,role=role,harness='desktop',blocks=[dict(block_type='text',text=text)]),ensure_ascii=False))
                out=dest/(sid+'.funes.jsonl')
                if rows:
                    data=('\n'.join(rows)+'\n').encode()
                    if not out.exists() or out.read_bytes()!=data: save(out,data)
                new[key]=sig+[out.name if rows else '',len(rows),'chat']
                dirty=True
            except Exception as e: errors.append([p.name,type(e).__name__])
    report=dict(time=datetime.now().isoformat(),files=len(new),chats=sum(bool(v[2]) for v in new.values()),messages=sum(v[3] for v in new.values()),subagents=sum(v[4]=='subagent' for v in new.values()),errors=errors)
    report['threads']=len({v[2][:36] for v in new.values() if v[2]})
    if dirty:
        report['status']='indexing'
        save(status,json.dumps(report).encode())
        with (base/'sync.log').open('wb') as log:
            result=subprocess.run([base/'funes-x86_64-windows.exe','index','--yes','--multilingual',dest],env=env,stdout=log,stderr=log,creationflags=subprocess.CREATE_NO_WINDOW)
        if result.returncode:
            report['status']='index error'
            save(status,json.dumps(report).encode())
            return 1
    if new!=old: save(state,json.dumps(new).encode())
    report['status']='partial' if errors else 'ok'
    save(status,json.dumps(report).encode())
    return int(bool(errors))
lock=(base/'sync.lock').open('a+b')
while True:
    try:
        msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        break
    except OSError:
        if '--wait' not in sys.argv: sys.exit(0)
        time.sleep(10)
while True:
    if (base/'pause-sync.flag').exists():
        time.sleep(10)
        continue
    try: rc=sync()
    except Exception as e:
        save(status,json.dumps(dict(status=type(e).__name__,time=datetime.now().isoformat())).encode())
        rc=1
    if '--once' in sys.argv: sys.exit(rc)
    time.sleep(60)
