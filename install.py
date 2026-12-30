"""Install the local UI outside its source tree. No account data is shipped."""
from pathlib import Path
import argparse,hashlib,os,shutil,subprocess,sys,tempfile,zipfile,urllib.request,json
ROOT=Path(__file__).resolve().parent
EXE='funes-x86_64-windows.exe'
ASSET='https://huggingface.co/buckets/huggingface/funes/resolve/v1.15.0/'+EXE
MODELS=[
('intfloat/multilingual-e5-small','614241f622f53c4eeff9890bdc4f31cfecc418b3','1a55775f53449dac10a2bcbc312469fac40b96d53198c407081a831f81c98477','0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39'),
('Alibaba-NLP/gte-reranker-modernbert-base','f7481e6055501a30fb19d090657df9ec1f79ab2c','13c533d902d6a48fa97375c6856c3e60854f9228ea760e3fc18ebde057e0cf31','2aea6ff4701d063e7e029b6be695a1659f2caaa2ae4fb0e8b18285818271becd')]
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def asset(url,target,digest,cache):
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.is_file() and sha(target)==digest:return
    print('Загрузка и проверка:',target.name,flush=True)
    part=target.with_suffix(target.suffix+'.download')
    if cache:shutil.copyfile(cache,part)
    else:
        with urllib.request.urlopen(url,timeout=180) as stream,part.open('wb') as out:
            shutil.copyfileobj(stream,out,1024*1024)
    if sha(part)!=digest:raise ValueError('Не совпадает SHA-256: '+target.name)
    part.replace(target)
def restore(archive,work):
    """Extract only the data from our own work format to a new staging directory."""
    if work.exists():raise ValueError('Папка уже существует')
    with zipfile.ZipFile(archive) as z:
        records=[item for item in z.infolist() if item.filename.startswith('work/') and not item.is_dir()]
        if not any(r.filename.startswith('work/memory/') for r in records):
            raise ValueError('В ZIP нет памяти work/memory')
        if sum(r.file_size for r in records)>shutil.disk_usage(work.parent).free-512*1024**2:raise ValueError('Недостаточно места')
        for r in records:
            names=r.filename.split('/')[1:]
            if any(not n or n.endswith((' ','.')) or os.path.isreserved(n) or '\\' in n or ':' in n for n in names):
                raise ValueError('Недопустимый путь в ZIP')
            p=work.joinpath(*names)
            if not p.resolve().is_relative_to(work.resolve()):raise ValueError('Небезопасный путь')
            p.parent.mkdir(parents=True,exist_ok=True)
            with z.open(r) as src,p.open('xb') as dst:shutil.copyfileobj(src,dst)
def main():
    if not Path(sys.executable).with_name('python314._pth').is_file():raise SystemExit('Запустите Setup.cmd')
    parser=argparse.ArgumentParser()
    parser.add_argument('dest',type=Path)
    parser.add_argument('--cache',type=Path)
    parser.add_argument('--no-launch',action='store_true')
    a=parser.parse_args()
    base=a.dest.resolve()
    print('Папка установки:',base)
    work=base/'work'
    archive=None
    if base==ROOT or base.is_relative_to(ROOT):raise ValueError('Выберите отдельную папку')
    if base.exists() and any(base.iterdir()) and not (base/'.desktop-installed').is_file():
        raise ValueError('Выберите пустую папку. Чужая установка не изменена.')
    fresh=not work.exists()
    if fresh:
        print('1. Новая пустая память (по умолчанию)\n2. Восстановить только память из своего ZIP\n0. Отмена')
        mode=input('Ваш выбор [1]: ').strip() or '1'
        if mode=='2':
            archive=Path(input('Путь к доверенному ZIP: ').strip().strip('"')).resolve(strict=True)
        elif mode!='1':return
    else:
        print('Обновление с сохранением памяти и настроек.')
    base.mkdir(exist_ok=True,parents=True)
    (base/'.desktop-installed').touch()
    cache=a.cache
    asset(ASSET,base/EXE,'4efc727b87d6d71e6d606a442a8d2b7d6d3312d997e5ac4e63e5861aca1b5c88',cache/EXE if cache else None)
    for model,commit,weights,tok in MODELS:
        md=Path('models')/('models--'+model.replace('/','--'))
        for fname,digest in [('model.safetensors',weights),('tokenizer.json',tok)]:
            rel=md/'snapshots'/commit/fname
            asset('https://huggingface.co/'+model+'/resolve/'+commit+'/'+fname,base/rel,digest,cache/rel if cache else None)
        (base/md/'refs').mkdir(exist_ok=True)
        (base/md/'refs/main').write_text(commit,encoding='ascii')
    with tempfile.TemporaryDirectory(dir=base) as tmp:
        stage=Path(tmp)
        compiler=Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
        subprocess.run([compiler,'/nologo','/target:winexe','/codepage:65001','/out:'+str(stage/'Funes.exe'),ROOT/'panel/Tray.cs'],check=True)
        if fresh:
            new=stage/'work'
            if archive:restore(archive,new)
            for name in ('chats','inbox'):(new/name).mkdir(exist_ok=True,parents=True)
            env=dict(os.environ,FUNES_HOME=str(new),HF_HUB_CACHE=str(base/'models'),HF_HUB_OFFLINE='1',HF_HUB_DISABLE_TELEMETRY='1')
            env.pop('FUNES_MEMORY',None)
            if not archive:subprocess.run([base/EXE,'index','--yes','--multilingual',new/'inbox'],env=env,check=True)
            subprocess.run([base/EXE,'status'],env=env,check=True)
            new.rename(work)
        shutil.copytree(Path(sys.executable).parent,base/'runtime',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(ROOT/'panel',base/'panel',dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__'))
        for n in ['Work.cmd','Transfer.cmd','sync.py','START.txt']:shutil.copy2(ROOT/n,base/n)
        (stage/'Funes.exe').replace(base/'Funes.exe')
    if not (base/'settings.json').exists():
        (base/'settings.json').write_text(json.dumps(dict(sync=False,seconds=60)),encoding='utf8')
    print('Готово. Запуск:',base/'Funes.exe')
    if not a.no_launch:subprocess.Popen([base/'Funes.exe'],cwd=base)
if __name__=='__main__':main()
