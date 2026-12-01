"""CPython 3.11: python -I -B test_ssh_auth_options.py PREVIEW9.zip PREVIEW10.zip.
Read the supplied packages directly; never extract them or start the owner/tunnel.
"""
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import types
import zipfile


class CheckFailed(Exception):
    pass


def check(ok, label):
    if not ok:
        raise CheckFailed(label)


def load_candidate(path, package_name, version):
    with path.open('rb') as f:
        digest = hashlib.file_digest(f, 'sha256').hexdigest()
    with zipfile.ZipFile(path) as archive:
        pkg = json.loads(archive.read('package.json'))
    check(pkg['name'] == 'com.yukino.vrchat-agent' and pkg['version'] == '0.2.0-preview.' + version,
          'package identity')
    if version == '9':
        check(digest == 'ee94463cf924bc5036190dc602f1117b740d41ff8c4f2deba58b0c60adf37f56', '.9 digest')
    print(f'preview.{version} SHA256 {digest}', flush=True)
    package = types.ModuleType(package_name)
    package.__path__ = [str(path.absolute() / 'Runtime~' / 'launcher')]
    sys.modules[package_name] = package
    return importlib.import_module(package_name + '.candidate_launch')


BASE = {'project': 'fixture', 'parent_pid': 2, 'local_port': 18088}
SSH = {'host': 'example.invalid', 'user': 'fixture', 'port': 122, 'remote_port': 18089}
WINDOWS = os.name == 'nt'
ROOT = 'C:\\' if WINDOWS else '/'
SEP = '\\' if WINDOWS else '/'
# Two adjacent spaces distinguish a single parsed path from ssh -G's space-joined list.
PREFIX = ROOT + 'vrc-synthetic-虚构  fixture' + SEP
IDENTITY = PREFIX + 'identity key'
HOSTS = PREFIX + "O'Brien hosts"
FILES = {'identity_file': IDENTITY, 'known_hosts_file': HOSTS}


def rejected(module, fields, reason):
    try:
        module.build_handoff_command({**BASE, 'ssh': {**SSH, **fields}})
    except ValueError as error:
        return str(error) == reason
    return False


def parse_handoff(argv):
    # Use the inbox binary, no shell, no user/system config, no stdin or agent.
    system = Path(os.environ['SystemRoot']) / 'System32/OpenSSH/ssh.exe' if WINDOWS else Path('/usr/bin/ssh')
    check(Path(argv[0]) == system and argv[1:3] == ['-F', os.devnull] and
          argv[-3:] == ['-s', 'fixture@example.invalid', 'vrchat-agent-handoff'] and '-N' not in argv,
          'fixed subsystem handoff')
    env = {k: os.environ[k] for k in ('SystemRoot', 'WINDIR', 'ProgramData') if k in os.environ}
    run = subprocess.run([str(system), '-G', *argv[1:]], env=env, stdin=subprocess.DEVNULL,
                         capture_output=True, timeout=10)
    check(run.returncode == 0, 'system ssh -G')
    # Do not decode or log unrelated config values, local paths or ssh stderr.
    return run.stdout.splitlines()


def exercise(old, new):
    check(rejected(old, FILES, 'Invalid SSH fields'), '.9 explicit-file negative control')
    default = old.build_handoff_command({**BASE, 'ssh': SSH})
    for paths in ({}, {'identity_file': IDENTITY}, {'known_hosts_file': HOSTS}, FILES):
        argv = new.build_handoff_command({**BASE, 'ssh': {**SSH, **paths}})
        extra = []
        if 'identity_file' in paths:
            extra += ['-o', 'IdentityFile="' + IDENTITY.replace('\\', '/') + '"', '-o', 'IdentitiesOnly=yes']
        if 'known_hosts_file' in paths:
            extra += ['-o', 'UserKnownHostsFile="' + HOSTS.replace('\\', '/') + '"']
        at = default.index('-p')
        check(argv == default[:at] + extra + default[at:], 'handoff argv: ' + ('+'.join(paths) or 'default'))
        parsed = parse_handoff(argv)
        check(b'stricthostkeychecking true' in parsed or b'stricthostkeychecking yes' in parsed,
              'strict host verification')
        check(b'batchmode yes' in parsed and b'exitonforwardfailure yes' in parsed, 'noninteractive forwarding')
        check((b'identitiesonly yes' in parsed) == ('identity_file' in paths), 'identity selection')
        if 'identity_file' in paths:
            # A nonexistent selection must not make OpenSSH populate default identities.
            expected_id = b'identityfile ' + IDENTITY.replace('\\', '/').encode('utf-8')
            check([line for line in parsed if line.startswith(b'identityfile ')] == [expected_id],
                  'explicit identity is the only configured identity even if unavailable')
        if 'known_hosts_file' in paths:
            expected = b'userknownhostsfile ' + HOSTS.replace('\\', '/').encode('utf-8')
            check([s for s in parsed if s.startswith(b'userknownhostsfile ')] == [expected],
                  'parsed single literal trust file')

    invalid = [None, 1, '', ' ', 'relative-key', '~/key', 'C:key', r'\rooted',
               '//server/share/key', r'\\server\share\key', r'\\?\C:\key', r'\\.\pipe\key',
               'file:///key', ROOT, PREFIX, PREFIX + 'key' + SEP + SEP + 'leaf',
               PREFIX + '.' + SEP + 'key', PREFIX + '..' + SEP + 'key', PREFIX + 'x:key',
               PREFIX + 'key.', PREFIX + 'key ', PREFIX + 'a' * 4096]
    invalid.extend(PREFIX + 'k' + token + 'y' for token in (
        '\x00', '\t', '\r', '\n', '\x1f', '\x7f', '\x85', '\u2028', '\u202e', '\ud800',
        '"', '?', '*', '[ab]', '%h', '${HOME}', '<', '>', '|'))
    if WINDOWS:
        invalid.extend(['/rooted', PREFIX + 'NuL.txt', PREFIX + 'COM¹.log' + SEP + 'key'])
    else:
        invalid.extend([r'C:\absolute\key', PREFIX + r'a\b'])
    for name in FILES:
        for i, value in enumerate(invalid):
            check(rejected(new, {name: value}, 'Invalid SSH path'), f'rejected {name} case {i}')

    # Older owner fixtures supply the original Namespace without either new attribute.
    owner = importlib.import_module(new.__package__ + '.editor_owner')
    args = types.SimpleNamespace(client=['hermes'], hermes_host=SSH['host'], hermes_user=SSH['user'],
                                 hermes_port=SSH['port'], hermes_forward_port=SSH['remote_port'])
    check(owner.hermes_config(args, BASE) == {**BASE, 'ssh': SSH}, 'legacy owner args')
    args.hermes_identity_file, args.hermes_known_hosts_file = IDENTITY, HOSTS
    check(owner.hermes_config(args, BASE) == {**BASE, 'ssh': {**SSH, **FILES}}, 'owner selected files')
    check(owner.hermes_config(types.SimpleNamespace(client=[]), BASE) is None, 'no Hermes selection')
    args.client = []
    try:
        owner.hermes_config(args, BASE)
    except ValueError as error:
        check(str(error) == 'hermes_not_selected', 'Hermes selection guard')
    else:
        raise CheckFailed('Hermes selection guard')


def main(base, fixed):
    old = load_candidate(base, 'baseline_launcher', '9')
    new = load_candidate(fixed, 'launcher', '10')
    exercise(old, new)
    print('PASS handoff argv and system ssh -G (' + sys.platform + ')')


if __name__ == '__main__':
    sys.dont_write_bytecode = True
    if len(sys.argv) != 3:
        sys.exit('usage: test_ssh_auth_options.py PREVIEW9.zip PREVIEW10.zip')
    try:
        main(Path(sys.argv[1]), Path(sys.argv[2]))
    except CheckFailed as error:
        sys.exit('FAIL: ' + str(error))
    except Exception as error:
        sys.exit('FAIL: ' + type(error).__name__)  # No path-bearing exception text.
