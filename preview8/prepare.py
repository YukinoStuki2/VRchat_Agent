"""Offline .7 -> .8 packaging. No Git, network, package execution or in-place writes."""
import argparse
import copy
from contextlib import contextmanager
import json
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from preview7.assemble import checked_path, filesha, require, sha  # inert .7 packaging helpers

BASE_SHA = '858b4d340d3e7223dc7bef45e0e9164335a34acc1f30ac88d37c8af87174a450'
PACKAGE = 'com.yukino.vrchat-agent'
VERSION = '0.2.0-preview.8'
TAG = 'hermes-preview-' + VERSION
ARCHIVE = f'{PACKAGE}-{VERSION}.zip'
ENTRY = 'vpm-entry.json'
DELTA = 'preview.7-to-.8.zst'
MANIFEST = 'package.json'
DESC = 'Runtime~/portable-launch.json'
OWNER = 'Runtime~/launcher/editor_owner.py'
GENERATED = {MANIFEST, DESC}
RELEASE = 'https://github.com/YukinoStuki2/VRchat_Agent/releases/'


def formatted(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def plain(path):
    require('..' not in path.absolute().parts and not any(p.is_symlink() for p in (path, *path.absolute().parents)), 'unsafe path: '+str(path))


@contextmanager
def fresh(path, *inputs):
    path = path.absolute(); plain(path)
    require(all(not path.is_relative_to(p.resolve()) for p in (*inputs, HERE.parent)), 'output must be outside the input trees and checkout')
    require(not path.exists(), 'output already exists')
    path.mkdir(mode=0o700)  # existing, trusted parent; exclusive reservation
    try:
        yield
    except BaseException:
        shutil.rmtree(path)
        raise


def baseline(path):
    require(path.is_file() and filesha(path) == BASE_SHA, 'wrong .7 ZIP')
    return zipfile.ZipFile(path)


def changed(old, root, *, building):
    plain(root); require(root.is_dir(), 'missing overlay')
    inputs = {}
    for p in sorted(root.rglob('*')):
        require(not p.is_symlink(), 'symlink in overlay')
        if p.is_dir():
            continue
        name = p.relative_to(root).as_posix()
        require(stat.S_ISREG(p.stat().st_mode), 'non-file in overlay')
        if name not in GENERATED:
            require(re.fullmatch(r'(?:Editor/(?:[A-Za-z_][\w-]*/)*[A-Za-z_][\w-]*\.cs|Runtime~/(?:launcher|runtime)/[A-Za-z_][\w-]*\.py)(?:\.meta)?', name, re.ASCII), 'unexpected overlay file: '+name)
            require(name in old.NameToInfo or str(PurePosixPath(name).parent)+'.meta' in old.NameToInfo, 'new directory outside packaging scope: '+name)
        inputs[name] = checked_path(root, name).read_bytes()
    metadata = {}
    pkg = json.loads(old.read(MANIFEST))
    pkg.update(version=VERSION, url=RELEASE+f'download/{TAG}/{ARCHIVE}', documentationUrl=RELEASE+'tag/'+TAG)
    pkg['vrchatAgentVerification'].update(scope='connection-diagnostics-preview', source_review='targeted diagnostics candidate; not full dependency or Unity acceptance')
    metadata[MANIFEST] = formatted(pkg)
    raw = old.read(DESC); entries = json.loads(raw)['files']
    old_owner = sha(old.read(OWNER)); new_owner = sha(inputs.get(OWNER, old.read(OWNER)))
    require(entries['launcher/editor_owner.py'] == old_owner and raw.count(old_owner.encode()) == 1, 'wrong .7 descriptor')
    metadata[DESC] = raw.replace(old_owner.encode(), new_owner.encode())
    for name, data in metadata.items():
        supplied = inputs.get(name, old.read(name))
        require(supplied == data or building and supplied == old.read(name), 'metadata drift: '+name)
        inputs[name] = data
    changes = {n:b for n,b in inputs.items() if n not in old.NameToInfo or b != old.read(n)}
    added = set(changes) - old.NameToInfo.keys()
    names = old.namelist() + sorted(added)
    require(len(names) == len({n.casefold() for n in names}), 'duplicate or case alias')
    for n in added:
        require((n[:-5] if n.endswith('.meta') else n+'.meta') in added, 'new source and .meta required: '+n)
        # Windows file aliases are not new, distinct Unity assets.
        require(not PurePosixPath(n).is_reserved() and not re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])', PurePosixPath(n).name.split('.')[0]), 'reserved member: '+n)
    require(all(not n.endswith('.meta') or n in added for n in changes), 'existing Unity metadata changed')
    if added:
        guids = set()
        for n in names:
            if n.endswith('.meta') and (n.startswith('Editor/') or n.startswith('Runtime~/launcher/') or n.startswith('Runtime~/runtime/')):
                matches = re.findall(rb'^guid: ([0-9a-f]{32})\s*$', changes[n] if n in changes else old.read(n), re.M)
                require(len(matches) == 1 and matches[0] not in guids, 'missing or duplicate Unity GUID: '+n)
                guids.add(matches[0])
    for n,h in json.loads(metadata[DESC])['files'].items():
        member = 'Runtime~/'+n
        require(h == sha(changes[member] if member in changes else old.read(member)), 'portable launch mismatch: '+n)
    require(set(changes)-GENERATED, 'no product changes supplied')
    rows = {n:{'old':sha(old.read(n)) if n in old.NameToInfo else None, 'new':sha(changes[n])} for n in sorted(changes)}
    return names, changes, rows


def info_for(old, n):
    if n in old.NameToInfo:
        return copy.copy(old.getinfo(n))
    i = zipfile.ZipInfo(n, (2026,1,1,0,0,0)); i.compress_type = zipfile.ZIP_DEFLATED
    i.create_system = 3; i.external_attr = 0o100644 << 16
    return i


def receipts(pkg, digest):
    entry = formatted(dict(json.loads(pkg), zipSHA256=digest))
    sums = f'{digest}  {ARCHIVE}\n{sha(entry)}  {ENTRY}\n'.encode('ascii')
    return entry, sums


def verify(base, frozen, assets):
    plain(frozen); plain(assets)
    with baseline(base) as old:
        require({p.name for p in assets.iterdir()} == {ARCHIVE, ENTRY}, 'unexpected asset set')
        for n in (ARCHIVE, ENTRY):
            require(checked_path(assets,n).is_file(), 'non-file asset')
        names, changes, rows = changed(old, frozen/'overlay', building=False)
        require(checked_path(frozen,'members.json').read_bytes() == formatted(rows), 'old/new member manifest mismatch')
        digest = filesha(assets/ARCHIVE)
        entry, sums = receipts(changes[MANIFEST], digest)
        require(checked_path(frozen,ENTRY).read_bytes() == entry == (assets/ENTRY).read_bytes(), 'VPM entry/ZIP mismatch')
        require(checked_path(frozen,'assets.sha256').read_bytes() == sums, 'asset digest mismatch')
        with zipfile.ZipFile(assets/ARCHIVE) as new:
            require(new.namelist() == names and new.comment == old.comment, 'archive membership/order/comment drift')
            for n in names:
                expected = info_for(old,n); observed = new.getinfo(n)
                for key in ('external_attr','create_system','date_time','compress_type','comment','extra','flag_bits'):
                    require(getattr(expected,key)==getattr(observed,key), f'ZIP {key} drift: {n}')
                require(new.read(n) == (changes[n] if n in changes else old.read(n)), 'member bytes drift: '+n)
    print(f'verified {VERSION}: {len(names)} members, {len(rows)} changed/new, ZIP SHA-256 {digest}', flush=True)


def zstd(base, src, dst, decode=False):
    subprocess.run(['zstd','-q',*(['-d'] if decode else []),'--patch-from='+str(base.resolve()),src.resolve(),'-o',dst.resolve()], check=True, timeout=240)


def recover(base, frozen, out):
    with baseline(base):  # validate before passing the dictionary to the external decoder
        pass
    plain(frozen)
    with fresh(out, frozen):
        zstd(base, checked_path(frozen,DELTA), out/ARCHIVE, decode=True)
        shutil.copyfile(checked_path(frozen,ENTRY), out/ENTRY)
        verify(base, frozen, out)


def build(base, overlay, out, allow):
    with baseline(base) as old:
        names, changes, rows = changed(old, overlay, building=True)
        require(len(set(allow)) == len(allow) and set(allow) == set(rows)-GENERATED, 'changed product files differ from explicit allowlist: '+repr(sorted(set(rows)-GENERATED)))
        with fresh(out, overlay):
            frozen, assets = out/'inputs', out/'assets'; frozen.mkdir(); assets.mkdir()
            for n,b in changes.items():
                p = frozen/'overlay'/n; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(b)
            (frozen/'members.json').write_bytes(formatted(rows))
            with zipfile.ZipFile(assets/ARCHIVE, 'x') as new:
                new.comment = old.comment
                for n in names:
                    new.writestr(info_for(old,n), changes[n] if n in changes else old.read(n))
            entry, sums = receipts(changes[MANIFEST], filesha(assets/ARCHIVE))
            (frozen/ENTRY).write_bytes(entry); (assets/ENTRY).write_bytes(entry); (frozen/'assets.sha256').write_bytes(sums)
            verify(base, frozen, assets)
            zstd(base, assets/ARCHIVE, frozen/DELTA)
            # Verify the same delta transaction that CI will use, not just the serializer.
            readback = out/'delta-readback'; recover(base, frozen, readback); shutil.rmtree(readback)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__); sub = cli.add_subparsers(dest='cmd', required=True)
    for cmd in ('build','recover','verify'):
        p = sub.add_parser(cmd); p.add_argument('base', type=Path)
        p.add_argument('source', type=Path, help='working overlay for build; frozen inputs directory otherwise')
        p.add_argument('target', type=Path, help='new directory for build/recover; existing exact asset directory for verify')
        if cmd == 'build':
            p.add_argument('--allow', nargs='+', required=True, metavar='MEMBER', help='exact changed product names; metadata is derived')
    args = cli.parse_args()
    if args.cmd == 'build': build(args.base, args.source, args.target, args.allow)
    elif args.cmd == 'recover': recover(args.base, args.source, args.target)
    else: verify(args.base, args.source, args.target)
