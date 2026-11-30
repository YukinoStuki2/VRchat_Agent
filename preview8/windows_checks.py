"""Run the reviewed test fixtures on a source view of the verified candidate, never the bundled interpreter."""
import argparse
import ast
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare import ARCHIVE, BASE_SHA, ENTRY, filesha, require, verify
import ci_inventory as ci

PRIOR = HERE.parent/'preview7/checks'
DIAGNOSTICS = HERE/'checks/editor-diagnostics'
SUITES = ('preflight', 'owner-order', 'owner-start', 'owner-diagnostics', 'editor-diagnostics', 'tls', 'g2-diagnostics')


def inventory(name):
    # Reuse the fixture owner's case/source lists without importing their Linux-only driver.
    tree = ast.parse((DIAGNOSTICS/'run.py').read_bytes())
    values = [ast.literal_eval(node.value) for node in ast.walk(tree) if isinstance(node,ast.Assign)
              and any(isinstance(t,ast.Name) and t.id == name for t in node.targets)]
    require(len(values)==1 and isinstance(values[0],list) and values[0] and len(set(values[0]))==len(values[0]), 'fixture inventory needs integration: '+name)
    return values[0]


def producer_python(env):
    # ubuntu-24.04 invokes the adapter with python3 (3.12); the supervised
    # command builder deliberately requires CPython 3.11 even with a spawn double.
    if sys.implementation.name == 'cpython' and sys.version_info[:2] == (3,11):
        return sys.executable
    exe = shutil.which('python3.11',path=env['PATH'])
    cache = os.environ.get('RUNNER_TOOL_CACHE')
    if not exe and cache and Path(cache).is_absolute():
        versions = (p for p in (Path(cache)/'Python').glob('3.11.*') if p.name[5:].isdecimal())
        for version in sorted(versions,key=lambda p:int(p.name[5:]),reverse=True):
            candidate = version/'x64/bin/python3.11'
            if candidate.is_file() and os.access(candidate,os.X_OK):
                exe = str(candidate); break
    if exe is None:
        raise ValueError('producer needs preinstalled CPython 3.11 (PATH or runner tool cache)')
    check = subprocess.check_output([exe,'-IB','-c','import sys; print(sys.implementation.name, *sys.version_info[:2])'],env=env,timeout=10)
    require(check.strip()==b'cpython 3 11', 'wrong producer interpreter')
    print('producer interpreter:',check.decode('ascii').strip(),flush=True)
    return exe


def editor(d, view, env, suite, python, base, archive):
    # Historical group/suite keys stay stable; source identity is the verified G3 pair.
    cross_layer = suite == 'g2-diagnostics'
    if cross_layer: require(sys.platform == 'linux', 'cross-layer Editor cases require inherited Linux seccomp')
    cases = ci.check_ids(suite, inventory('G2') + inventory('R1') if cross_layer else inventory('CASES'))
    passed = []; replays = {}

    for n in inventory('files'):
        shutil.copyfile(view/('Editor/'+n+'.cs'), d/(Path(n).name+'.cs'))
    for p in sorted(DIAGNOSTICS.glob('*.cs')):
        shutil.copy(p,d)
    stubs = HERE/'ci-support/ProjectResourceApiStubs.cs'
    require(filesha(stubs)=='00526bff2502e0f901e4fe3329b64eaec68548c334d1eecafc56e5b2f2107f0f', 'Unity fixture drift')
    shutil.copy(stubs,d)
    for n in ('TransportState.cs','IMcpTransportClient.cs','IToolDiscoveryService.cs'):
        shutil.copy(PRIOR/'tls-tests/support'/n,d)
    member = 'Editor/Helpers/Response.cs'
    with zipfile.ZipFile(HERE.parent/'com.coplaydev.unity-mcp-10.2.0-vpm.zip') as coplay:
        body = coplay.read(member)
    require(hashlib.sha256(body).hexdigest() == json.loads((HERE.parent/'coplay-provenance.json').read_bytes())['upstream_files'][member], 'Coplay source drift')
    (d/'Response.cs').write_bytes(body)
    (d/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (d/'Check.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework><DefineConstants>$(DefineConstants);UNITY_EDITOR</DefineConstants></PropertyGroup><ItemGroup><Reference Include="Newtonsoft.Json" HintPath="$(MSBuildBinPath)/Newtonsoft.Json.dll" /></ItemGroup></Project>')
    subprocess.run(['dotnet','build','--disable-build-servers','--nologo','-v:q','-p:UseSharedCompilation=false'],cwd=d,env=env,timeout=120,check=True)
    for case in cases:
        # owner-probe overwrites direct_python.py; stale-callback leaves a release file.
        # Isolate the whole writable fixture, not just the CLR process.
        with ExitStack() as stack:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=d)))
            package = root/'Runtime~/launcher'; package.mkdir(parents=True)
            shutil.copyfile(view/'Runtime~/launcher/direct_python.py',package/'direct_python.py')
            shutil.copyfile(DIAGNOSTICS/'pipe_fixture.py',package/'editor_owner.py')
            (package/'case').write_text(case,encoding='utf-8')
            if case == 'tcp-denied':
                # The reviewed fixture's only actual dial. Hold its destination without
                # listening so a pre-existing service cannot receive fixture traffic.
                reserved = stack.enter_context(socket.socket())
                if os.name == 'nt': reserved.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                reserved.bind(('127.0.0.1',18404))
            cmd = ['dotnet',d/'bin/Debug/net8.0/Check.dll',case,python]
            if cross_layer:
                cmd = [python,'-IB',HERE/'checks/offline_exec.py',*cmd]
                if case in ci.CONTRACT['replay_sources']:
                    source = base if case == 'B1-legacy' else archive
                    generation = 'preview.7' if source == base else 'G3'
                    require(ci.CONTRACT['replay_sources'][case] == generation, 'wrong producer source')
                    replay = subprocess.run([python,'-X','utf8','-IB','-Werror',HERE/'checks/g2-producer.py',
                                             source,'--archive-only',case],cwd=root,env=env,timeout=15,stdout=subprocess.PIPE,check=True)
                    require(len(replay.stdout) <= 8192 and b'CANARY' not in replay.stdout and
                            json.loads(replay.stdout)['kind'] == 'stopped', 'invalid terminal receipt: '+case)
                    (package/'receipt').write_bytes(replay.stdout)  # verbatim producer stdout -> private pipe fixture
                    replays[case] = {'producer': generation, 'receipt_sha256': hashlib.sha256(replay.stdout).hexdigest()}
            run = subprocess.run(cmd,cwd=root,env=env,timeout=45,capture_output=True)
        require(b'CANARY' not in run.stdout+run.stderr, 'unsafe fixture output: '+case)
        # McpLog writes expected product diagnostics (e.g. owned_wss_tcp_failed) to stderr.
        # Reject test-result records there; require the single exact success on stdout.
        markers = (b'PASS', b'SKIP', b'SKIPPED', b'FAIL', b'FAILED', b'ERROR')
        require(not run.returncode and run.stdout.splitlines() == [('PASS '+case).encode()] and
                not any(line.split()[:1] and line.split()[0].upper() in markers for line in run.stderr.splitlines()),
                'editor fixture failed or produced unexpected output: '+case)
        passed.append(run.stdout.decode('ascii').strip().removeprefix('PASS '))
        print('PASS',case,flush=True)
    if cross_layer: require(set(replays) == set(ci.CONTRACT['replay_sources']), 'missing producer receipt')
    return ci.check_ids(suite, passed), replays


def run(base, frozen, assets, selection, hosted=False):
    group = selection[0] if len(selection) == 1 and selection[0] in ci.GROUPS else None
    require(group or (not hosted and all(s in SUITES for s in selection)), 'expected one required group')
    context = ci.identity(group, os.environ, sys.platform) if hosted else {}
    suites = ci.GROUPS[group] if group else selection
    base = base.resolve(); assets = assets.resolve(); verify(base, frozen, assets)
    archive = assets/ARCHIVE
    hashes = {'zip':filesha(archive), 'entry':filesha(assets/ENTRY)}
    if group or 'g2-diagnostics' in suites:
        require(hashes == ci.CONTRACT['assets'], 'not the frozen G3 ZIP/entry pair')
    observed = {}; replays = {}
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td).resolve(); view = tmp/'overlay'; checks = tmp/'checks'; checks.mkdir()
        shutil.copy(assets/ENTRY,tmp)  # old owner runners read this relative to __file__
        with zipfile.ZipFile(archive) as z:
            for n in z.namelist():
                if ((n.startswith('Editor/') and n.endswith('.cs')) or
                    (n.startswith(('Runtime~/launcher/','Runtime~/runtime/')) and n.endswith('.py'))):
                    p = view/n; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(z.read(n))
        env = {n:v for n in ('PATH','SystemRoot','WINDIR','COMSPEC','PATHEXT','SystemDrive','ProgramFiles','ProgramFiles(x86)','ProgramData','DOTNET_ROOT') if (v:=os.environ.get(n))}
        env.update({n:str(tmp) for n in ('TEMP','TMP','TMPDIR','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','DOTNET_CLI_HOME')})
        env.update(DOTNET_NOLOGO='1',DOTNET_CLI_TELEMETRY_OPTOUT='1',DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1',LANG='C.UTF-8')
        for suite in suites:
            print('BEGIN',suite,flush=True)
            python = sys.executable
            if suite in ('editor-diagnostics','g2-diagnostics'):
                if suite == 'g2-diagnostics':
                    python = producer_python(env)
                    env['DOTNET_EnableDiagnostics'] = '0'
                d=tmp/suite; d.mkdir()
                observed[suite], replays = editor(d,view,env,suite,python,base,archive)
                continue
            if suite == 'tls':
                args = [PRIOR/'tls-tests/run.py','--package',view]
            elif suite == 'preflight':
                args = [PRIOR/'test_preflight.py',view]
            elif suite == 'owner-diagnostics':
                args = [HERE/'checks/owner-diagnostics.py',archive,'--archive-only']
                python = producer_python(env)
            elif suite == 'owner-order':
                # .8 passes diagnostics to the scripted handoff. Adapt that single
                # keyword on the scratch double; retain every timing case and assertion.
                source = (PRIOR/'owner-order.py').read_bytes()
                sig = b'async def deliver(remote,owner,stop,offered):'
                require(source.count(sig)==1, 'owner-order fixture needs integration')
                script = checks/'owner-order.py'
                # Label the actual trial parameters, not the position of a result row.
                ret = b'return dict(delay_ms='
                require(source.count(ret)==1, 'owner-order receipt needs integration')
                source = source.replace(ret, b"return dict(case_id='peer-loss' if peer_loss else 'refusal-first' if refusal_first else 'delay-'+str(round(delay*1000)),delay_ms=")
                script.write_bytes(source.replace(sig,b'async def deliver(remote,owner,*,stop,offered,diagnostics):'))
                args = [script,archive]
            else:
                if suite == 'owner-start': shutil.copy(PRIOR/'OwnerStart.cs',checks)
                args = [shutil.copy(PRIOR/(suite+'.py'),checks),archive]
            child = subprocess.run([python,'-X','utf8','-IB','-Walways::ResourceWarning',*args],cwd=tmp,env=env,
                                   timeout=300,capture_output=True,text=True,encoding='utf-8')
            text = child.stdout + child.stderr
            require('CANARY' not in text, 'unsafe fixture output: '+suite)
            print(child.stdout,end='',flush=True); print(child.stderr,file=sys.stderr,end='',flush=True)
            child.check_returncode()
            require('ResourceWarning' not in text, 'resource warning: '+suite)
            observed[suite] = ci.read_cases(suite,text)
    if group:
        ci.check_group(group, observed)
        receipt = dict(schema=1,group=group,generation='G3',hosted=hosted,platform=sys.platform,assets=hashes,base_sha256=BASE_SHA,
                       manifest_sha256=filesha(ci.MANIFEST),case_ids=observed,replays=replays,**context)
        print('CI_RECEIPT '+json.dumps(receipt,sort_keys=True,separators=(',',':')), flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('base','frozen','assets'): cli.add_argument(name,type=Path)
    cli.add_argument('selection', choices=(*SUITES,*ci.GROUPS), nargs='+')
    cli.add_argument('--hosted',action='store_true',help='bind required group to Actions run and platform')
    args=cli.parse_args(); run(args.base,args.frozen,args.assets,args.selection,args.hosted)
