"""Offline test for the Windows updater using synthetic data and a local ZIP."""
import io
from pathlib import Path
import shutil
import sys
import tempfile
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'panel'))
import updates as u


def package(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w') as archive:
        for name, data in files.items():
            if name.endswith('.cmd'):
                data = data.replace(b'\n', b'\r\n')
            archive.writestr('funes-desktop-ru-' + commit + '/' + name, data)
    return out.getvalue()


commit = 'a' * 40
with tempfile.TemporaryDirectory() as tmp:
    base = Path(tmp).resolve()
    (base/'work/memory').mkdir(parents=True)
    (base/'panel').mkdir()
    for name in u.FILES:
        shutil.copyfile(ROOT/name, base/name)
    protected = ('work/memory/test', 'settings.json', 'backup-plan.json', 'other.txt')
    for name in ('Funes.exe', *protected):
        (base/name).write_bytes(b'original')
    files = {n: (base/n).read_bytes().replace(b'\r\n', b'\n') for n in u.FILES}
    blobs = u.installed(base)
    mgr = u.Manager(base)
    with patch.object(u, 'latest', return_value=(commit, blobs)):
        assert not mgr.check()['available']
        files['panel/ui.js'] += b'\n// new\n'
        blobs['panel/ui.js'] = u.git_blob(files['panel/ui.js'])
        assert mgr.check()['available']
    try:
        mgr.prepare('b' * 40)
    except ValueError:
        pass
    else:
        raise AssertionError('unverified commit accepted')
    with patch.object(u, 'download', return_value=package(dict(files, **{'sync.py': b'changed'}))):
        try:
            mgr.prepare(commit)
        except ValueError:
            pass
        else:
            raise AssertionError('modified package accepted')
    files.update({n: b'wrong' for n in (*protected, '../escape', 'Funes.exe')})
    with patch.object(u, 'download', return_value=package(files)):
        stage = mgr.prepare(commit)
    assert not (stage/'escape').exists()
    assert not (stage/'new/settings.json').exists()
    with zipfile.ZipFile(base/'.updates/before.zip') as archive:
        assert archive.testzip() is None
        for n in protected[:-1]:
            assert archive.read(n) == b'original'
    with patch.object(u, 'launch') as launch, patch.object(u, 'healthy', return_value=False):
        assert not u.apply(base, stage)
        assert launch.call_count == 2
    assert u.installed(base) == mgr.local
    assert (base/'Funes.exe').read_bytes() == b'original'
    with patch.object(u, 'download', return_value=package(files)):
        stage = mgr.prepare(commit)
    with patch.object(u, 'launch'), patch.object(u, 'healthy', return_value=True):
        assert u.apply(base, stage)
    assert u.installed(base) == blobs
    for name in protected:
        assert (base/name).read_bytes() == b'original'
print('OK: version, integrity, file selection, snapshot, rollback, update, user data')
