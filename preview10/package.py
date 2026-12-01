"""Offline preview.9 -> preview.10 packer. Never execute package contents. Python 3.11+, zstd."""
import argparse, copy, json, shutil, stat, sys, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from preview8.prepare import checked_path, filesha, formatted, fresh, plain, require, sha, zstd

ID = 'com.yukino.vrchat-agent'
OLD, NEW = '0.2.0-preview.9', '0.2.0-preview.10'
BASE_SHA = 'ee94463cf924bc5036190dc602f1117b740d41ff8c4f2deba58b0c60adf37f56'
ENTRY9_SHA = 'f67a464c0ec1cd8b9bf9741c307e33d7b5a8d2e9e1a752c190ddf7d4f61bddcc'
RELEASE = 'https://github.com/YukinoStuki2/VRchat_Agent/releases/'
TAG = 'hermes-preview-' + NEW
ZIP = f'{ID}-{NEW}.zip'
ENTRY, DELTA, MANIFEST = 'vpm-entry.json', 'preview.9-to-.10.zst', 'package.json'
DESC = 'Runtime~/portable-launch.json'
PRODUCT = {
    'Editor/CandidateWindow.cs',
    'Editor/EditorOwnerProcess.cs',
    'Runtime~/launcher/candidate_launch.py',
    'Runtime~/launcher/editor_owner.py',
}
ATTR = b'* -text\n**/* -text\n'


def regular(path):
    plain(path)
    require(path.is_file() and stat.S_ISREG(path.stat().st_mode), 'expected regular file: ' + str(path))
    return path


def baseline(path):
    require(filesha(regular(path)) == BASE_SHA, 'wrong .9 baseline ZIP')
    return zipfile.ZipFile(path)


def replacements(z, root):
    plain(root)
    require(root.is_dir(), 'missing product overlay')
    for p in root.rglob('*'):
        require(not p.is_symlink(), 'symlink in overlay')
    require({p.relative_to(root).as_posix() for p in root.rglob('*') if not p.is_dir()} == PRODUCT,
            'wrong product overlay set')
    data = {n: regular(checked_path(root, n)).read_bytes() for n in PRODUCT}
    require(all(data[n] and data[n] != z.read(n) for n in PRODUCT), 'empty or unchanged product member')
    pkg = json.loads(z.read(MANIFEST))
    require(pkg['name'] == ID and pkg['version'] == OLD, 'wrong baseline manifest')
    pkg.update(version=NEW, url=f'{RELEASE}download/{TAG}/{ZIP}', documentationUrl=RELEASE + 'tag/' + TAG)
    pkg['vrchatAgentVerification'].update(
        scope='windows-ssh-auth-selection-preview',
        source_review='targeted SSH identity and host-key selection change; not full dependency or Unity acceptance')
    data[MANIFEST] = formatted(pkg)
    descriptor = z.read(DESC)
    members = ('python/python.exe', 'launcher/editor_owner.py', 'launcher/direct_python.py')
    previous = {n: sha(z.read('Runtime~/' + n)) for n in members}
    expected = dict(schema=1, platform='windows-x86_64', python_version='3.11.16', files=previous)
    require(json.loads(descriptor) == expected, 'wrong baseline portable-launch descriptor')
    owned = {n: sha(data['Runtime~/' + n]) if 'Runtime~/' + n in data else previous[n] for n in members}
    owner = 'launcher/editor_owner.py'
    old_digest = previous[owner].encode('ascii')
    require(owned[owner] != previous[owner] and descriptor.count(old_digest) == 1, 'owner pin not uniquely replaceable')
    data[DESC] = descriptor.replace(old_digest, owned[owner].encode('ascii'))
    require(json.loads(data[DESC]) == dict(expected, files=owned), 'candidate portable-launch digest mismatch')
    return data


def receipts(z, data):
    return formatted({n: dict(old=sha(z.read(n)), new=sha(data[n])) for n in sorted(data)})


def asset_receipts(pkg, zipsha):
    entry = formatted(dict(json.loads(pkg), zipSHA256=zipsha))
    return entry, f'{zipsha}  {ZIP}\n{sha(entry)}  {ENTRY}\n'.encode('ascii')


def inputs(z, frozen):
    plain(frozen)
    require({p.name for p in frozen.iterdir()} ==
            {'.gitattributes', 'overlay', 'members.json', 'assets.sha256', ENTRY, DELTA, 'delta.sha256'},
            'wrong frozen input set')
    for n in ('.gitattributes', 'members.json', 'assets.sha256', ENTRY, DELTA, 'delta.sha256'):
        regular(frozen / n)
    require((frozen / '.gitattributes').read_bytes() == ATTR, 'checkout attribute drift')
    data = replacements(z, frozen / 'overlay')
    require(receipts(z, data) == (frozen / 'members.json').read_bytes(), 'member pin mismatch')
    d = filesha(frozen / DELTA)
    require((frozen / 'delta.sha256').read_bytes() == f'{d}  {DELTA}\n'.encode('ascii'), 'delta pin mismatch')
    row = json.loads((frozen / ENTRY).read_bytes())
    h = row.get('zipSHA256', '')
    import re
    require(isinstance(h, str) and re.fullmatch(r'[0-9a-f]{64}', h), 'bad entry digest')
    entry, sums = asset_receipts(data[MANIFEST], h)
    require((frozen / ENTRY).read_bytes() == entry and (frozen / 'assets.sha256').read_bytes() == sums,
            'entry/manifest mismatch')
    return data, h


def verify(base, frozen, assets):
    plain(assets)
    with baseline(base) as old:
        data, pin = inputs(old, frozen)
        require({p.name for p in assets.iterdir()} == {ZIP, ENTRY}, 'wrong asset set')
        require(regular(assets / ENTRY).read_bytes() == (frozen / ENTRY).read_bytes() and
                filesha(regular(assets / ZIP)) == pin, 'public asset digest mismatch')
        with zipfile.ZipFile(assets / ZIP) as after:
            names = old.namelist()
            require(len(names) == len({n.casefold() for n in names}) and names == after.namelist() and
                    old.comment == after.comment, 'ZIP membership/order/alias/comment drift')
            for n in names:
                a, b = old.getinfo(n), after.getinfo(n)
                require(all(getattr(a, k) == getattr(b, k) for k in
                            ('external_attr', 'create_system', 'date_time', 'compress_type', 'comment',
                             'extra', 'flag_bits', 'internal_attr', 'create_version', 'extract_version')),
                        'ZIP header drift: ' + n)
                require(after.read(n) == (data[n] if n in data else old.read(n)), 'ZIP member drift: ' + n)
    print(f'PASS {NEW}: {len(names)} members; {len(data)} changed; owned runtime digests verified; ZIP {pin}', flush=True)


def recover(base, frozen, out):
    with baseline(base) as z:
        inputs(z, frozen)
    with fresh(out, frozen):
        zstd(base, frozen / DELTA, out / ZIP, decode=True)
        shutil.copyfile(frozen / ENTRY, out / ENTRY)
        verify(base, frozen, out)


def build(base, overlay, out):
    with baseline(base) as z:
        data = replacements(z, overlay)
        with fresh(out, overlay):
            frozen, assets = out / 'inputs', out / 'assets'
            frozen.mkdir()
            assets.mkdir()
            for n in PRODUCT:
                p = frozen / 'overlay' / n
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data[n])
            (frozen / 'members.json').write_bytes(receipts(z, data))
            (frozen / '.gitattributes').write_bytes(ATTR)
            with zipfile.ZipFile(assets / ZIP, 'x') as after:
                after.comment = z.comment
                for i in z.infolist():
                    after.writestr(copy.copy(i), data[i.filename] if i.filename in data else z.read(i))
            entry, sums = asset_receipts(data[MANIFEST], filesha(assets / ZIP))
            (frozen / ENTRY).write_bytes(entry)
            (assets / ENTRY).write_bytes(entry)
            (frozen / 'assets.sha256').write_bytes(sums)
            zstd(base, assets / ZIP, frozen / DELTA)
            (frozen / 'delta.sha256').write_bytes(f'{filesha(frozen / DELTA)}  {DELTA}\n'.encode('ascii'))
            verify(base, frozen, assets)
            back = out / 'readback'
            recover(base, frozen, back)
            shutil.rmtree(back)


def match(base, frozen, overlay):
    with baseline(base) as z:
        require(inputs(z, frozen)[0] == replacements(z, overlay), 'frozen inputs differ from product overlay')
    print('PASS frozen product members match both source files')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='cmd', required=True)
    for fn, names in [(build, ('base', 'overlay', 'out')), (recover, ('base', 'frozen', 'out')),
                      (verify, ('base', 'frozen', 'assets')), (match, ('base', 'frozen', 'overlay'))]:
        p = sub.add_parser(fn.__name__)
        p.set_defaults(func=fn)
        for n in names:
            p.add_argument(n, type=Path)
    a = vars(cli.parse_args())
    fn = a.pop('func')
    a.pop('cmd')
    fn(**a)
