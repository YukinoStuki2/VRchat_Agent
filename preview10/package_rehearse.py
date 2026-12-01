"""Run actual publisher Bash with fixture-only network clients, inherited seccomp and clean runner directories."""
import argparse, ctypes as C, errno, json, os, shlex, shutil, subprocess, sys, tempfile
from pathlib import Path
import yaml
sys.path.insert(0,str(Path(__file__).resolve().parent))
import package as p
from package_release import CI, FROZEN, OUTPUT, contract, publisher

def guard():
    lib=C.CDLL('libseccomp.so.2');lib.seccomp_init.restype=C.c_void_p;ctx=C.c_void_p(lib.seccomp_init(0x7fff0000));p.require(ctx,'seccomp init')
    for call in (b'socket',b'socketpair',b'connect',b'bind',b'listen',b'accept',b'accept4',b'sendmsg',b'sendto',b'io_uring_setup'):
        nr=lib.seccomp_syscall_resolve_name(call);p.require(nr>=0 and lib.seccomp_rule_add(ctx,0x50000|errno.EPERM,nr,0)==0,'seccomp rule')
    p.require(lib.seccomp_load(ctx)==0,'seccomp load');lib.seccomp_release(ctx)

def rehearse(base=None):
    # No-arg mode: exercise the write gates on toy bytes, without candidate hashes.
    # With BASE: exercise the exact rendered workflow, including both recovery jobs.
    with tempfile.TemporaryDirectory(prefix='offline-publisher-') as tmp:
        t = Path(tmp); rd=t/'read'; wr=t/'write'; ws=t/'checkout'; frozen=FROZEN
        for d in (rd, wr):
            (d/'home').mkdir(parents=True)
        if base is None:
            assets=wr/'assets'; assets.mkdir()
            for n in (p.ZIP, p.ENTRY): (assets/n).write_bytes(('toy '+n).encode())
            source=publisher(p.filesha(assets/p.ZIP), p.filesha(assets/p.ENTRY), '0'*64)
        else:
            base=base.resolve(); source=p.regular(OUTPUT).read_bytes()
            with p.baseline(base) as z: _, pin=p.inputs(z, frozen)
            p.require(source==publisher(pin,p.filesha(frozen/p.ENTRY),p.filesha(frozen/p.DELTA)), 'publisher drift')
            # Read job checks out the real reviewed tree; all outputs are in fresh RUNNER_TEMP.
            ws=p.HERE.parent
        doc=yaml.load(source, Loader=yaml.BaseLoader); env=doc['env']
        def cmd(script,context,cwd,case):
            fix=shlex.quote(str(p.HERE/'release-checks/publisher_fixture.py')); py=shlex.quote(sys.executable);prefix='\n'.join(f'{name}() {{ {py} -IB {fix} {name} "$@"; }}' for name in ('curl','gh'))+'\n'
            e=dict(env,PATH='/usr/bin:/bin',HOME=str(context/'home'),TMPDIR=str(context),GH_TOKEN='fixture-only',PACKAGE_NO_NETWORK='1',CASE=case,LOCAL_BASE=str(base),LOCAL_INPUTS=str(frozen),GITHUB_REPOSITORY='YukinoStuki2/VRchat_Agent',GITHUB_SHA='c'*40,GITHUB_RUN_ID='88',GITHUB_RUN_ATTEMPT='1',GITHUB_REF='refs/tags/'+env['TAG'],RUNNER_TEMP=str(context))
            return subprocess.run(['/bin/bash','-c',prefix+script],cwd=cwd,env=e,text=True,capture_output=True,timeout=240)
        if base is not None:
            for context, job, cwd in [(rd,'verify',ws), (wr,'release',wr)]:
                script=next(s['run'] for s in doc['jobs'][job]['steps'] if 'run' in s)
                r=cmd(script, context, cwd, 'recovery'); p.require(r.returncode==0, r.stderr)
                print('PASS',job,'recovered pinned assets',flush=True)
            for n in (p.ZIP,p.ENTRY):
                p.require(p.filesha(rd/'assets'/n)==p.filesha(wr/'assets'/n),'different recovered assets')
        script=doc['jobs']['release']['steps'][-1]['run']; drafted=['draft','upload:'+p.ZIP,'upload:'+p.ENTRY]
        for case,writes in [('ok',drafted+['publish']),('wrong-sha',[]),('missing-step',[]),('tag-moved',[]),('conflict',[]),('extra-asset',drafted),('corrupt',drafted),('lost-green',drafted)]:
            for d in [wr/'fake-draft',wr/'readback']:
                if d.exists():shutil.rmtree(d)
            (wr/'calls').write_text('');(wr/'fake-draft').mkdir();r=cmd(script,wr,wr,case);actual=(wr/'calls').read_text().splitlines();p.require((r.returncode==0)==(case=='ok') and actual==writes,f'{case}: rc={r.returncode}, simulated={actual}, err={r.stderr[-450:]}');print('PASS simulated',case,actual,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('base', type=Path, nargs='?', help='after render: include real frozen asset recovery')
    args=ap.parse_args(); guard(); rehearse(args.base)
