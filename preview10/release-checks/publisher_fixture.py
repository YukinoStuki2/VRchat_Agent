"""No network/client imports. Emulate only the publisher's exact requests, in scratch."""
import json, os, shutil, sys
from pathlib import Path
E=os.environ; tmp=Path(E['RUNNER_TEMP']); calls=tmp/'calls'; dest=tmp/'fake-draft'
repo='repos/'+E['GITHUB_REPOSITORY'];api=repo+'/actions';rel=repo+'/releases';sha=E['GITHUB_SHA'];branch=E['BRANCH'];tag=E['TAG'];names=[E['ZIP'],'vpm-entry.json']; case=E['CASE']
wire_free=E['PACKAGE_NO_NETWORK']=='1'
assert wire_free and E['GH_TOKEN']=='fixture-only'
tool,*a=sys.argv[1:]
def ret(obj): print(json.dumps(obj));raise SystemExit(0)
def record(s):
    with calls.open('a') as f:print(s,file=f)
if tool=='curl':
    for n in names:
        if a==['-q','-fsS','--proto','=https','-H','Authorization: Bearer '+E['GH_TOKEN'],'-H','Content-Type: application/octet-stream','--data-binary','@'+str(tmp/'assets'/n),f'https://uploads.github.com/{rel}/701/assets?name={n}']:
            os.link(tmp/'assets'/n,dest/n);record('upload:'+n);sys.exit(0)
    if a[:7]==['-q','-fsSL','--retry','2','--proto','=https','--proto-redir'] and len(a)==11 and a[7]=='=https' and a[9]=='-o':
        raw='https://raw.githubusercontent.com/'+E['GITHUB_REPOSITORY']+'/'+sha+'/preview10/package-inputs/'
        src={E['BASE_URL']:Path(E['LOCAL_BASE']),raw+'preview.9-to-.10.zst':Path(E['LOCAL_INPUTS'])/'preview.9-to-.10.zst',raw+'vpm-entry.json':Path(E['LOCAL_INPUTS'])/'vpm-entry.json'}[a[8]]
        os.link(src,a[10]);sys.exit(0)
if tool=='gh' and a[0]=='api':
    after='draft' in calls.read_text().splitlines()
    if a==['api',api+'/runs/88']:ret(dict(id=88,head_sha=sha,run_attempt=1,event='push',path='.github/workflows/preview10-publish.yml',created_at='2026-08-01T00:00:10Z'))
    if a==['api','--paginate','-X','GET',api+'/runs','-f','head_sha='+sha,'-f','branch='+branch,'-f','event=push','-F','per_page=100']:
        ret(dict(workflow_runs=[dict(name='Preview 10 Windows SSH auth options',head_sha='d'*40 if case=='wrong-sha' else sha,head_branch=branch,event='push',status='completed',conclusion='success',id=7,run_attempt=1,updated_at='2026-08-01T00:00:09Z',path='.github/workflows/preview10-windows.yml')]))
    if a==['api',api+'/runs/7/attempts/1/jobs?per_page=100']:
        jobs=[]
        for n,v in json.loads(E['CI_JOBS']).items():
            steps=[dict(name=s,status='completed',conclusion='success') for s in v['steps']];jobs.append(dict(name=n,labels=[v['label']],head_sha=sha,run_id=7,run_attempt=1,completed_at='2026-08-01T00:00:08Z',status='completed',conclusion='success',steps=steps))
        if case=='missing-step' or (case=='lost-green' and after): jobs[0]['steps'].pop()
        ret(dict(total_count=len(jobs),jobs=jobs))
    for ref in ('heads/'+branch,'tags/'+tag):
        if a==['api',repo+'/git/ref/'+ref]:ret(dict(ref='refs/'+ref,object=dict(type='commit',sha='d'*40 if case=='tag-moved' and ref.startswith('tags/') else sha)))
    if a==['api','--paginate',rel+'?per_page=100']:ret([dict(tag_name=tag,id=701,draft=True,prerelease=True)] if after or case=='conflict' else [])
    if a[:4]==['api','-X','POST',rel]:
        assert a[4:10]==['-f','tag_name='+tag,'-f','target_commitish='+sha,'-f','name=VRChat Agent preview.10'] and a[10]=='-f' and a[11].startswith('body=') and a[12:]==['-F','draft=true','-F','prerelease=true','-f','make_latest=false'];record('draft');ret(dict(id=701,tag_name=tag,draft=True,prerelease=True))
    if a==['api','--paginate',rel+'/701/assets?per_page=100']:ret([dict(id=30+i,name=n,state='uploaded') for i,n in enumerate(names+(['unexpected'] if case=='extra-asset' else []))])
    for i,n in enumerate(names):
        if a==['api','-H','Accept: application/octet-stream',rel+'/assets/'+str(30+i)]:
            if case=='corrupt' and n==names[1]:sys.stdout.buffer.write(b'corrupt')
            else:
                with (dest/n).open('rb') as f:shutil.copyfileobj(f,sys.stdout.buffer)
            sys.exit(0)
    if a==['api','-X','PATCH',rel+'/701','-F','draft=false','-F','prerelease=true','-f','make_latest=false']:record('publish');ret(dict(id=701,tag_name=tag,draft=False,prerelease=True))
raise SystemExit('unexpected offline fixture invocation: '+tool)
