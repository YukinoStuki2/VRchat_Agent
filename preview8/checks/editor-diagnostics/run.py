"""Offline Linux: build the chosen real editor sources and run one process per case. No restore."""
import ctypes as C, ctypes.util, errno, hashlib, json, os, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path
here=Path(__file__).resolve().parent
preview=here.parents[1]
root=preview.parents[2]
base=root/'delivery7/generation3/public/com.yukino.vrchat-agent-0.2.0-preview.7.zip'
legacy_zip=base
support=preview.parent/'preview7/checks/tls-tests/support'
dotnet=Path.home()/'.local/share/vrchat-agent-dev/dotnet'
sdk=dotnet/'sdk/8.0.408'
uc=Path.home()/'VRchat_Agent-p0-work/Candidate~/tests/unity-core'
CASES=['terminal', 'transport-register', 'status-invalid', 'absent', 'legacy', 'typed', 'unknown', 'clean-reset', 'enriched-ready', 'tcp-denied', 'exact-ready', 'extra-ready', 'secondary-close', 'locked-registered', 'handoff-good', 'pending-lock', 'stale-callback', 'owner-probe', 'project-not-connected', 'nonzero-exit']
mode=sys.argv[1]; assert mode in ('baseline','candidate','frozen','repair','archive')
g2 = mode in ('frozen','repair','archive')
case_args = sys.argv[2:]
if mode == 'archive':
    base = Path(case_args.pop(0)).resolve(); expected_sha = case_args.pop(0)
elif g2:
    base = root/'delivery8/generation1/assets/com.yukino.vrchat-agent-0.2.0-preview.8.zip'
    expected_sha = 'dfa36938fcc258e18c1d13e2289cc6cf13338a77c0ab17deb97672db058d4d14'
else: expected_sha = '858b4d340d3e7223dc7bef45e0e9164335a34acc1f30ac88d37c8af87174a450'
G2 = ['B1-probe','B1-handoff','B1-legacy','B1-version-only','B1-unmarked-probe','B1-unmarked-handoff','B2-ssh-first','B2-probe-first','B3-owner','B3-generic','B4-stop','B5-binding','B5-ready','B5-dual','B5-stopped','B5-cancel','B5-json','B6-dns','B6-refused','legacy']
R1 = ['R1-exit17','R1-exit0','R1-stop','R1-prior']
# Inherit this filter in the .NET process, its metadata probe and synthetic owner.
def offline():
    lib=C.CDLL(ctypes.util.find_library('seccomp')); lib.seccomp_init.restype=C.c_void_p
    ctx=C.c_void_p(lib.seccomp_init(0x7fff0000)); assert ctx
    for name in (b'connect',b'bind',b'listen',b'accept',b'accept4',b'sendto',b'sendmsg',b'sendmmsg'):
        num=lib.seccomp_syscall_resolve_name(name); assert num>=0 and lib.seccomp_rule_add(ctx,0x50000|errno.EPERM,num,0)==0
    assert lib.seccomp_load(ctx)==0; lib.seccomp_release(ctx)
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp); env=dict(PATH='/usr/bin:/bin',HOME=tmp,TMPDIR=tmp,DOTNET_ROOT=str(dotnet),DOTNET_EnableDiagnostics='0',LANG='C.UTF-8')
    with base.open('rb') as f: assert hashlib.file_digest(f,'sha256').hexdigest()==expected_sha
    with zipfile.ZipFile(base) as z:
        files=['CandidateWindow','CandidateSession','EditorOwnerProcess','EditorPeerChannel','CoplayProjectIdentity','Core/CandidateGate','Core/ProjectPluginTrust','NativeReadContract','AssetObservation','JobObservation','OwnedTransport/OwnedPinnedWss','OwnedTransport/CandidateOwnedWebSocketTransportClient']
        for n in files:
            rel='Editor/'+n+'.cs'; overlay=preview/'overlay'/rel
            data=overlay.read_bytes() if mode in ('candidate','repair') and overlay.exists() else z.read(rel)
            (d/(Path(n).name+'.cs')).write_bytes(data)
            if overlay.exists(): print('INPUT',rel,hashlib.sha256(data).hexdigest(),flush=True)
    refs=sorted((dotnet/'packs/Microsoft.NETCore.App.Ref/8.0.15/ref/net8.0').glob('*.dll')); assert refs
    shutil.copyfile(sdk/'Newtonsoft.Json.dll',d/'Newtonsoft.Json.dll')
    (d/'probe.runtimeconfig.json').write_text(json.dumps({'runtimeOptions':{'tfm':'net8.0','framework':{'name':'Microsoft.NETCore.App','version':'8.0.15'}}}))
    src=[*sorted(d.glob('*.cs')),*sorted(here.glob('*.cs')),uc/'ProjectResourceApiStubs.cs',*(support/n for n in ('TransportState.cs','IMcpTransportClient.cs','IToolDiscoveryService.cs')),Path.home()/'.hermes/tmp/coplaydev-unity-mcp-v10.2.0/MCPForUnity/Editor/Helpers/Response.cs']
    subprocess.run([dotnet/'dotnet',sdk/'Roslyn/bincore/csc.dll','-nologo','-noconfig','-nostdlib+','-langversion:9','-define:UNITY_EDITOR','-nowarn:0649,0169','-out:probe.dll',*['-r:'+str(r) for r in refs],'-r:Newtonsoft.Json.dll',*src],cwd=d,env=env,check=True,timeout=40)
    launcher=d/'Runtime~/launcher'; launcher.mkdir(parents=True)
    probe_source=('import sys,json;print(json.dumps(dict(executable=sys.executable,selected=sys.executable,windows=False)))')
    shutil.copyfile(here/'pipe_fixture.py',launcher/'editor_owner.py')
    cases=case_args or (G2 if g2 else CASES)
    if g2: env['REPAIR_SECCOMP']='1'  # only for the child with preexec_fn=offline
    failed=0
    for case in cases:
        (launcher/'direct_python.py').write_text(probe_source)
        (launcher/'case').write_text(case)
        if case in R1 or case.startswith(('B2','B4','B6')) or case in ('B1-probe','B1-handoff','B1-legacy','B3-owner'):
            args=[sys.executable,'-IB','-Werror',here.parent/'g2-producer.py',legacy_zip if case=='B1-legacy' else base]
            if mode!='repair' or case=='B1-legacy': args.append('--archive-only')
            replay=subprocess.run([*args,case],check=True,timeout=15,stdout=subprocess.PIPE)
            row=json.loads(replay.stdout); assert row['kind']=='stopped'
            print('RECEIPT',case,replay.stdout.decode('ascii').strip(),flush=True)
            (launcher/'receipt').write_bytes(replay.stdout)
        proc=subprocess.run([dotnet/'dotnet','probe.dll',case,sys.executable],cwd=d,env=env,preexec_fn=offline,timeout=30,capture_output=True,text=True)
        out=proc.stdout+proc.stderr
        if 'CANARY' in out: print('FAIL unsafe output'); failed+=1; continue
        print(out.strip(),flush=True)
        if proc.returncode or 'PASS '+case not in proc.stdout.splitlines(): failed+=1
    print(f'{len(cases)-failed} passed; {failed} failed; {mode}',flush=True);sys.exit(int(bool(failed)))
