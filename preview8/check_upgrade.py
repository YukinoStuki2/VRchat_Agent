"""Deferred acceptance only: the .7 disposable vrc-get upgrade check, advanced by one version.
No authentication, Unity, SSH, release or feed writes. Not part of packaging or CI.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from prepare import ENTRY, PACKAGE, VERSION, filesha, require, verify

OLD = '0.2.0-preview.7'
DEP = 'com.coplaydev.unity-mcp'
URL = 'https://raw.githubusercontent.com/YukinoStuki2/VRchat_Agent/vpm/index.json'


def check(base, frozen, assets, binary):
    verify(base, frozen, assets)
    require(filesha(binary)=='ed3ebff3f896fee05ab971877fe4431279ae5321409473212ed19ad5f836a652', 'unapproved vrc-get binary')
    with urllib.request.urlopen(URL,timeout=20) as response:
        entries=json.load(response)['packages'][PACKAGE]['versions']
    for v, path in [(OLD,HERE.parent/'preview7'/ENTRY),(VERSION,frozen/ENTRY)]:
        require(entries.get(v)==json.loads(path.read_bytes()), 'canonical VPM entry mismatch: '+v)
    rows=json.loads((frozen/'members.json').read_bytes())
    with tempfile.TemporaryDirectory() as td:
        t=Path(td); project=t/'project'; packages=project/'Packages'; marker=project/'Assets/marker'
        for p in (packages,marker.parent,project/'ProjectSettings',t/'home'): p.mkdir(parents=True)
        marker.write_bytes(b'fixture-only'); manifest=packages/'manifest.json'
        original=b'{"dependencies":{"com.unity.modules.audio":"1.0.0"}}'; manifest.write_bytes(original)
        (packages/'vpm-manifest.json').write_bytes(b'{"dependencies":{},"locked":{}}')
        (project/'ProjectSettings/ProjectVersion.txt').write_text('m_EditorVersion: 2022.3.22f1\n')
        env=dict(HOME=str(t/'home'),XDG_CONFIG_HOME=str(t/'config'),XDG_DATA_HOME=str(t/'data'),XDG_CACHE_HOME=str(t/'cache'),PATH='/usr/bin:/bin',LANG='C.UTF-8',TMPDIR=td)
        def run(*args):
            subprocess.run([binary,*args],env=env,cwd=project,timeout=180,stdin=subprocess.DEVNULL,check=True)
        run('repo','add','--no-update',URL)
        for version,key in [(OLD,'old'),(VERSION,'new')]:
            run('install',PACKAGE,version,'--prerelease','--no-update','-y')
            locked=json.loads((packages/'vpm-manifest.json').read_bytes())['locked']
            for name,expected in [(PACKAGE,version),(DEP,'10.2.0')]:
                installed=json.loads((packages/name/'package.json').read_bytes())
                require(locked[name]['version']==installed['version']==expected, 'installed version mismatch: '+name)
            for n,row in rows.items():
                p=packages/PACKAGE/n
                require((filesha(p) if p.is_file() else None)==row[key], 'installed member mismatch: '+n)
            require(marker.read_bytes()==b'fixture-only' and manifest.read_bytes()==original, 'unrelated project write')
            print('canonical feed upgrade verified:',version,flush=True)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--after-publication',action='store_true',required=True,help='explicitly enable anonymous public reads')
    for name in ('base','frozen','assets','binary'): p.add_argument(name,type=Path)
    a=p.parse_args(); check(a.base,a.frozen,a.assets,a.binary.resolve())
