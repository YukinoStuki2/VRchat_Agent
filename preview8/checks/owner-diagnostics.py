"""Offline producer checks: python -IB -Werror owner-diagnostics.py <preview.7.zip|package-root>."""
import asyncio
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from io import StringIO
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from producer_guard import violations  # installs before even launcher.__init__

baseline = Path(sys.argv.pop(1)).resolve()
overlay = Path(__file__).resolve().parents[1] / 'overlay/Runtime~'
sys.path.insert(0, str(baseline / 'Runtime~'))  # zipimport unchanged dependencies; no extraction
import launcher
archive_only = sys.argv[1:2] == ['--archive-only']
if archive_only: sys.argv.pop(1)
else: launcher.__path__.insert(0, str(overlay / 'launcher'))
sys.path.insert(0, str(baseline / 'Runtime~/runtime'))
if not archive_only: sys.path.insert(0, str(overlay / 'runtime'))
from launcher import candidate_launch as launch, editor_owner as editor, owned_run as runs, hermes_delivery as delivery
import owned_probe

CANARY = 'PRIVATE_CANARY_NOT_A_DIAGNOSTIC'
RAW = {'project': 'fixture', 'parent_pid': os.getppid(), 'local_port': 20480}
SSH = {'host': 'fixture.invalid', 'remote_port': 20481}

class Group(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        self.addCleanup(self.assertEqual, violations, [])
    def replace(self, obj, name, value):
        self.stack.enter_context(patch.object(obj, name, value))

class ToolError(Exception): pass

def scripted_probe(group, action, bad_delete):
    cert=b'fixture'; pin=hashlib.sha256(cert).hexdigest()
    tls=NS(getpeercert=lambda **kw:cert)
    writer=NS(get_extra_info=lambda *_:tls,close=lambda:None,wait_closed=AsyncMock())
    group.replace(owned_probe,'ssl',NS(SSLContext=lambda _:NS(load_verify_locations=lambda **kw:None),
        PROTOCOL_TLS_CLIENT=1,TLSVersion=NS(TLSv1_2=2)))
    group.replace(asyncio,'open_connection',AsyncMock(return_value=(None,writer)))
    class Client:
        def __init__(self, transport, timeout):
            self.hook=transport['httpx_client_factory']()['event_hooks']['response'][0]
        async def http(self,method):
            headers={'mcp-session-id':CANARY}
            await self.hook(NS(request=NS(method=method,headers=headers), is_success=True, status_code=200,headers=headers))
        async def __aenter__(self): await self.http('POST'); return self
        async def __aexit__(self,*exc):
            if bad_delete: raise RuntimeError(CANARY)
            await self.http('DELETE')
        async def call_tool(self,name,arguments):
            group.assertEqual((name,arguments),('agent_status',{}))
            return NS(data=action())
    group.stack.enter_context(patch.dict(sys.modules,{'httpx':NS(Timeout=int,AsyncClient=lambda **kw:kw),
        'fastmcp':NS(Client=Client),'fastmcp.client.transports':NS(StreamableHttpTransport=lambda *a,**kw:kw),
        'fastmcp.exceptions':NS(ToolError=ToolError)}))
    return pin

VALID={'success':True,'data':{'read_only':False,'ready':True}}

# The child is a pipe peer, not a subprocess. Exercise real SSH stderr classification,
# bounded writes, offer parsing and teardown; no SSH executable or login is invoked.
def handoff_peer(group, *, lines=(), replies=(), forward=False, spawn=True, clean=True, timeout=False, tail=()):
    kept=[]; callbacks=[]; reads=[]; stop_written=threading.Event()
    def write(fd, data):
        size=os.write(fd,data)
        if data==b'stop\n': stop_written.set()
        return size
    group.replace(delivery,'os',NS(pipe=os.pipe,close=os.close,write=write))
    def start(argv, env, line, stdio):
        callbacks.append(line)
        if not spawn: raise OSError(CANARY)
        kept.append(os.dup(stdio[0]))
        for text in lines: line(text)
        if forward: line(f"debug1: remote forward success for: listen 127.0.0.1:{SSH['remote_port']}, connect 127.0.0.1:{RAW['local_port']}")
        return NS(poll=lambda:None if timeout else 255)
    def close():
        for fd in kept: os.close(fd)
        for text in tail: callbacks[0](text)
        return clean
    async def receive(stop, limit_time, **kw):
        index=len(reads); reads.append(index)
        if index>=len(replies): return b''
        value=replies[index]
        if isinstance(value,Exception): raise value
        if isinstance(value,tuple):
            while not stop_written.is_set(): await asyncio.sleep(.002)
            return value[0]
        return value
    group.replace(delivery,'make_owner',lambda *_:NS(alive=lambda:True,spawn=start,close=close))
    group.replace(delivery,'read_control',receive)
    if timeout:
        ticks=iter([0.,31.]); group.replace(delivery,'time',NS(monotonic=lambda:next(ticks),time=time.time))
    return callbacks,reads

OFFER=json.dumps({'kind':'offered','id':'a'*32}).encode()
CLOSE=b'{"kind":"closed","clean":true}'

class Lifecycle(Group):
    # Use the real editor loop, supervisor, probe worker and line writer. Replace only
    # external resources; retain private finish's copy-before-worker-exit semantics.
    def exercise(self, *, private, runtime_error=True, remote=True, probe=None, stop_on_ready=False, early_stop=False, stop_after=None, codex=False, bad_delete=False, private_wire=False, runtime_line=True, codex_only=False, terminal_lines=None):
        def event(): return threading.Event()
        b = launch.RuntimeBinding({'VRCHAT_AGENT_FIXTURE':CANARY}, event())
        clients = ('codex',) if codex_only else ('hermes',)
        identity = NS(clients=clients, credentials={key:NS(token=CANARY) for key in ('unity','probe',*clients)}, expires_at=time.time()+30)
        owner = NS(project='fixture',port=RAW['local_port'],identity=identity,tls=NS(pin='pin',certificate=b'fixture'))
        ctrl = NS(stop=event(), peer=None, channel=None, listener=NS(closed=True), close=lambda:None) if private else None
        owned = runs.OwnedRun(dict(RAW),owner,b,ctrl)
        if probe is not None: owner.tls.pin=scripted_probe(self,probe,bad_delete)
        self.replace(runs, 'create_owned_run', lambda *a, **kw: owned)
        class Socket:
            def __enter__(self): return self
            def __exit__(self,*exc): pass
            def setsockopt(self,*args): pass
            def bind(self,*addr): pass
            def getsockname(self): return ('127.0.0.1',RAW['local_port'])
        # Do not patch the process-global socket module: asyncio uses a local wakeup pair.
        sock = NS(socket=Socket,SOL_SOCKET=1,SO_EXCLUSIVEADDRUSE=1)
        self.replace(launch,'socket',sock); self.replace(editor,'socket',sock)
        self.replace(launch,'ProjectLease',lambda *_: NS(close=lambda:None))
        def spawn(argv, env, line):
            if runtime_error and runtime_line: line('No module named '+CANARY)
            return NS(pid=123,poll=lambda:17 if runtime_error else None)
        self.replace(launch,'make_owner',lambda *_:NS(alive=lambda:True, spawn=spawn, close=lambda:True))
        async def observe(owner,binding,*,stop,drain,receipt,transport_ready):
            while not binding.cancelled.is_set() and not stop.is_set(): await asyncio.sleep(.002)
        if probe is None: self.replace(owned_probe,'observe_runtime',observe)
        ready_frame=event()
        emit=editor.emit
        def record(value):
            emit(value)
            if value['kind']=='ready': ready_frame.set()
        self.replace(editor,'emit',record)
        async def control(stop,timeout=None):
            if timeout is not None: return b'start\n'
            while not stop.is_set():
                if early_stop or (stop_on_ready and ready_frame.is_set() and (stop_after is None or stop_after.is_set())): return b'stop\n'
                await asyncio.sleep(.005)
            return b''
        self.replace(editor,'read_control',control)
        private_rows=[]
        if private_wire:
            from launcher import editor_reload
            peer=NS(alive=lambda:True,close=lambda:None,identity=(123,1))
            class Peer:
                def __enter__(self): return peer
                def __exit__(self,*_): pass
                alive=staticmethod(peer.alive); close=staticmethod(peer.close)
            messages=[]; hello={'kind':'hello','version':1,'project':'fixture'}
            def receive():
                if not messages: return json.dumps(hello).encode()
                if not ready_frame.wait(3): raise AssertionError('no ready before private stop')
                return b'{"kind":"stop"}'
            channel=NS(receive=receive,send=lambda data:messages.append(json.loads(data)),close=lambda:None)
            listener=NS(address='fixture',accept=lambda *a,**k:channel,close=lambda:None)
            self.replace(editor_reload,'PeerProcess',lambda *_:Peer())
            self.replace(editor_reload,'PeerListener',lambda:listener)
            ctrl.deadline=time.monotonic()+4
        elif private:
            done=event();closed=event();ready=event();ready.set()
            def finish(row): private_rows.append(dict(row));done.set()
            def serve():
                if not done.wait(4): raise AssertionError('finish was never called')
                closed.set()
            self.stack.enter_context(patch.dict(sys.modules,{'launcher.editor_reload': NS(EditorReloadControl=lambda *_:NS(
                failed=event(), requested_stop=event(), ready=ready, closed=closed, legacy_eof_allowed=False,
                private_stop_wait=False, metadata=lambda:{}, finish=finish, serve=serve))}))
        args = NS(project=RAW['project'],parent_pid=RAW['parent_pid'],client=['hermes','codex'] if codex and not codex_only else list(clients),reload_control=private,
                  codex_executable='fixture' if codex else None,codex_project='fixture' if codex else None,
                  hermes_host=SSH['host'] if remote else None,hermes_forward_port=SSH['remote_port'] if remote else None,
                  hermes_user=None, hermes_port=None)
        stdout=StringIO(); stderr=StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr): rc=asyncio.run(asyncio.wait_for(editor.run(args),5))
        self.assertEqual(stderr.getvalue(),'')
        rows=[json.loads(line) for line in stdout.getvalue().splitlines()]
        if private_wire:
            self.assertEqual([r['kind'] for r in messages],['editor_control_ready','stopped'])
            private_rows.append(messages[-1])
        self.assertNotIn(CANARY,json.dumps([r for r in rows if r['kind']!='unity_binding']+private_rows))
        for row in rows:
            if row['kind']=='ready': self.assertEqual(row,{'kind':'ready'})
            if row['kind']=='unity_binding':
                self.assertEqual(set(row),{'kind','version','owner_pid','project','endpoint','pin','unity_bearer','expires_at','clients'} | ({'reload'} if private else set()))
        if terminal_lines is not None:
            self.assertEqual(rows[-1]['kind'], 'stopped')
            terminal_lines.append(stdout.getvalue().splitlines(keepends=True)[-1].encode('utf-8'))
        return rc,rows,private_rows

    def test_local_exit_before_handoff_both_receipts(self):
        for private in (False,True):
            with self.subTest(private=private):
                rc,rows,private_rows=self.exercise(private=private)
                self.assertEqual(rc,1); self.assertEqual([r['kind'] for r in rows],['stopped'])
                self.assertEqual(len(private_rows),int(private))
                for row in [rows[-1],*private_rows]:
                    self.assertTrue(row['process_cleanup_complete']); self.assertTrue(row['probe_cleanup_complete'])
                    self.assertFalse(row['probe_session_cleanup_confirmed']); self.assertFalse(row['handoff_cleanup_confirmed'])
                    self.assertEqual(row['exit_code'],17); self.assertNotIn('last_stage',row)
                    self.assertEqual((row['code'],row.get('first_error')),('RUNTIME_DEPENDENCY','RUNTIME_DEPENDENCY'))

    def test_status_ok_after_transient_missing_project_clean_stop(self):
        calls=[]
        def status():
            calls.append(True)
            if len(calls)==1: raise ToolError('expected_project_not_connected')
            return VALID
        rc,rows,_=self.exercise(private=False,runtime_error=False,remote=False,probe=status,stop_on_ready=True)
        self.assertEqual([r['kind'] for r in rows],['unity_binding','ready','stopped'])
        self.assertEqual((rc, rows[1]),(0,{'kind':'ready'})); self.assertNotIn('last_stage',rows[0])
        row=rows[-1]; self.assertTrue(row['probe_session_cleanup_confirmed']); self.assertNotIn('first_error',row)
        self.assertGreaterEqual(len(calls),2); self.assertEqual(row.get('last_stage'),'AGENT_STATUS_OK')

    def test_malformed_status_never_advanced_or_offered(self):
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:{'success':True,'data':{'read_only':CANARY}})
        row=rows[-1]; self.assertEqual(rc,1); self.assertNotIn('ready',[r['kind'] for r in rows]); self.assertNotIn('last_stage',row)
        self.assertTrue(row['probe_session_cleanup_confirmed']); self.assertFalse(row['handoff_cleanup_confirmed'])
        self.assertEqual(row.get('first_error'),'STATUS_INVALID')

    def test_project_loss_after_first_ready(self):
        calls=[]
        def status():
            calls.append(True)
            if len(calls)>1: raise ToolError('expected_project_not_connected')
            return VALID
        rc,rows,_=self.exercise(private=False,runtime_error=False,remote=False,probe=status)
        self.assertEqual([r['kind'] for r in rows],['unity_binding','ready','stopped']); self.assertEqual(rc,1)
        self.assertEqual((rows[-1].get('first_error'),rows[-1].get('last_stage')),('PROJECT_NOT_CONNECTED','AGENT_STATUS_OK'))

    def test_ssh_stderr_before_forward_preserved_through_failed_cleanup(self):
        for text,code in [('Permission denied','SSH_AUTH_FAILED'),('Host key verification failed','SSH_HOSTKEY_FAILED'),
                          ('remote port forwarding failed','SSH_FORWARD_FAILED'),('Connection timed out','SSH_TIMEOUT'),
                          ('Connection refused','SSH_REFUSED')]:
            with self.subTest(code=code):
                callbacks,reads=handoff_peer(self,lines=[text+' '+CANARY],clean=False)
                rc,rows,private=self.exercise(private=True,runtime_error=False,probe=lambda:VALID)
                self.assertEqual((rc,len(callbacks),reads),(1,1,[])); self.assertNotIn('ready',[r['kind'] for r in rows])
                for row in [rows[-1],*private]:
                    self.assertFalse(row['process_cleanup_complete']); self.assertFalse(row['handoff_cleanup_confirmed'])
                    self.assertEqual(row['code'],'HANDOFF_CLEANUP_FAILED')
                    self.assertEqual((row.get('first_error'),row.get('last_stage')),(code,'SSH_SPAWNED'))

    def test_ssh_deadline_without_stderr(self):
        handoff_peer(self,timeout=True)
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1); self.assertEqual((rows[-1].get('first_error'),rows[-1].get('last_stage')),('SSH_TIMEOUT','SSH_SPAWNED'))

    def test_spawn_refusal_cannot_claim_spawned(self):
        handoff_peer(self,spawn=False)
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1); self.assertEqual((rows[-1].get('first_error'),rows[-1].get('last_stage')),('HANDOFF_FAILED','AGENT_STATUS_OK'))

    def test_invalid_offer_is_not_offered(self):
        handoff_peer(self,forward=True,replies=[json.dumps({'kind':'offered','id':CANARY}).encode()])
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1); self.assertNotIn('ready',[r['kind'] for r in rows]); self.assertFalse(rows[-1]['handoff_cleanup_confirmed'])
        self.assertEqual((rows[-1].get('first_error'),rows[-1].get('last_stage')),('HANDOFF_FAILED','FORWARD_CONFIRMED'))

    def test_accepted_offer_then_unexpected_eof(self):
        handoff_peer(self,forward=True,replies=[OFFER,b''])
        rc,rows,private=self.exercise(private=True,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1)
        for row in [rows[-1],*private]:
            self.assertFalse(row['handoff_cleanup_confirmed']); self.assertTrue(row['process_cleanup_complete'])
            self.assertEqual((row.get('first_error'),row.get('last_stage')),('HANDOFF_FAILED','HANDOFF_OFFERED'))

    def test_confirmed_stop_after_offer_and_repeated_status(self):
        for private in (False,True):
            with self.subTest(private=private):
                third=threading.Event(); calls=[]
                def status():
                    calls.append(True)
                    if len(calls)>=3: third.set()
                    return VALID
                callbacks,reads=handoff_peer(self,forward=True,replies=[OFFER,(CLOSE,)])
                rc,rows,private_rows=self.exercise(private=private,runtime_error=False,probe=status,stop_on_ready=True,stop_after=third)
                self.assertEqual((rc,len(callbacks),reads),(0,1,[0,1])); self.assertTrue(third.is_set())
                self.assertEqual([r['kind'] for r in rows],['unity_binding','ready','stopped'])
                for row in [rows[-1],*private_rows]:
                    self.assertEqual((row['code'],row['last_stage']),('STOPPED','HANDOFF_OFFERED')); self.assertNotIn('first_error',row)
                    self.assertTrue(all(row[k] is True for k in ('process_cleanup_complete','probe_cleanup_complete','probe_session_cleanup_confirmed','handoff_cleanup_confirmed')))

    def test_requested_stop_without_close_receipt_is_not_a_primary_ssh_error(self):
        callbacks,reads=handoff_peer(self,forward=True,replies=[OFFER,(b'',)],tail=['Permission denied '+CANARY])
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID,stop_on_ready=True)
        self.assertEqual((rc,len(callbacks),reads),(1,1,[0,1])); row=rows[-1]
        self.assertFalse(row['handoff_cleanup_confirmed']); self.assertTrue(row['process_cleanup_complete'])
        self.assertEqual(row['last_stage'],'HANDOFF_OFFERED'); self.assertNotIn('first_error',row)

    def test_stop_before_status_has_no_diagnostic_or_remote_receipt(self):
        rc,rows,_=self.exercise(private=False,runtime_error=False,early_stop=True)
        self.assertEqual(rc,1); self.assertEqual([r['kind'] for r in rows],['stopped']); row=rows[-1]
        self.assertEqual(row['code'],'HANDOFF_NOT_STARTED'); self.assertFalse(row['handoff_cleanup_confirmed'])
        self.assertIs(type(row.get('diagnostics_version')),int); self.assertEqual(row['diagnostics_version'],1)
        self.assertNotIn('first_error',row); self.assertNotIn('last_stage',row)

    def test_first_stderr_classification_survives_later_marker(self):
        handoff_peer(self,lines=['Host key verification failed '+CANARY,'Permission denied'])
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1); self.assertEqual(rows[-1]['first_error'],'SSH_HOSTKEY_FAILED')

    def test_pre_forward_exit_classified_by_reader_during_close(self):
        handoff_peer(self,tail=['Permission denied '+CANARY])
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,1); self.assertEqual(rows[-1]['first_error'],'SSH_AUTH_FAILED')

    def test_missing_second_client_cannot_blame_codex_for_local_exit(self):
        rc,rows,private=self.exercise(private=True,codex=True)
        self.assertEqual(rc,1)
        for row in [rows[-1],*private]:
            self.assertFalse(row['process_cleanup_complete']); self.assertFalse(row['codex_cleanup_complete'])
            self.assertEqual((row['code'],row['first_error']),('RUNTIME_DEPENDENCY','RUNTIME_DEPENDENCY'))

    def test_unexpected_probe_exception_is_generic(self):
        def fail(): raise ToolError(CANARY)
        rc,rows,_=self.exercise(private=False,runtime_error=False,probe=fail)
        self.assertEqual(rc,1); self.assertEqual(rows[-1]['first_error'],'BINDING_FAILED'); self.assertNotIn('last_stage',rows[-1])

    def test_probe_teardown_error_after_stop_does_not_invent_connection_failure(self):
        rc,rows,_=self.exercise(private=False,runtime_error=False,remote=False,probe=lambda:VALID,
                                stop_on_ready=True,bad_delete=True)
        self.assertEqual(rc,1); self.assertFalse(rows[-1]['probe_session_cleanup_confirmed'])
        self.assertEqual(rows[-1]['code'],'BINDING_FAILED'); self.assertNotIn('first_error',rows[-1])

    def test_real_private_control_stopped_frame(self):
        handoff_peer(self,forward=True,replies=[OFFER,(CLOSE,)])
        rc,rows,private=self.exercise(private=True,private_wire=True,runtime_error=False,probe=lambda:VALID)
        self.assertEqual(rc,0); wire,=private
        self.assertEqual((wire['kind'],wire['phase'],wire['code'],wire['last_stage']),('stopped','stopped','STOPPED','HANDOFF_OFFERED'))
        self.assertTrue(wire['handoff_cleanup_confirmed']); self.assertNotIn('first_error',wire)
        self.assertIs(type(wire.get('diagnostics_version')),int); self.assertEqual(wire['diagnostics_version'],1)
        self.assertTrue(rows[-1]['editor_control_cleanup_complete'])
        self.assertEqual(wire,{k:v for k,v in rows[-1].items() if k!='editor_control_cleanup_complete'})

    def test_no_start_receipt_emits_nothing(self):
        self.replace(editor,'read_control',AsyncMock(return_value=b''))
        out=StringIO()
        with redirect_stdout(out): rc=asyncio.run(editor.run(NS()))
        self.assertEqual((rc,out.getvalue()),(2,''))

    def test_diagnostic_fields_reject_unknown_values_and_do_not_cross_runs(self):
        one=launch.RuntimeBinding({},threading.Event()).diagnostics
        two=launch.RuntimeBinding({},threading.Event()).diagnostics
        for value in (CANARY,'SSH_LOOKS_VALID',None,[],123):
            one.fail(value); one.advance(value)
        self.assertEqual(one.snapshot(),{})
        one.fail('STATUS_INVALID'); one.fail('HANDOFF_FAILED'); one.advance('HANDOFF_OFFERED'); one.advance('AGENT_STATUS_OK')
        self.assertEqual(one.snapshot(),{'first_error':'STATUS_INVALID','last_stage':'HANDOFF_OFFERED'})
        self.assertEqual(two.snapshot(),{})

if __name__=='__main__':
    unittest.main(verbosity=2)
