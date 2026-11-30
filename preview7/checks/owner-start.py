"""Compile the two packaged owner classes and exercise real, private, test-child processes only."""
import hashlib,json,os,shutil,subprocess as sp,sys,tempfile,zipfile
from pathlib import Path
here=Path(__file__).resolve().parent

def report(kind,value,trace):
    text=f'{kind.__name__}: {value}'.replace('%','%25').replace('\r','%0D').replace('\n','%0A')
    print(f'::error title=owner-start::{text}',flush=True)
sys.excepthook=report
pkg=Path(sys.argv[1]);assert __debug__
with pkg.open('rb') as f:assert hashlib.file_digest(f,'sha256').hexdigest()==json.loads((here.parent/'vpm-entry.json').read_bytes())['zipSHA256']
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    with zipfile.ZipFile(pkg) as z:
        for n in ('EditorOwnerProcess.cs','EditorPeerChannel.cs'):(d/n).write_bytes(z.read('Editor/'+n))
    shutil.copyfile(here/'OwnerStart.cs',d/'OwnerStart.cs')
    (d/'bad.exe').write_bytes(b'not executable')
    (d/'direct_python.py').write_text("import json,os,sys\nfrom pathlib import Path\nbad=Path('mode').read_text()=='no-child'\nprint(json.dumps(dict(selected=sys.executable,executable=str(Path('bad.exe').resolve()) if bad else sys.executable,windows=os.name=='nt')))\n",encoding='utf8')
    (d/'editor_owner.py').write_text("import json\nfrom pathlib import Path\nassert input()=='start'\nif Path('mode').read_text()=='clean': print(json.dumps(dict(kind='stopped',phase='stopped',process_cleanup_complete=True,probe_cleanup_complete=True,probe_session_cleanup_confirmed=True)),flush=True)\n",encoding='utf8')
    (d/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    (d/'Check.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework></PropertyGroup><ItemGroup><Reference Include="Newtonsoft.Json" HintPath="$(MSBuildBinPath)/Newtonsoft.Json.dll" /></ItemGroup></Project>')
    build=sp.run(['dotnet','build','--disable-build-servers','--nologo','-v:q','-p:UseSharedCompilation=false'],cwd=d,timeout=100,capture_output=True,text=True)
    print('::group::owner-start build stdout')
    print(build.stdout,end=''); print(build.stderr,end='')
    print('::endgroup::')
    if build.returncode: raise RuntimeError('dotnet build failed: '+str(build.returncode))
    result=sp.run(['dotnet',d/'bin/Debug/net8.0/Check.dll',sys.executable],cwd=d,timeout=45,capture_output=True,text=True)
    print('::group::owner-start test stdout')
    print(result.stdout,end=''); print(result.stderr,end='')
    print('::endgroup::')
    if result.returncode:
        import re
        events=[s for s in result.stderr.splitlines() if re.fullmatch(r'(?:CASE (?:no-child|no-receipt|clean)|STATE (?:no-child|no-receipt|clean) pid=[01] cleanup=[01]|TRACE [\w`]+ [\w<>.$`+-]+ -?\d+)',s)]
        types=re.findall(r'Unhandled exception\. ([a-zA-Z0-9_.]+)',result.stderr)
        raise RuntimeError(f'owner-start child exit {result.returncode}; '+', '.join(events[-24:]+types[:1]))
    assert result.stdout.splitlines()==['PASS no-child','PASS no-receipt','PASS clean'],result.stdout
    print(result.stdout,end='')
