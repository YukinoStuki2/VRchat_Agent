"""Compile two ZIPs with the .8 Unity API doubles; exercise the real UI -> owner CLI."""
import importlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO / 'preview8'))
prior = importlib.import_module('windows_checks')
DIAGNOSTICS, PRIOR, inventory = prior.DIAGNOSTICS, prior.PRIOR, prior.inventory


def build(archive, d, env):
    with zipfile.ZipFile(archive) as z:
        for name in inventory('files'):
            (d/(Path(name).name+'.cs')).write_bytes(z.read('Editor/'+name+'.cs'))
        launcher = d/'Runtime~/launcher'
        launcher.mkdir(parents=True)
        for name in ('__init__', 'cli', 'candidate_launch', 'direct_python', 'editor_owner'):
            dest = 'packaged_owner' if name == 'editor_owner' else name
            (launcher/(dest+'.py')).write_bytes(z.read('Runtime~/launcher/'+name+'.py'))
    shutil.copyfile(HERE/'release-checks/parse_owner.py', launcher/'editor_owner.py')
    # Same source closure as preview8/windows_checks.py, no user SDK cache or NuGet feeds.
    for name in ('OtherEditorServices.cs', 'ApiDoubles.cs'):
        shutil.copy(DIAGNOSTICS/name, d)
    text = (DIAGNOSTICS/'ImGui.cs').read_text(encoding='utf-8')
    before = 'Ui.Add("text",label,v); return v;'
    assert text.count(before) == 1
    (d/'ImGui.cs').write_text(text.replace(before, 'Ui.Add("text",label,v); return AuthUi.Input(label,v);'), encoding='utf-8')
    shutil.copy(REPO/'preview8/ci-support/ProjectResourceApiStubs.cs', d)
    for name in ('TransportState.cs', 'IMcpTransportClient.cs', 'IToolDiscoveryService.cs'):
        shutil.copy(PRIOR/'tls-tests/support'/name, d)
    with zipfile.ZipFile(REPO/'com.coplaydev.unity-mcp-10.2.0-vpm.zip') as z:
        member = 'Editor/Helpers/Response.cs'; response = z.read(member)
    assert hashlib.sha256(response).hexdigest() == json.loads((REPO/'coplay-provenance.json').read_bytes())['upstream_files'][member]
    (d/'Response.cs').write_bytes(response)
    shutil.copy(HERE/'release-checks/AuthUi.cs', d)
    (d/'global.json').write_text(json.dumps({'sdk': {'version':'8.0.100', 'rollForward':'latestFeature'}}))
    (d/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (d/'Check.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType>'
        '<TargetFramework>net8.0</TargetFramework><DefineConstants>UNITY_EDITOR</DefineConstants></PropertyGroup>'
        '<ItemGroup><Reference Include="Newtonsoft.Json" HintPath="$(MSBuildBinPath)/Newtonsoft.Json.dll"/></ItemGroup></Project>')
    subprocess.run(['dotnet','build','--configfile','NuGet.Config','--disable-build-servers','--nologo','-v:q',
                    '-p:UseSharedCompilation=false'], cwd=d, env=env, check=True, timeout=120)


def run(base, candidate):
    with tempfile.TemporaryDirectory(prefix='auth-ui-') as td:
        temp = Path(td).resolve()
        env = {k:v for k in ('PATH','SystemRoot','WINDIR','COMSPEC','PATHEXT','SystemDrive','ProgramFiles',
                'ProgramFiles(x86)','ProgramData','DOTNET_ROOT') if (v:=os.environ.get(k))}
        env.update({k:str(temp) for k in ('TEMP','TMP','TMPDIR','HOME','USERPROFILE','APPDATA','LOCALAPPDATA','DOTNET_CLI_HOME')})
        env.update(DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_EnableDiagnostics='0', DOTNET_NOLOGO='1',
                   DOTNET_CLI_WORKLOAD_UPDATE_NOTIFY_DISABLE='true', DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1')
        baseline = None
        for generation, archive, cases in [('old', base, ['default']), ('new', candidate, ['default','identity','trust','both'])]:
            d = temp/generation; d.mkdir(); build(archive, d, env)
            for case in cases:
                rec = d/'Runtime~/launcher/parsed.json'
                subprocess.run(['dotnet','bin/Debug/net8.0/Check.dll',case,sys.executable], cwd=d, env=env, check=True, timeout=30)
                actual = json.loads(rec.read_bytes()); rec.unlink()
                expected = dict(host='example.invalid', user='fixture', port=22, remote_port=18088)
                if case in ('identity', 'both'): expected['identity_file'] = str(d/'synthetic files/身份 fixture')
                if case in ('trust', 'both'): expected['known_hosts_file'] = str(d/'synthetic files/known hosts')
                assert actual['ssh'] == expected, 'UI selection did not reach the owner configuration: '+case
                for k in ('tunnel', 'handoff'):
                    assert actual[k].count('StrictHostKeyChecking=yes') == actual[k].count('UpdateHostKeys=no') == 1
                if generation == 'old':
                    baseline = actual
                else:
                    assert baseline is not None
                    opts = []
                    if 'identity_file' in expected:
                        opts.extend(['-o', 'IdentityFile="'+(d/'synthetic files/身份 fixture').as_posix()+'"', '-o', 'IdentitiesOnly=yes'])
                    if 'known_hosts_file' in expected:
                        opts.extend(['-o', 'UserKnownHostsFile="'+(d/'synthetic files/known hosts').as_posix()+'"'])
                    for k in ('tunnel', 'handoff'):
                        legacy = baseline[k]; at = legacy.index('-p')
                        assert actual[k] == legacy[:at] + opts + legacy[at:], 'unexpected managed '+k+' argv: '+case
                print('PASS packaged managed UI -> owner parser/config:', generation, case, flush=True)

if __name__ == '__main__':
    assert __debug__ and sys.version_info[:2] == (3,11)
    run(*map(Path, sys.argv[1:]))
