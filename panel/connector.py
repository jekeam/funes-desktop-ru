"""Local MCP registration in an existing desktop client profile."""
from pathlib import Path
import os,json,secrets,threading,subprocess,tomllib,shutil,tempfile
from datetime import datetime
LOCK=threading.Lock()

def config_path(source):
    root=source()
    if not root or not (root/'sessions').is_dir():
        raise ValueError('Откройте клиент и создайте первый чат. Если профилей несколько, задайте source в settings.json.')
    path=root/'config.toml'
    if root.is_symlink() or root.is_junction() or path.is_symlink() or not path.is_file():
        raise ValueError('Не найден обычный файл config.toml в профиле клиента.')
    return path

def values(base):
    return dict(command=str(base/'funes-x86_64-windows.exe'),args=['mcp','local'],
        env=dict(FUNES_HOME=str(base/'work'),HF_HUB_CACHE=str(base/'models'),HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1'))

def inspect(base,source):
    try:
        p=config_path(source)
        raw=p.read_bytes()
        doc=tomllib.loads(raw.decode('utf-8-sig'))
        servers=doc.get('mcp_servers',{})
        wanted=values(base)
        for k,entry in servers.items():
            if not isinstance(entry,dict):continue
            if (Path(entry.get('command',''))==Path(wanted['command']) and
                Path(entry.get('env',{}).get('FUNES_HOME',''))==base/'work' and
                entry.get('args') in (['mcp'],['mcp','local'])):
                if entry.get('enabled',True) is False:raise ValueError('Сервер уже добавлен, но выключен в настройках клиента.')
                return dict(connected=True,available=True,name=k,profile=p.parent.name)
        if 'funes_local' in servers or 'funes_work' in servers:
            raise ValueError('Обнаружена другая регистрация Funes. Проверьте ее в клиенте. Настройки не изменены.')
        return dict(connected=False,available=True,name='funes_local',profile=p.parent.name)
    except ValueError as e:return dict(connected=False,available=False,error=str(e) if not isinstance(e,tomllib.TOMLDecodeError) else 'Проверьте синтаксис config.toml.')
    except Exception:return dict(connected=False,available=False,error='Не удалось прочитать профиль клиента.')

def probe(base):
    target=values(base)
    env=dict(os.environ,**target['env'])
    env.pop('FUNES_MEMORY',None)
    requests=[
        dict(id=1,method='initialize',params=dict(protocolVersion='2025-03-26',capabilities={},clientInfo=dict(name='FunesDesktop',version='1'))),
        dict(method='notifications/initialized'),
        dict(id=2,method='tools/list',params={})]
    buf=''.join(json.dumps(dict(jsonrpc='2.0',**r))+'\n' for r in requests)
    r=subprocess.run([target['command'],*target['args']],cwd=base,env=env,input=buf.encode(),capture_output=True,timeout=25,creationflags=subprocess.CREATE_NO_WINDOW)
    for line in r.stdout.splitlines():
        res=json.loads(line)
        if res.get('id')==2 and {'get','recall'}<={t['name'] for t in res.get('result',{}).get('tools',[])}:return True
    raise ValueError('Локальный MCP не ответил. Настройки не изменены.')

def connect(base,source):
    with LOCK:
        p=config_path(source)
        raw=p.read_bytes()
        state=inspect(base,source)
        if not state['available']:raise ValueError(state['error'])
        probe(base)
        if state['connected']:return state
        target=values(base)
        def fmt(x):return json.dumps(x,ensure_ascii=False)
        lines=['','[mcp_servers.funes_local]','command = '+fmt(target['command']),'args = '+fmt(target['args']),'','[mcp_servers.funes_local.env]']
        lines.extend(k+' = '+fmt(v) for k,v in target['env'].items())
        update=raw+('\n'+'\n'.join(lines)+'\n').encode()
        parsed=tomllib.loads(update.decode('utf-8-sig'))
        if parsed['mcp_servers']['funes_local']!=target:raise ValueError('Не удалось проверить настройки')
        backup=p.with_name('config.toml.before-funes-'+datetime.now().strftime('%Y%m%d%H%M%S')+'-'+secrets.token_hex(3))
        with tempfile.NamedTemporaryFile(dir=p.parent,delete=False) as t:
            tmp=Path(t.name)
            t.write(update)
        try:
            if p.read_bytes()!=raw:raise ValueError('Настройки изменились. Повторите подключение.')
            with backup.open('xb') as f:f.write(raw)
            tmp.replace(p)
        finally:tmp.unlink(missing_ok=True)
        return inspect(base,source)
