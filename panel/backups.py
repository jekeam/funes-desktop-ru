"""Local backups. Only verified, registered automatic archives are eligible for rotation."""
from pathlib import Path
from datetime import datetime,timedelta
from contextlib import contextmanager
from tempfile import TemporaryDirectory
import os,json,re,secrets,hashlib,zipfile,stat,time,ctypes,threading,shutil

def stamp(t=None):
    return (t or datetime.now()).isoformat(timespec='seconds')

def following(cfg,t):
    hour,minute=map(int,cfg['clock'].split(':'))
    due=t.replace(hour=hour,minute=minute,second=0,microsecond=0)
    if cfg['freq']=='hour':
        due=due.replace(hour=t.hour)
        return due if due>t else due+timedelta(hours=1)
    if cfg['freq']=='week':
        due+=timedelta(days=(cfg['day']-due.weekday())%7)
        return due if due>t else due+timedelta(days=7)
    return due if due>t else due+timedelta(days=1)

def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def linked(p):
    return bool(p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)

def session_files(folder):
    # Both names may be visible while Codex compresses a transcript. Prefer the
    # original until it disappears, and keep sessions in different folders apart.
    files={}
    for p in folder.rglob('*.jsonl*'):
        if not p.name.endswith(('.jsonl','.jsonl.zst')) or p.is_dir():continue
        plain=p.with_suffix('') if p.suffix=='.zst' else p
        if p==plain or plain not in files:files[plain]=p
    return files.values()

def open_entry(path,name):
    def checked(p,n):
        if linked(p) or p.resolve()!=p.absolute():raise ValueError('В данных есть ссылка. Проверьте '+p.name)
        info=zipfile.ZipInfo.from_file(p,arcname=n,strict_timestamps=False)
        info.compress_type=zipfile.ZIP_STORED if n.endswith('.zst') else zipfile.ZIP_DEFLATED
        return p.open('rb'),info

    # Resolve the name and size before starting a ZIP member. Never switch
    # sources after writing any bytes, or mask failures outside the chat logs.
    try:
        return checked(path,name)
    except FileNotFoundError:
        if not name.startswith(('chats/sessions/','chats/archived_sessions/')):raise
    other=path.with_suffix('') if path.suffix=='.zst' else path.with_suffix('.jsonl.zst')
    alternate=name.rsplit('/',1)[0]+'/'+other.name
    try:
        return checked(other,alternate)
    except FileNotFoundError:
        # A rename can briefly leave neither file visible. Recheck just this
        # directory once. A genuinely missing session must fail the backup.
        time.sleep(0.2)
        current=set(path.parent.iterdir())
        if path in current:return checked(path,name)
        if other in current:return checked(other,alternate)
        raise FileNotFoundError('Файл переписки исчез во время копирования. Проверьте '+path.name) from None

def pick():
    from ctypes import wintypes as w
    class Browse(ctypes.Structure):
        _fields_=[('owner',w.HWND),('root',ctypes.c_void_p),('display',w.LPWSTR),('title',w.LPCWSTR),('flags',w.UINT),('callback',ctypes.c_void_p),('data',w.LPARAM),('image',ctypes.c_int)]
    ole=ctypes.OleDLL('ole32')
    shell=ctypes.WinDLL('shell32')
    ole.OleInitialize(None)
    ptr=None
    try:
        display=ctypes.create_unicode_buffer(260)
        info=Browse(None,None,ctypes.cast(display,w.LPWSTR),'Папка для резервных копий Funes',0x51,None,0,0)
        shell.SHBrowseForFolderW.restype=ctypes.c_void_p
        ptr=shell.SHBrowseForFolderW(ctypes.byref(info))
        if not ptr:return ''
        out=ctypes.create_unicode_buffer(260)
        if not shell.SHGetPathFromIDListW(ctypes.c_void_p(ptr),out):raise ValueError('Выберите папку на диске')
        return out.value
    finally:
        if ptr:ctypes.windll.ole32.CoTaskMemFree(ctypes.c_void_p(ptr))
        ctypes.windll.ole32.OleUninitialize()

class Backups:
    def __init__(self,base,source,write,log,cli):
        self.cli=cli
        self.base,self.source,self.write,self.log=base,source,write,log
        self.path=base/'backup-plan.json'
        self.hpath=base/'backup-history.json'
        self.cfg=dict(enabled=False,folder=str(base/'Backups'),freq='day',day=4,clock='20:00',keep=7,parts=['memory','chats','settings','atif'],due='',error='',last='',retry='',owner=secrets.token_hex(8))
        self.records=[]
        self.details=''
        self.next_try=0
        self.lock=threading.Lock()
        try:
            if self.path.exists():self.cfg.update(json.loads(self.path.read_bytes()))
            if self.hpath.exists():self.records=json.loads(self.hpath.read_bytes())
        except Exception:
            self.cfg.update(enabled=False,error='Проверьте файлы настроек резервного копирования.')
    def info(self):
        c=self.cfg.copy()
        c.pop('owner',None)
        c['history']=[{k:v for k,v in x.items() if k!='hash'} for x in reversed(self.records) if x['folder']==c['folder']][:100]
        c['details']=self.details
        return c
    def due(self):
        c=self.cfg
        return c['enabled'] and c['due'] and stamp()>=max(c['due'],c.get('retry','')) and time.monotonic()>=self.next_try
    def target(self,value,create=False):
        if not isinstance(value,str) or not re.match(r'^[A-Za-z]:[\\/]|^\\\\[^\\?.]',value):raise ValueError('Введите полный путь к папке')
        p=Path(value).resolve()
        src=self.source()
        blocked=[self.base/x for x in ('work','runtime','panel','models')]
        if src:blocked.append(src.resolve())
        if p==self.base or any(p.is_relative_to(x) for x in blocked):raise ValueError('Выберите папку вне источников копирования')
        if create:p.mkdir(parents=True,exist_ok=True)
        if not p.is_dir():raise ValueError('Папка для копий недоступна')
        return p
    def save(self,d):
        with self.lock:
            c=self.cfg.copy()
            if d['freq'] not in ('hour','day','week') or d['day'] not in range(7) or not re.fullmatch(r'(?:[01]\d|2[0-3]):[0-5]\d',d['clock']):raise ValueError('Проверьте расписание')
            if type(d['keep'])!=int or not 1<=d['keep']<=365:raise ValueError('Укажите от 1 до 365 копий')
            parts=[k for k in ('memory','chats','settings','atif') if k in d['parts']]
            if not parts:raise ValueError('Выберите хотя бы один раздел')
            if d['enabled'] or d['folder']!=c['folder']:
                p=self.target(d['folder'].strip(),True)
                probe=p/('.funes-'+secrets.token_hex(12)+'.tmp')
                with probe.open('xb') as f:f.write(b'check')
                probe.unlink()
                if c['folder']!=str(p):c['last']=''
                c['folder']=str(p)
            c.update(enabled=bool(d['enabled']),parts=parts,freq=d['freq'],day=d['day'],clock=d['clock'],keep=d['keep'],error='',retry='')
            c['due']=stamp(following(c,datetime.now())) if c['enabled'] else ''
            self.write(self.path,c)
            self.cfg=c
            self.next_try=0
            self.log('Расписание резервного копирования сохранено')
            return self.info()
    def sources(self,c):
        src=self.source()
        parts=c['parts']
        if 'memory' in parts:
            work=self.base/'work'
            if not (work/'memory').is_dir():raise ValueError('Нет папки памяти')
            for p in work.rglob('*'):
                if p.is_file() and not p.name.endswith(('.tmp','.lock')):
                    yield p,p.relative_to(self.base).as_posix()
        if 'chats' in parts:
            if not src or not (src/'sessions').is_dir():raise ValueError('Исходные чаты на этом ПК не найдены')
            for part in ('sessions','archived_sessions'):
                for p in session_files(src/part):
                    yield p,'chats/'+p.relative_to(src).as_posix()
            if (src/'session_index.jsonl').is_file():yield src/'session_index.jsonl','chats/session_index.jsonl'
        if 'settings' in parts:
            for name in ('settings.json','backup-plan.json'):
                if (self.base/name).is_file():yield self.base/name,'settings/panel/'+name
            if src:
                for name in ('config.toml','AGENTS.md','hooks.json'):
                    if (src/name).is_file():yield src/name,'settings/client/'+name
    @contextmanager
    def export_files(self,enabled):
        if not enabled:
            yield []
            return
        self.details='Экспорт сессий в ATIF'
        with TemporaryDirectory(prefix='.atif-',dir=self.base) as tmp:
            folder=Path(tmp)/'atif'
            summary=self.cli('export',folder)
            paths=sorted(folder.glob('*.json'))
            ids=set()
            for f in paths:
                item=json.loads(f.read_bytes())
                if (item.get('schema_version')!='ATIF-v1.7' or not item.get('session_id')
                    or not isinstance(item.get('steps'),list) or not item['steps']):
                    raise ValueError('Некорректный файл экспорта ATIF: '+f.name)
                ids.add(item['session_id'])
            count=re.search(r'exported\s+(\d+)',summary)
            if not paths or len(ids)!=len(paths) or (count and int(count[1])!=len(paths)):
                raise ValueError('Не удалось проверить количество сессий ATIF')
            self.log('Экспорт ATIF: '+str(len(paths))+' сессий')
            yield [(f,'atif/'+f.name) for f in paths]
    def archive(self,c,auto):
        with self.export_files('atif' in c['parts']) as exported:
            return self.make_zip(c,auto,exported)
    def make_zip(self,c,auto,exported):
        folder=self.target(c['folder'])
        root='Auto' if auto else 'Manual'
        name='Funes-'+root+'-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'-'+secrets.token_hex(4)+'.zip'
        final=folder/name
        tmp=folder/(name+'.partial')
        entries=[*exported,*self.sources(c)]
        sizes=[]
        if not entries:raise ValueError('Не найдены данные для архива')
        for part,prefix in [('memory','work/'),('chats','chats/sessions/'),('settings','settings/')]:
            if part in c['parts'] and not any(n.startswith(prefix) for _,n in entries):raise ValueError('Один из выбранных разделов пуст')
        manifest=dict(owner=c['owner'],created=stamp(),auto=auto,parts=c['parts'],count=len(entries),atif_sessions=len(exported))
        with tmp.open('xb') as fp:
            try:
                with zipfile.ZipFile(fp,'w',zipfile.ZIP_DEFLATED,compresslevel=2,strict_timestamps=False) as z:
                    for i,(p,n) in enumerate(entries):
                        self.details='Файлов: '+str(i+1)+' из '+str(len(entries))
                        source,info=open_entry(p,n)
                        with source as f,z.open(info,'w',force_zip64=info.file_size>=2**31) as out:
                            remaining=info.file_size
                            sizes.append((info.filename,remaining))
                            while remaining:
                                block=f.read(min(remaining,1024*1024))
                                if not block:raise OSError('Размер файла изменился, повторите копирование')
                                out.write(block)
                                remaining-=len(block)
                    z.writestr('manifest.json',json.dumps(manifest,ensure_ascii=False))
                    z.writestr('START.txt',HELP)
                fp.flush()
                os.fsync(fp.fileno())
            except Exception:
                fp.close()
                tmp.unlink(missing_ok=True)
                raise
        try:
            self.details='Проверка ZIP'
            with zipfile.ZipFile(tmp) as z:
                if z.testzip() or len(z.namelist())!=len(entries)+2 or any(z.getinfo(n).file_size!=sz for n,sz in sizes):raise ValueError('Ошибка проверки ZIP')
            record=dict(folder=str(folder),name=name,time=stamp(),auto=auto,size=tmp.stat().st_size,parts=c['parts'],hash=digest(tmp))
            tmp.rename(final)
            return record
        finally:tmp.unlink(missing_ok=True)
    def rotate(self,c):
        folder=self.target(c['folder'])
        auto=[r for r in self.records if r['auto'] and r['folder']==str(folder)]
        removed=[]
        for r in auto[:-c['keep']]:
            n=r['name']
            if not re.fullmatch(r'Funes-Auto-\d{8}-\d{6}-[a-f0-9]{8}\.zip',n):continue
            p=folder/n
            if not p.exists():removed.append(n);continue
            if linked(p) or p.resolve().parent!=folder or p.stat().st_size!=r['size'] or digest(p)!=r['hash']:
                self.log('Ротация пропустила измененный архив '+n)
                continue
            with zipfile.ZipFile(p) as z:
                meta=json.loads(z.read('manifest.json'))
                if meta.get('owner')!=c['owner'] or meta.get('auto') is not True:continue
            p.unlink()
            removed.append(n)
            self.log('Ротация удалила '+n)
        if removed:
            new=[r for r in self.records if r['folder']!=str(folder) or r['name'] not in removed]
            self.write(self.hpath,new)
            self.records=new
    def run(self,auto):
        with self.lock:
            c=self.cfg.copy()
            try:
                if not self.path.exists():self.write(self.path,c)
                record=self.archive(c,auto)
                new=self.records+[record]
                self.write(self.hpath,new)
                self.records=new
                c.update(last=record['time'],error='',retry='')
                if auto:c['due']=stamp(following(c,datetime.now()))
                self.write(self.path,c)
                self.cfg=c
                if auto:self.rotate(c)
                return 'Архив проверен: '+record['name']
            except Exception as e:
                c['error']=str(e)[:280]
                if auto:
                    c['retry']=stamp(datetime.now()+timedelta(minutes=15))
                    self.next_try=time.monotonic()+900
                self.cfg=c
                self.write(self.path,c)
                raise
            finally:self.details=''

HELP="""Локальная резервная копия Funes. Содержит только выбранные разделы.
Закройте панель через меню трея и завершите приложения, использующие файлы.
Сначала распакуйте ZIP в новую пустую папку. Сохраните прежние данные отдельно.
atif - штатный экспорт Funes в формате ATIF v1.7 JSON. По одному файлу на экспортированную сессию. Для восстановления базы используйте work.
work - рабочая память. Верните ее рядом с Funes.exe вместо прежней папки work.
chats - исходные локальные записи сессий, архив и индекс, если он доступен. Для импорта используйте совместимую версию клиента. Облачная история сюда не входит.
settings/panel - настройки Funes. Проверьте пути перед запуском. При переносе на другой компьютер настройте расписание заново.
settings/client - выбранные настройки приложения. Не заменяйте ими действующие настройки без сверки.
В архиве нет программы и моделей. Для другого ПК используйте также раздел переноса.
Архив не зашифрован и может содержать конфиденциальную информацию.
"""
