"""Emit only a real terminal receipt. The compile/replay driver supplies network denial."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import threading
import zipfile

case = sys.argv.pop()
base = Path(sys.argv[1]).resolve()
archive_only = '--archive-only' in sys.argv
here = Path(__file__).resolve().parent
sys.path.insert(0, str(here))
import producer_guard  # install before loading the fixture or candidate
spec = importlib.util.spec_from_file_location('owner_fixture', here/'owner-diagnostics.py')
assert spec is not None and spec.loader is not None
f = importlib.util.module_from_spec(spec); spec.loader.exec_module(f)
assert sys.version_info[:2] == (3,11)
if case=='B1-legacy':
    with base.open('rb') as fp: assert hashlib.file_digest(fp,'sha256').hexdigest()=='858b4d340d3e7223dc7bef45e0e9164335a34acc1f30ac88d37c8af87174a450'
with zipfile.ZipFile(base) as z:
    modules = [f.launch, f.editor, f.runs, f.delivery, f.owned_probe]
    codex_local = None
    if case.startswith('R1-'):
        assert archive_only
        codex_local = importlib.import_module('launcher.codex_local')
        modules.append(codex_local)
    for mod in modules:
        rel = 'Runtime~/' + mod.__name__.replace('.', '/') + '.py'
        if mod == f.owned_probe: rel = 'Runtime~/runtime/owned_probe.py'
        source = (base if archive_only else here.parent/'overlay') / rel
        assert Path(mod.__file__) == source, (mod.__name__, str(mod.__file__))
        data = mod.__loader__.get_data(str(source))
        assert data == (z.read(rel) if archive_only else source.read_bytes())
        print('MODULE', source, hashlib.sha256(data).hexdigest(), file=sys.stderr)

group = f.Lifecycle(); group.setUp()
try:
    terminal_lines = []
    if codex_local is not None:
        from r1_cases import exercise
        exercise(f, group, codex_local, case, terminal_lines)
        assert not f.violations
        sys.stdout.buffer.write(terminal_lines[0])
        sys.exit(0)
    kw: dict = dict(terminal_lines=terminal_lines, private=False, runtime_error=False, probe=lambda:f.VALID)
    if case in ('B1-probe','B4-stop'):
        kw.update(stop_on_ready=True,remote=False,bad_delete=case=='B1-probe')
    elif case=='B1-handoff':
        f.handoff_peer(group,forward=True,replies=[f.OFFER,(b'',)],tail=['Permission denied '+f.CANARY])
        kw.update(stop_on_ready=True)
    elif case.startswith('B6-'):
        text='Could not resolve hostname '+f.CANARY if case=='B6-dns' else 'Connection refused '+f.CANARY
        f.handoff_peer(group,lines=[text])
    elif case=='B1-legacy':
        kw.update(runtime_error=True,probe=None,remote=False)
    elif case=='B3-owner':
        kw.update(runtime_error=True,runtime_line=False,probe=None,remote=False)
    elif case.startswith('B2-'):
        # Hold spawn's return (and thus the handoff poll) until both real
        # classifications have completed. No wall-clock ordering assumptions.
        probe_turn=threading.Event(); probe_done=threading.Event(); order=[]
        original=f.launch.ProducerDiagnostics.fail
        def watched(self,code):
            result=original(self,code)
            if code=='STATUS_INVALID': order.append('probe');probe_done.set()
            return result
        group.replace(f.launch.ProducerDiagnostics,'fail',watched)
        f.handoff_peer(group)
        peer=f.delivery.make_owner(0); spawn=peer.spawn
        def gated(argv,env,line,stdio):
            child=spawn(argv,env,line,stdio)
            def classify(): line('Host key verification failed '+f.CANARY);order.append('ssh')
            if case=='B2-ssh-first': classify()
            probe_turn.set()
            if not probe_done.wait(3): raise AssertionError('probe barrier not reached')
            if case=='B2-probe-first': classify()
            return child
        peer.spawn=gated;group.replace(f.delivery,'make_owner',lambda *_:peer)
        kw.update(probe=lambda:{} if probe_turn.is_set() else f.VALID)
    else: raise ValueError(case)
    rc,rows,_ = group.exercise(**kw)
    if case.startswith('B2-'):
        assert order==(['ssh','probe'] if case=='B2-ssh-first' else ['probe','ssh'])
        assert rows[-1]['last_stage']=='SSH_SPAWNED' and not any(r['kind']=='ready' for r in rows)
        print('ORDER',case,*order,file=sys.stderr)
    elif case=='B1-legacy':
        assert rows[-1]['failure_code']=='RUNTIME_DEPENDENCY' and 'first_error' not in rows[-1]
    elif case=='B3-owner':
        assert rows[-1]['first_error']=='PROCESS_EXITED' and rows[-1]['exit_code']==17
    elif case.startswith('B6-'):
        assert rows[-1]['last_stage']=='SSH_SPAWNED' and not any(r['kind']=='ready' for r in rows)
    else: assert [r['kind'] for r in rows] == ['unity_binding','ready','stopped']
    assert rc == (0 if case=='B4-stop' else 1)
    assert not f.violations
    sys.stdout.buffer.write(terminal_lines[0])
finally:
    group.stack.close()
