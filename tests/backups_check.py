"""Exercise backup races on a temporary Windows profile with real Zstandard data."""
from compression import zstd
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'panel'))
import backups


class SessionBackups(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.profile = root / 'profile'
        self.plain = self.profile / 'sessions/2026/12/18/rollout-test.jsonl'
        self.plain.parent.mkdir(parents=True)
        self.data = b'{"message":"hello"}\n' * 1000
        self.plain.write_bytes(self.data)
        self.packed = self.plain.with_suffix('.jsonl.zst')
        self.compressed = zstd.compress(self.data)
        base = root / 'desktop'
        self.folder = base / 'Backups'
        self.folder.mkdir(parents=True)
        self.backups = backups.Backups(base, lambda: self.profile,
                                       lambda p, d: p.write_text(json.dumps(d)),
                                       lambda text: None, None)
        self.backups.cfg.update(parts=['chats'], enabled=True)

    def compress(self):
        self.packed.write_bytes(self.compressed)
        self.plain.unlink()

    def check_zip(self, expected, auto=False):
        self.backups.run(auto)
        self.assertEqual(len(self.backups.records), 1)
        record = self.backups.records[0]
        self.assertEqual(record['auto'], auto)
        self.assertFalse(self.backups.cfg['retry'])
        with zipfile.ZipFile(self.folder / record['name']) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(json.loads(archive.read('manifest.json'))['count'], len(expected))
            self.assertCountEqual(archive.namelist(), ['manifest.json', 'START.txt'] + [
                'chats/' + p.relative_to(self.profile).as_posix() for p in expected])
            for path, data in expected.items():
                info = archive.getinfo('chats/' + path.relative_to(self.profile).as_posix())
                self.assertEqual(archive.read(info), data)
                self.assertEqual(info.compress_type, zipfile.ZIP_STORED if path.suffix == '.zst'
                                 else zipfile.ZIP_DEFLATED)

    def test_compression_after_listing(self):
        sources = self.backups.sources

        def changed(cfg):
            listed = list(sources(cfg))
            self.compress()
            yield from listed

        with patch.object(self.backups, 'sources', changed):
            self.check_zip({self.packed: self.compressed}, auto=True)

    def test_compression_just_before_open(self):
        original = Path.open

        def changed(path, mode='r', *args, **kwargs):
            if path == self.plain and mode == 'rb':
                self.compress()
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', changed):
            self.check_zip({self.packed: self.compressed})

    def test_both_names_and_distinct_directories(self):
        self.packed.write_bytes(self.compressed)
        other = self.profile / 'archived_sessions' / self.packed.name
        other.parent.mkdir()
        other.write_bytes(self.compressed)
        self.check_zip({self.plain: self.data, other: self.compressed})

    def test_decompression_in_archive(self):
        archived = self.profile / 'archived_sessions' / self.packed.name
        archived.parent.mkdir()
        archived.write_bytes(self.compressed)
        restored = archived.with_suffix('')
        original = Path.open

        def changed(path, mode='r', *args, **kwargs):
            if path == archived and mode == 'rb':
                restored.write_bytes(self.data)
                archived.unlink()
            return original(path, mode, *args, **kwargs)

        with patch.object(Path, 'open', changed):
            self.check_zip({self.plain: self.data, restored: self.data})

    def test_replacement_checked_for_links(self):
        original = backups.linked

        def changed(path):
            if path == self.plain:
                self.compress()
            if path == self.packed:
                return True
            return original(path)

        with patch.object(backups, 'linked', changed), self.assertRaises(ValueError):
            self.backups.run(False)
        self.assertFalse(list(self.folder.iterdir()))

    def test_no_substitution_outside_transcripts(self):
        index = self.profile / 'session_index.jsonl'
        index.with_suffix('.jsonl.zst').write_bytes(self.compressed)
        with self.assertRaises(FileNotFoundError):
            backups.open_entry(index, 'chats/session_index.jsonl')

    def test_gap_during_rename(self):
        original = zipfile.ZipInfo.from_file

        def changed(path, *args, **kwargs):
            if path == self.plain:
                self.plain.unlink()
            return original(path, *args, **kwargs)

        with patch.object(zipfile.ZipInfo, 'from_file', changed), \
             patch.object(backups.time, 'sleep', lambda _: self.packed.write_bytes(self.compressed)):
            self.check_zip({self.packed: self.compressed})

    def test_missing_session_aborts_without_publishing(self):
        original = zipfile.ZipInfo.from_file
        self.plain.with_name('another.jsonl').write_bytes(self.data)

        def changed(path, *args, **kwargs):
            if path == self.plain:
                self.plain.unlink()
            return original(path, *args, **kwargs)

        with patch.object(zipfile.ZipInfo, 'from_file', changed), \
             patch.object(backups.time, 'sleep'), self.assertRaises(FileNotFoundError):
            self.backups.run(True)
        self.assertTrue(self.backups.cfg['retry'])
        self.assertFalse(self.backups.records)
        self.assertFalse(list(self.folder.iterdir()))

    def test_full_backup_during_compression(self):
        base = self.backups.base
        memory = base / 'work/memory/index'
        memory.parent.mkdir(parents=True)
        memory.write_bytes(b'index')
        (base / 'settings.json').write_text('{}')
        (self.profile / 'config.toml').write_text('# test')
        self.backups.cfg['parts'] = ['memory', 'chats', 'settings', 'atif']

        def export(command, folder):
            self.assertEqual(command, 'export')
            folder.mkdir()
            (folder / 'test.json').write_text(json.dumps(dict(
                schema_version='ATIF-v1.7', session_id='test', steps=[{}])))
            return 'exported 1'

        self.backups.cli = export
        original = backups.open_entry

        def changed(path, name):
            if path == memory:
                self.compress()
            return original(path, name)

        with patch.object(backups, 'open_entry', changed):
            self.backups.run(True)
        with zipfile.ZipFile(self.folder / self.backups.records[0]['name']) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            self.assertEqual(manifest['atif_sessions'], 1)
            self.assertEqual(manifest['count'], len(archive.namelist()) - 2)
            self.assertIn('atif/test.json', archive.namelist())
            self.assertIn('settings/client/config.toml', archive.namelist())
            self.assertIn('settings/panel/settings.json', archive.namelist())
            self.assertEqual(archive.read('work/memory/index'), b'index')
            name = 'chats/' + self.packed.relative_to(self.profile).as_posix()
            self.assertEqual(zstd.decompress(archive.read(name)), self.data)


if __name__ == '__main__':
    unittest.main()
