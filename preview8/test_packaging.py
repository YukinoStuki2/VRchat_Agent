"""Offline transaction against a caller-supplied, cached .7; never read the working overlay."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = Path(__file__).resolve().parent
BASE = Path(sys.argv.pop(1)).resolve()
OWNER = 'Runtime~/launcher/editor_owner.py'
DESC = 'Runtime~/portable-launch.json'
ARCHIVE = 'com.yukino.vrchat-agent-0.2.0-preview.8.zip'


class Packaging(unittest.TestCase):
    def call(self, *args, error=None):
        run = subprocess.run([sys.executable, '-IB', HERE/'prepare.py', *args],
                             capture_output=True, text=True, timeout=240)
        if error is None:
            self.assertEqual(run.returncode, 0, run.stderr)
        else:
            self.assertNotEqual(run.returncode, 0)
            self.assertIn(error, run.stderr)
        return run.stdout

    def test_transaction(self):
        with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(BASE) as old:
            t = Path(tmp); overlay = t/'synthetic'; src = overlay/OWNER
            src.parent.mkdir(parents=True)
            body = old.read(OWNER) + b'\n# synthetic packaging transaction only\n'
            src.write_bytes(body)
            out = t/'draft'; frozen = out/'inputs'; assets = out/'assets'
            self.call('build', BASE, overlay, out, '--allow', OWNER)
            rows = json.loads((frozen/'members.json').read_bytes())
            self.assertEqual(set(rows), {OWNER, DESC, 'package.json'})
            h = hashlib.sha256(body).hexdigest()
            self.assertEqual(rows[OWNER], {'old': hashlib.sha256(old.read(OWNER)).hexdigest(), 'new': h})
            with zipfile.ZipFile(assets/ARCHIVE) as new:
                self.assertEqual(new.namelist(), old.namelist())
                self.assertEqual(new.read(OWNER), body)
                self.assertEqual(json.loads(new.read(DESC))['files']['launcher/editor_owner.py'], h)
                self.assertEqual(json.loads(new.read('package.json'))['version'], '0.2.0-preview.8')
            self.call('recover', BASE, frozen, t/'recovered')
            self.assertEqual({p.name for p in (t/'recovered').iterdir()}, {ARCHIVE,'vpm-entry.json'})
            self.call('verify', BASE, frozen, t/'recovered')
            # Package-view smoke only: unchanged process-double tests, no socket/Unity/SSH.
            smoke = subprocess.run([sys.executable, '-X', 'utf8', '-IB', HERE/'windows_checks.py',
                                    BASE, frozen, assets, 'preflight'], capture_output=True, text=True, timeout=90)
            self.assertEqual(smoke.returncode, 0, smoke.stderr)
            self.assertIn('Ran 7 tests', smoke.stderr)
            self.assertIn('OK', smoke.stderr)
            print(smoke.stdout.strip(), '; seven packaged preflight fixture tests passed', flush=True)
            self.call('build', BASE, overlay, out, '--allow', OWNER, error='already exists')
            self.call('build', BASE, overlay, t/'denied', '--allow', 'Editor/CandidateWindow.cs', error='allowlist')
            self.assertFalse((t/'denied').exists())
            (t/'recovered'/'extra').touch()
            self.call('verify', BASE, frozen, t/'recovered', error='asset set')
            (t/'recovered'/'extra').unlink()
            # A self-consistent new archive digest and entry cannot bless an undeclared edit.
            rogue = t/'recovered'/ARCHIVE
            with zipfile.ZipFile(assets/ARCHIVE) as good, zipfile.ZipFile(rogue, 'w') as bad:
                for info in good.infolist():
                    data = good.read(info)
                    bad.writestr(info, data+b'!' if info.filename=='README.md' else data)
            with rogue.open('rb') as stream:
                digest = hashlib.file_digest(stream, 'sha256').hexdigest()
            entry = json.loads((assets/'vpm-entry.json').read_bytes()); entry['zipSHA256'] = digest
            raw = (json.dumps(entry, ensure_ascii=False, indent=2)+'\n').encode()
            (frozen/'vpm-entry.json').write_bytes(raw); (t/'recovered'/'vpm-entry.json').write_bytes(raw)
            (frozen/'assets.sha256').write_text(f'{digest}  {ARCHIVE}\n{hashlib.sha256(raw).hexdigest()}  vpm-entry.json\n',encoding='ascii',newline='\n')
            self.call('verify', BASE, frozen, t/'recovered', error='member bytes drift: README.md')
            (frozen/'overlay'/OWNER).write_bytes(body+b'# drift\n')
            self.call('verify', BASE, frozen, assets, error='metadata drift')
            self.call('verify', assets/ARCHIVE, frozen, assets, error='wrong .7 ZIP')

if __name__ == '__main__':
    unittest.main(verbosity=2)
