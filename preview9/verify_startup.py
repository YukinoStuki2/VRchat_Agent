"""Offline two-boundary regression. On Windows also run inbox ssh.exe -V only."""
import argparse
import ast
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent


def check(cond, why):
    if not cond:
        raise RuntimeError(why)


def filter_from(mod, family):
    tree = ast.parse(mod.read_text(encoding='utf-8'))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'child_environment')
    env = {'os': SimpleNamespace(name=family, environ={}), 're': re}
    exec(compile(ast.Module(body=[fn], type_ignores=[]), str(mod), 'exec'), env)
    return env['child_environment']


def run(src, release, native):
    editor = (src/'Editor/EditorOwnerProcess.cs').read_text(encoding='utf-8-sig')
    start = editor.index('info.EnvironmentVariables.Clear();', editor.index('string sshArguments = HermesArguments('))
    stop = editor.index('info.EnvironmentVariables["PYTHONUTF8"]', start)
    cs = editor[start:stop]
    # Compile the literal environment projection from the production launcher, not a copied list.
    with tempfile.TemporaryDirectory(prefix='vrc-ssh-env-') as tmp:
        tmp = Path(tmp)
        (tmp/'probe.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><OutputType>Exe</OutputType><TargetFramework>net8.0</TargetFramework></PropertyGroup></Project>', encoding='utf-8')
        (tmp/'Program.cs').write_text('using System; using System.Diagnostics; class Program { static int Main(string[] args) { var info = new ProcessStartInfo(); bool remoteHandoff = args[0] == "remote";\n'+cs+'\nif(info.EnvironmentVariables.ContainsKey("VRC_TEST_NOT_INHERITED")) return 3; Console.WriteLine(info.EnvironmentVariables.ContainsKey("ProgramData") ? info.EnvironmentVariables["ProgramData"] : "__ABSENT__"); return 0; } }', encoding='utf-8')
        dotnet = os.environ.get('DOTNET_EXE', 'dotnet')
        subprocess.run([dotnet,'build','probe.csproj','--nologo','-v:q','-p:NuGetAudit=false'], cwd=tmp, check=True, timeout=90)
        proj_env=dict(os.environ, VRC_TEST_NOT_INHERITED='synthetic-only')
        if native:
            check(os.name=='nt','Windows kernel required for --windows'); pd=os.environ['ProgramData']; check(bool(pd),'system ProgramData missing')
        else:
            pd='synthetic-program-data'
        proj_env['ProgramData']=pd
        def project(role):
            return subprocess.check_output([dotnet,str(tmp/'bin/Debug/net8.0/probe.dll'),role],env=proj_env,text=True,timeout=15).strip()
        external=project('remote'); local=project('local'); check(local=='__ABSENT__','non-handoff owner inherited ProgramData');
        check(external==(pd if native and not release else '__ABSENT__'),'unexpected Editor->owner environment')
        py=src/'Runtime~/launcher/candidate_launch.py'; bad='VRC_TEST_NOT_INHERITED'
        for style in ('ProgramData','PROGRAMDATA'):
            only={style:pd,'SYSTEMROOT':'synthetic-system-root',bad:'synthetic-only'}
            win=filter_from(py,'nt')(source=only); linux=filter_from(py,'posix')(source=only)
            check((win.get(style)==pd) == (not release),'Windows owner->SSH missing or unexpected ProgramData')
            check(style not in linux and bad not in win and bad not in linux,'unrelated environment leaked')
            bound=filter_from(py,'nt')(extra={'VRCHAT_AGENT_FIXTURE':'unit'},source=only)
            check(style not in bound and bound['VRCHAT_AGENT_FIXTURE']=='unit','bound runtime environment changed')
            check(win['SYSTEMROOT']==only['SYSTEMROOT'],'existing variable lost')
        check('PROGRAMDATA' not in filter_from(py,'nt')(source={}), 'invented a system path')
        if native:
            # Reads only version. No host, socket, tunnel, config, identity or agent requests.
            ssh=Path(os.environ['SystemRoot'])/'System32/OpenSSH/ssh.exe';check(ssh.is_file(),'inbox OpenSSH client not found')
            inherited={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','PATH','TEMP','TMP','USERPROFILE')};
            if external!='__ABSENT__': inherited['ProgramData']=external
            wire=filter_from(py,'nt')(source=inherited)
            def version(env):
                out=subprocess.run([str(ssh),'-V'],env=env,capture_output=True,timeout=12)
                return out.returncode, b'OpenSSH_for_Windows' in out.stdout+out.stderr
            rc,shows_version=version(wire)
            check((rc!=0 and not shows_version) if release else (rc==0 and shows_version),'ssh.exe -V did not distinguish baseline/candidate')
            flip={k:v for k,v in wire.items() if k.upper()!='PROGRAMDATA'}
            if release: flip['ProgramData']=pd
            other,shows_other=version(flip)
            check((other==0 and shows_other) if release else (other!=0 and not shows_other),'single-variable control did not reverse result')
            print('native version-only probe exit:',rc,'single-variable control exit:',other)
    print('PASS', 'baseline' if release else 'candidate','Windows kernel and version-only startup' if native else 'portable projection only (no ssh.exe invoked)')

if __name__=='__main__':
    ap=argparse.ArgumentParser();src=ap.add_mutually_exclusive_group();src.add_argument('--root',type=Path,default=ROOT/'product-overlay');src.add_argument('--zip',type=Path);ap.add_argument('--baseline',action='store_true');ap.add_argument('--windows',action='store_true');a=ap.parse_args()
    if a.zip:
        with tempfile.TemporaryDirectory(prefix='vrc-shipped-') as td, zipfile.ZipFile(a.zip) as z:
            for n in ('Editor/EditorOwnerProcess.cs','Runtime~/launcher/candidate_launch.py'):
                f=Path(td)/n; f.parent.mkdir(parents=True,exist_ok=True); f.write_bytes(z.read(n))
            run(Path(td),a.baseline,a.windows)
    else: run(a.root,a.baseline,a.windows)
