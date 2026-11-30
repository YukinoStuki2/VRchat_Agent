import json, os, sys, time
from pathlib import Path
assert input()=='start'; case=Path('case').read_text()
row:dict=dict(kind='stopped',phase='error',code='BINDING_FAILED',last_stage='SSH_SPAWNED',first_error='SSH_HOSTKEY_FAILED',process_cleanup_complete=True,probe_cleanup_complete=True,probe_session_cleanup_confirmed=False,noise='CANARY')
def binding(clients=(),project='fixture-project'):
    print(json.dumps(dict(kind='unity_binding',version=2,owner_pid=os.getpid(),project=project,endpoint='wss://127.0.0.1:18404/hub/plugin',pin='00'*32,unity_bearer='CANARY'+'a'*32,expires_at=int(time.time())+60,clients=clients)),flush=True)
if case.startswith('R1-'):
    # Only the binding (with this pipe peer's PID) and exact ready are synthetic.
    binding(['codex']); print('{"kind":"ready"}',flush=True)
    raw = Path('receipt').read_bytes()
    sys.stdout.buffer.write(raw); sys.stdout.buffer.flush()
    sys.exit(0 if json.loads(raw)['phase']=='stopped' else 1)
if case in ('B1-version-only','B1-unmarked-probe','B1-unmarked-handoff'):
    row.pop('last_stage');row.pop('first_error')
    if case=='B1-version-only':row['diagnostics_version']=1
    elif case=='B1-unmarked-probe':row['failure_code']='BINDING_FAILED'
    else:row['code']='HANDOFF_FAILED'
elif case=='B1-legacy': row=json.loads(Path('receipt').read_bytes())
elif case.startswith(('B1-','B4-')):
    row=json.loads(Path('receipt').read_bytes())
    binding(['hermes'] if case=='B1-handoff' else [])
    print('{"kind":"ready"}',flush=True); sys.stdin.read()
elif case.startswith('B5-'):
    row=dict(kind='stopped',phase='stopped',code='STOPPED',process_cleanup_complete=True,probe_cleanup_complete=True,probe_session_cleanup_confirmed=True)
    binding(project='CANARY' if case=='B5-binding' else 'fixture-project')
    if case=='B5-dual':row['first_error']='PROCESS_EXITED'
    if case=='B5-cancel':sys.stdin.read()  # deliberately invalid ready only AFTER Stop
    if case=='B5-json':print('{bad-CANARY',flush=True)
    if case in ('B5-ready','B5-dual','B5-cancel'): print(json.dumps({'kind':'ready','noise':'CANARY'}),flush=True)
    if case!='B5-stopped':sys.stdin.read()
elif case.startswith('B3-'):
    if case=='B3-owner': row=json.loads(Path('receipt').read_bytes())  # already recorded before binding
    binding()
    if case=='B3-generic':
        sys.stdin.read()  # only after Editor's own failed connect/close
        row.update(first_error='BINDING_FAILED');row.pop('last_stage')
elif case.startswith(('B2-','B6-')):
    row=json.loads(Path('receipt').read_bytes())
elif case in ('unknown','clean-reset','legacy','typed'):
    row.update(phase='stopped',code='STOPPED',probe_session_cleanup_confirmed=True)
    if case=='unknown':row.update(last_stage='CANARY-path',first_error='CANARY-auth')
    elif case=='typed':row.update(last_stage=['HANDOFF_OFFERED'],first_error={'x':'SSH_TIMEOUT'})
    elif case=='legacy':
        del row['last_stage'],row['first_error'];row['failure_code']='SSH_AUTH_FAILED'
elif case in ('tcp-denied','exact-ready','extra-ready','late-owner','secondary-close','locked-registered','handoff-good','pending-lock'):
    binding()
    if case not in ('tcp-denied','pending-lock'):
        ready={'kind':'ready'}
        if case=='extra-ready':ready.update(first_error='SSH_HOSTKEY_FAILED',last_stage='HANDOFF_OFFERED')
        print(json.dumps(ready),flush=True)
    sys.stdin.read(); row.pop('first_error');row.pop('last_stage');row.update(phase='stopped',code='STOPPED',probe_session_cleanup_confirmed=True)
    if case in ('locked-registered','pending-lock'):row.update(probe_session_cleanup_confirmed=False)
    if case=='handoff-good':row.update(last_stage='HANDOFF_OFFERED',first_error='HANDOFF_FAILED')
elif case=='absent':sys.exit(0)
elif case=='enriched-ready':
    print(json.dumps(dict(kind='ready',first_error='SSH_AUTH_FAILED',last_stage='HANDOFF_OFFERED')),flush=True)
    row.update(phase='stopped',code='STOPPED',probe_session_cleanup_confirmed=True);row.pop('first_error');row.pop('last_stage')
elif case=='held-terminal':
    end=time.monotonic()+4
    while not Path('release').exists():
        if time.monotonic()>end:raise TimeoutError()
        time.sleep(.01)
    row.update(last_stage='AGENT_STATUS_OK',first_error='STATUS_INVALID')
elif case=='project-not-connected':row.update(last_stage='FORWARD_CONFIRMED',first_error='PROJECT_NOT_CONNECTED')
elif case=='nonzero-exit':row.update(phase='stopped',code='STOPPED',probe_session_cleanup_confirmed=True)
elif case=='status-invalid':row.update(last_stage='AGENT_STATUS_OK',first_error='STATUS_INVALID')
print(json.dumps(row),flush=True)
if case=='nonzero-exit' or (case.startswith(('B1-','B2-','B6-')) or case=='B3-owner') and row['phase']!='stopped':sys.exit(1)
