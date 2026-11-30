"""Tripwires at the first line of the candidate and dynamically loaded fixture."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
# No dial, no real executable: even a missing guard has no external effect.
PROBES = """import os, socket, subprocess
for attempt in (lambda: socket.socket(socket.AF_INET),
                lambda: open('unexpected-write', 'xb'),
                lambda: subprocess.Popen(['/nonexistent-guard-test-program'])):
    try: attempt()
    except AssertionError as exc:
        assert 'offline producer' in str(exc)
    else: raise AssertionError('guard missing at import')
raise SystemExit(23)
"""

class ImportBoundary(unittest.TestCase):
    def check_boundary(self, entry, at_fixture):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); checks = root/'checks'; checks.mkdir()
            launcher = root/'package/Runtime~/launcher'; launcher.mkdir(parents=True)
            (launcher/'__init__.py').write_text(PROBES, encoding='utf-8')
            for name in ('owner-diagnostics.py','g2-producer.py','producer_guard.py'):
                if (HERE/name).exists(): shutil.copy(HERE/name, checks)
            if at_fixture: (checks/'owner-diagnostics.py').write_text(PROBES, encoding='utf-8')
            cmd = [sys.executable, '-IB', checks/entry, root/'package', '--archive-only']
            if entry == 'g2-producer.py': cmd.append('B1-probe')
            run = subprocess.run(cmd, cwd=root, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 23, run.stderr)
            self.assertFalse((root/'unexpected-write').exists())

    def test_owner_before_package_init(self): self.check_boundary('owner-diagnostics.py', False)
    def test_g2_before_fixture(self): self.check_boundary('g2-producer.py', True)
    def test_g2_before_package_init(self): self.check_boundary('g2-producer.py', False)

if __name__ == '__main__': unittest.main(verbosity=2)
