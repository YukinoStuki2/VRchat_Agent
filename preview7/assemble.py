"""Offline: reconstruct the reviewed plugin from the immutable .6 ZIP and a small source overlay.
Usage: python preview7/assemble.py path/to/preview.6.zip path/to/new-output-dir
No upload, install, package execution or Unity project access.
"""
import copy
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path, PurePosixPath

BASE_SHA = '65da28b3d69519fd58502bd1b7790e1962bae3cae30d6f06e0d42ee1214b3e83'
PACKAGE = 'com.yukino.vrchat-agent'
VERSION = '0.2.0-preview.7'
ARCHIVE = f'{PACKAGE}-{VERSION}.zip'
HERE = Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

def filesha(path):
    with path.open('rb') as fp:
        return hashlib.file_digest(fp, 'sha256').hexdigest()

def require(value, reason):
    if not value:
        raise ValueError(reason)

def checked_path(root, name):
    p = PurePosixPath(name)
    require(p.as_posix() == name and not p.is_absolute() and '..' not in p.parts and '\\' not in name and ':' not in name and name not in ('', '.'), 'invalid overlay name')
    out = root.joinpath(*p.parts)
    require(not any(d.is_symlink() for d in (out, *out.parents) if d == root or root in d.parents), 'symlink in overlay')
    return out

def build(base, output):
    require(filesha(base) == BASE_SHA, 'wrong preview.6 ZIP')
    changes = json.loads((HERE/'members.json').read_bytes())
    overlay = HERE/'overlay'
    require({p.relative_to(overlay).as_posix() for p in overlay.rglob('*') if p.is_file()} == set(changes), 'incomplete or extra overlay files')
    data = {}
    with zipfile.ZipFile(base) as before:
        names = before.namelist()
        require(len(names) == len(set(names)) == 13349, 'wrong baseline members')
        add = sorted(set(changes).difference(names))
        ordered = [*names, *add]
        require(len(ordered) == len({n.casefold() for n in ordered}), 'case-alias in ZIP')
        for name, record in changes.items():
            body = checked_path(overlay, name).read_bytes()
            orig = sha(before.read(name)) if name not in add else None
            require(record == {'old':orig, 'new':sha(body)} and record['new'] != orig, 'overlay identity mismatch: '+name)
            if name in add:
                require(name.startswith('Editor/') and (name.endswith('.cs') and name+'.meta' in add or name.endswith('.cs.meta') and name[:-5] in add), 'unexpected new file: '+name)
            data[name] = body
        old_package = json.loads(before.read('package.json'))
        pkg = json.loads(data['package.json'])
        require(pkg['version'] == VERSION and pkg['name'] == PACKAGE, 'wrong package version')
        require(all(pkg[k] == old_package[k] for k in ('dependencies','vpmDependencies','unity')), 'dependency drift')
        release = f'https://github.com/YukinoStuki2/VRchat_Agent/releases/'
        require(pkg['url'] == release+f'download/hermes-preview-{VERSION}/{ARCHIVE}' and pkg['documentationUrl'] == release+f'tag/hermes-preview-{VERSION}', 'wrong publication URL')
        # The Editor validates these three actual launch bytes before starting anything.
        def effective(name):
            return data[name] if name in data else before.read(name)
        launch = json.loads(effective('Runtime~/portable-launch.json'))
        expected_files = {name:sha(effective('Runtime~/'+name)) for name in ('python/python.exe', 'launcher/editor_owner.py', 'launcher/direct_python.py')}
        require(launch == {'schema':1,'platform':'windows-x86_64','python_version':'3.11.16','files':expected_files}, 'portable launch entry mismatch')
        guids = set()
        for name in ordered:
            if name.endswith('.meta') and (name.startswith('Editor/') or name == 'Editor.meta'):
                body = data[name] if name in data else before.read(name)
                matches = re.findall(rb'^guid: ([0-9a-f]{32})\s*$',body,re.M)
                require(len(matches)==1 and matches[0] not in guids, 'missing or duplicate Unity GUID: '+name)
                guids.add(matches[0])
        output.mkdir(parents=True,exist_ok=False)
        dest = output/ARCHIVE
        with zipfile.ZipFile(dest, 'w') as after:
            for name in ordered:
                if name in add:
                    info=zipfile.ZipInfo(name, (2026,1,1,0,0,0)); info.compress_type=zipfile.ZIP_DEFLATED; info.create_system=3; info.external_attr=0o100644<<16
                else:
                    info=copy.copy(before.getinfo(name))
                after.writestr(info,data[name] if name in data else before.read(name))
        with zipfile.ZipFile(dest) as after:
            require(after.namelist()==ordered, 'member order drift')
            for name in ordered:
                require(after.read(name) == (data[name] if name in data else before.read(name)), 'wrong output: '+name)
        entry = dict(pkg, zipSHA256=filesha(dest))
        (output/'vpm-entry.json').write_text(json.dumps(entry,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        print(f'{VERSION}: {len(ordered)} members; {len(changes)} changed or new; {entry["zipSHA256"]}')

if __name__=='__main__':
    build(Path(sys.argv[1]),Path(sys.argv[2]))
