"""Local-only renderer and append-only VPM feed proposal. Never invokes git, gh or curl."""
import argparse
import copy
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import yaml
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package as p

FEED = 'https://raw.githubusercontent.com/YukinoStuki2/VRchat_Agent/vpm/index.json'
BRANCH = 'preview10-ssh-auth-selection'
WORKFLOWS = p.HERE.parent/'.github/workflows'
CI = WORKFLOWS/'preview10-windows.yml'
OUTPUT = WORKFLOWS/'preview10-publish.yml'
FROZEN = p.HERE/'package-inputs'
JOB = 'Windows offline SSH selection'
STEPS = ['Recover exact packaged candidate from public preview.9',
         'Test SSH authentication and host trust without connecting',
         'Compile packaged Editor and parse selected owner arguments']


def freshfile(out, blob):
    p.plain(out)
    with out.open('xb') as f:
        f.write(blob)


def contract(ci):
    doc = yaml.load(p.regular(ci).read_bytes(), Loader=yaml.BaseLoader)
    p.require(doc['name'] == 'Preview 10 Windows SSH auth options' and
              doc['on'] == {'push': {'branches': [BRANCH]}} and doc['permissions'] == {'contents': 'read'},
              'wrong CI identity, triggers or permissions')
    job = doc['jobs']['windows']
    p.require(set(doc['jobs']) == {'windows'} and job['name'] == JOB and job['runs-on'] == 'windows-2022' and
              [s.get('name') for s in job['steps'] if 'run' in s] == STEPS and
              all('continue-on-error' not in s and 'if' not in s for s in [job, *job['steps']]),
              'required Windows runner or steps missing/conditional')
    return json.dumps({JOB: dict(label='windows-2022', steps=STEPS)}, separators=(',', ':'))


def publisher(zip_sha, entry_sha, delta_sha):
    src = (p.HERE/'package-publish.yml.in').read_text(encoding='utf-8')
    pins = dict(ZIP=zip_sha, ENTRY=entry_sha, DELTA=delta_sha, CI=p.filesha(CI))
    p.require(all(re.fullmatch('[a-f0-9]{64}', v) for v in pins.values()), 'invalid digest')
    for key, value in {**pins, 'JOBS': contract(CI)}.items():
        mark = '@' + key + '@'
        p.require(src.count(mark) == 1, 'invalid template marker: '+key)
        src = src.replace(mark, value)
    doc = yaml.load(src, Loader=yaml.BaseLoader)
    verify, release = (doc['jobs'][k] for k in ('verify','release'))
    p.require(doc['on'] == {'push': {'tags': [p.TAG]}} and doc['permissions'] == {} and
              set(doc['jobs']) == {'verify','release'} and release['needs'] == 'verify' and
              verify['permissions'] == {'contents':'read'} and release['permissions'] == {'actions':'read','contents':'write'} and
              not any('uses' in s for s in release['steps']) and doc['env']['BASE_SHA'] == p.BASE_SHA and
              doc['env']['TAG'] == p.TAG and doc['env']['ZIP'] == p.ZIP and doc['env']['BRANCH'] == BRANCH,
              'wrong publisher identity, scope or permissions')
    for job in (verify,release):
        for step in job['steps']:
            if 'run' in step:
                subprocess.run(['/bin/bash', '-n'], input=step['run'], text=True, check=True, env={'PATH':'/usr/bin:/bin'})
    return src.encode('utf-8')


def render(base, assets, zip_sha, entry_sha, delta_sha, check_only):
    # Reviewed digests are supplied by the parent, not inferred from whatever happens to be on disk.
    for path, pin in ((assets/p.ZIP, zip_sha), (assets/p.ENTRY, entry_sha), (FROZEN/p.DELTA, delta_sha)):
        p.require(re.fullmatch('[a-f0-9]{64}', pin) and p.filesha(p.regular(path)) == pin,
                  'expected final freeze digest mismatch for '+path.name)
    p.match(base, FROZEN, p.HERE/'product-overlay')
    p.verify(base, FROZEN, assets)
    with tempfile.TemporaryDirectory(prefix='verify-final-delta-') as td:
        p.recover(base, FROZEN, Path(td)/'assets')
    blob = publisher(zip_sha, entry_sha, delta_sha)
    if check_only:
        p.require(p.regular(OUTPUT).read_bytes() == blob, 'stale rendered publisher')
    else:
        freshfile(OUTPUT, blob)
    print('PASS exact tag publisher:', OUTPUT, p.sha(blob))


def feed(base,assets,index,output):
    frozen = FROZEN
    p.require(not output.absolute().is_relative_to(p.HERE.parent), "feed proposal must be outside checkout")
    p.verify(base,frozen,assets)
    p.require(p.regular(OUTPUT).read_bytes() == publisher(p.filesha(assets/p.ZIP), p.filesha(assets/p.ENTRY),
                                                          p.filesha(frozen/p.DELTA)), 'publisher/frozen assets differ')
    def unique(pairs):
        d=dict(pairs);p.require(len(d)==len(pairs),'duplicate feed field');return d
    old=json.loads(p.regular(index).read_bytes(),object_pairs_hook=unique);new=copy.deepcopy(old)
    p.require(old['id']=='com.yukino.vrchat-agent.vpm' and old['url']==FEED,'wrong feed')
    rows=new['packages'][p.ID]['versions'];p.require(p.NEW not in rows and p.sha(p.formatted(rows[p.OLD]))==p.ENTRY9_SHA,'existing candidate or wrong .9 entry')
    entry=json.loads((assets/p.ENTRY).read_bytes());rows[p.NEW]=entry;raw=p.formatted(new)
    probe=json.loads(raw);p.require(probe['packages'][p.ID]['versions'].pop(p.NEW)==entry and probe==old,'feed changed beyond new version')
    freshfile(output,raw);print('LOCAL ONLY: feed preserves every historical object; appended',p.NEW,'sha256',p.filesha(output))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest='cmd', required=True)
    gen = sub.add_parser('render'); gen.set_defaults(fn=render)
    gen.add_argument('base', type=Path); gen.add_argument('assets', type=Path)
    for name in ('zip-sha', 'entry-sha', 'delta-sha'):
        gen.add_argument('--'+name, required=True)
    gen.add_argument('--check-only', action='store_true', help='require existing workflow to match; never overwrite')
    proposal = sub.add_parser('feed'); proposal.set_defaults(fn=feed)
    for name in ('base', 'assets', 'index', 'output'):
        proposal.add_argument(name, type=Path)
    args = vars(ap.parse_args()); args.pop('cmd'); args.pop('fn')(**args)
