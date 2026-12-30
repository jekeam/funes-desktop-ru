"""Manual updates of the desktop files only. No installer or user data from the ZIP."""
import ctypes
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

REPO = 'jekeam/funes-desktop-ru'
API = 'https://api.github.com/repos/' + REPO
FILES = ('panel/server.py', 'panel/updates.py', 'panel/connector.py', 'panel/backups.py',
         'panel/Tray.cs', 'panel/index.html', 'panel/ui.js', 'panel/ui.css',
         'sync.py', 'Work.cmd', 'Transfer.cmd')
PROGRAM = FILES + ('Funes.exe',)
CONFIG = ('settings.json', 'backup-plan.json', 'backup-history.json', 'sync-state.json',
          'sync-status.json', 'pause-sync.flag', 'work-profile.flag')
LIMIT = 16 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'Funes-Desktop-RU', 'Cache-Control': 'no-cache'})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=20) as r:
            data = r.read(LIMIT + 1)
    except urllib.error.HTTPError as error:
        if error.code in (403, 429):
            raise ValueError('GitHub ограничил запросы. Повторите проверку позже.') from error
        raise ValueError('Ошибка GitHub HTTP ' + str(error.code)) from error
    except OSError as error:
        raise ValueError('Нет связи с GitHub. Проверьте подключение и повторите попытку.') from error
    if len(data) > LIMIT:
        raise ValueError('Превышен размер пакета обновления.')
    return data


def oid(value):
    if not re.fullmatch('[a-f0-9]{40}', value):
        raise ValueError('Неверный идентификатор версии.')
    return value


def latest():
    head = json.loads(download(API + '/commits/main'))
    commit = oid(head['sha'])
    tree = oid(head['commit']['tree']['sha'])
    index = json.loads(download(API + '/git/trees/' + tree + '?recursive=1'))
    blobs = {e['path']: oid(e['sha']) for e in index['tree'] if e['mode'] in ('100644', '100755')}
    if index['sha'] != tree or index['truncated'] or not all(n in blobs for n in FILES):
        raise ValueError('Версия на GitHub несовместима с этой панелью.')
    return commit, blobs


def git_blob(data):
    return hashlib.sha1(b'blob %d\0' % len(data) + data, usedforsecurity=False).hexdigest()


def installed(base):
    return {n: git_blob((base/n).read_bytes().replace(b'\r\n', b'\n')) if (base/n).is_file() else '' for n in FILES}


def build(blobs):
    return hashlib.sha256(''.join(blobs[n] for n in FILES).encode()).hexdigest()[:10]


def fetch(commit, blobs, dest):
    archive = download('https://codeload.github.com/' + REPO + '/zip/' + oid(commit))
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        prefix = REPO.split('/')[1] + '-' + commit + '/'
        for n in FILES:
            entries = [e for e in z.infolist() if e.filename == prefix + n]
            if len(entries) != 1 or not 0 < entries[0].file_size <= 2 * 1024 * 1024:
                raise ValueError('Поврежден пакет обновления.')
            data = z.read(entries[0])
            # GitHub archives apply the checkout line endings from .gitattributes.
            data = data.replace(b'\r\n', b'\n')
            if git_blob(data) != blobs[n]:
                raise ValueError('Файл не соответствует версии на GitHub: ' + n)
            if n.endswith('.py'):
                compile(data, n, 'exec')
            if n.endswith('.cmd'):
                data = data.replace(b'\n', b'\r\n')
            (dest/n).parent.mkdir(exist_ok=True, parents=True)
            (dest/n).write_bytes(data)
    compiler = Path(os.environ['WINDIR'])/'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    subprocess.run([compiler, '/nologo', '/target:winexe', '/codepage:65001',
                    '/out:' + str(dest/'Funes.exe'), dest/'panel/Tray.cs'],
                   check=True, timeout=60, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)


def snapshot(base, stage):
    temp = stage/'before.zip'
    with zipfile.ZipFile(temp, 'x', zipfile.ZIP_DEFLATED, compresslevel=2) as z:
        for n in PROGRAM + CONFIG:
            if (base/n).is_file():
                z.write(base/n, n)
        for p in (base/'work').rglob('*'):
            if p.is_file():
                z.write(p, p.relative_to(base))
    with zipfile.ZipFile(temp) as z:
        if z.testzip():
            raise ValueError('Не удалось проверить резервную копию.')
    temp.replace(base/'.updates/before.zip')


def report(base, message):
    p = base/'.updates/result.txt'
    tmp = p.with_suffix('.tmp')
    tmp.write_text(message, encoding='utf8')
    tmp.replace(p)


class Manager:
    def __init__(self, base):
        self.base = base
        self.local = installed(base)
        self.lock = threading.Lock()
        self.candidate = None
        self.boot = secrets.token_hex(8)

    def info(self):
        try:
            message = (self.base/'.updates/result.txt').read_text(encoding='utf8')
        except OSError:
            message = ''
        return dict(version=build(self.local), boot=self.boot, message=message)

    def check(self):
        if not self.lock.acquire(False):
            raise ValueError('Проверка уже идет.')
        try:
            self.candidate = None
            commit, blobs = latest()
            available = any(self.local[n] != blobs[n] for n in FILES)
            if available:
                self.candidate = (commit, blobs)
            return dict(commit=commit, version=build(blobs), available=available)
        finally:
            self.lock.release()

    def prepare(self, commit):
        with self.lock:
            if not self.candidate or self.candidate[0] != commit or installed(self.base) != self.local:
                raise ValueError('Проверьте обновления еще раз.')
            root = self.base/'.updates'
            root.mkdir(exist_ok=True)
            if root.resolve() != root or (self.base/'panel').resolve() != self.base/'panel':
                raise ValueError('Нельзя обновлять через ссылки на другие папки.')
            stage = root/secrets.token_hex(12)
            stage.mkdir()
            try:
                fetch(*self.candidate, stage/'new')
                snapshot(self.base, stage)
                return stage
            except Exception:
                shutil.rmtree(stage, ignore_errors=True)
                raise

    def handoff(self, commit, parent):
        stage = self.prepare(commit)
        helper = subprocess.Popen([self.base/'runtime/pythonw.exe', '-B', self.base/'panel/updates.py',
                                   stage.name, str(parent)], cwd=self.base, creationflags=subprocess.CREATE_NO_WINDOW)
        for _ in range(100):
            if helper.poll() is not None:
                break
            if (stage/'waiting').exists():
                (stage/'apply').touch()
                return
            time.sleep(.1)
        raise ValueError('Не удалось запустить обновление.')


def launch(base, trial=''):
    env = dict(os.environ)
    env.pop('FUNES_UPDATE_TRIAL', None)
    if trial:
        env['FUNES_UPDATE_TRIAL'] = trial
    return subprocess.Popen([base/'Funes.exe', '--tray'], env=env, cwd=base, creationflags=subprocess.CREATE_NO_WINDOW)


def healthy(stage, proc):
    end = time.monotonic() + 60
    client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    while proc.poll() is None and time.monotonic() < end:
        if (stage/'ready').exists():
            try:
                with client.open('http://127.0.0.1:8787/ui.js', timeout=2) as response:
                    return response.read(LIMIT) == (stage.parents[1]/'panel/ui.js').read_bytes()
            except OSError:
                pass
        time.sleep(.25)
    return False


def apply(base, stage):
    changed = []
    proc = None
    try:
        for n in PROGRAM:
            old = stage/'old'/n
            old.parent.mkdir(parents=True, exist_ok=True)
            if (base/n).exists():
                shutil.copy2(base/n, old)
            (stage/'new'/n).replace(base/n)
            changed.append(n)
        proc = launch(base, stage.name)
        if not healthy(stage, proc):
            raise RuntimeError('Новая панель не прошла проверку запуска.')
        report(base, 'Установлена версия ' + build(installed(base)) + '.')
        (stage/'accepted').touch()
        # The server removes the trial directory after seeing the acceptance.
        return True
    except Exception as error:
        if proc and proc.poll() is None:
            (base/'exit.flag').touch()
            try:
                proc.wait(timeout=6)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(timeout=5)
        for n in reversed(changed):
            old = stage/'old'/n
            if old.exists():
                old.replace(base/n)
            else:
                (base/n).unlink(missing_ok=True)
        try:
            report(base, 'Возвращена предыдущая версия. ' + str(error)[:160])
        finally:
            launch(base)
        shutil.rmtree(stage, ignore_errors=True)
        return False


def after_exit(base, stage, parent):
    kernel = ctypes.WinDLL('kernel32')
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, parent)
    if not handle:
        return
    (stage/'waiting').touch()
    if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 45000) == 0 and (stage/'apply').exists():
        apply(base, stage)
    else:
        report(base, 'Перезапуск отменен. Повторите проверку.')
        shutil.rmtree(stage, ignore_errors=True)


if __name__ == '__main__':
    base = Path(__file__).resolve().parents[1]
    if re.fullmatch('[0-9a-f]{24}', sys.argv[1]):
        after_exit(base, base/'.updates'/sys.argv[1], int(sys.argv[2]))
