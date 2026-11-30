"""Offline timing characterization, no Editor, networking or real children.
Reads the launcher and observer from the frozen archive, not a checkout.
A scripted status response models CandidateSession.DispatchOwned after local revoke.
FastMCP, socket I/O, child processes, remote handoff and control pipes are doubles.
Normal Stop in both cases; only the simulated remote cleanup latency changes.
"""
import asyncio, contextlib, hashlib, json, os, socket, sys, threading, time, types, zipfile
from pathlib import Path
from types import SimpleNamespace as N
D=Path(__file__).resolve().parent.parent
pkg=Path(sys.argv[1]); assert __debug__
with pkg.open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest()==json.loads((D/'vpm-entry.json').read_bytes())['zipSHA256']
z=zipfile.ZipFile(pkg)
def mod(n,**props):
    m=types.ModuleType(n);m.__dict__.update(props);sys.modules[n]=m;return m
def load(n,k):
    m=mod(n,__file__=str(pkg)+'!/'+k);exec(compile(z.read(k),k,'exec'),m.__dict__);return m
mod('launcher',__path__=[]);mod('launcher.cli',Parser=None)
load('launcher.direct_python','Runtime~/launcher/direct_python.py')
c=load('launcher.candidate_launch','Runtime~/launcher/candidate_launch.py');o=load('launcher.owned_run','Runtime~/launcher/owned_run.py');e=load('launcher.editor_owner','Runtime~/launcher/editor_owner.py');p=load('owned_probe','Runtime~/runtime/owned_probe.py')
class FakeSocket(contextlib.AbstractContextManager):
    def bind(self,*a):pass
    def getsockname(self):return ('127.0.0.1',24680)
    def __exit__(self,*a):pass
    def setsockopt(self,*a):pass
c.socket=e.socket=N(socket=FakeSocket,SOL_SOCKET=0,SO_EXCLUSIVEADDRUSE=0)
c.ProjectLease=lambda _:N(close=lambda:None);c.make_owner=lambda _:N(alive=lambda:True,spawn=lambda *a:N(poll=lambda:None,pid=12345),close=lambda:True)
c.direct_python.environment_hint=lambda:{};c.build_commands=lambda _: (['fixture'],None)
cert=b'fixture';pin=hashlib.sha256(cert).hexdigest()
p.ssl=N(SSLContext=lambda _:N(load_verify_locations=lambda **_:None),PROTOCOL_TLS_CLIENT=0,TLSVersion=N(TLSv1_2=0))
async def noio(*a,**kw):
    async def done():pass
    return None,N(get_extra_info=lambda _:N(getpeercert=lambda **_:cert),close=lambda:None,wait_closed=done)
class AsyncFacade:
    open_connection=staticmethod(noio)
    def __getattr__(self,name):return getattr(asyncio,name)
p.asyncio=AsyncFacade();mod('httpx',Timeout=lambda _:0,AsyncClient=lambda **kw:N(**kw));mod('fastmcp.server');mod('fastmcp.client');mod('fastmcp.exceptions',ToolError=ValueError)
mod('fastmcp.client.transports',StreamableHttpTransport=lambda url,headers,httpx_client_factory:httpx_client_factory());mod('launcher.codex_local',serve=None)
async def trial(delay, refusal_first=False, peer_loss=False):
    revoked=threading.Event();ready=threading.Event();denied=[];terminal=[]; cleanup=[]
    args=N(parent_pid=os.getppid(),project='fixture',client=['hermes'],hermes_host='unused',hermes_user=None,hermes_port=None,hermes_forward_port=24681)
    class Client:
        def __init__(self,trans,**kw):self.hook=trans.event_hooks['response'][0]
        async def __aenter__(self):
            await self.hook(N(request=N(method='POST'),is_success=True,headers={'mcp-session-id':'fixture'}));return self
        async def __aexit__(self,*a):
            await self.hook(N(request=N(method='DELETE',headers={'mcp-session-id':'fixture'}),status_code=200))
        async def call_tool(self,name,arguments):
            assert name=='agent_status' and not arguments
            if revoked.is_set():
                denied.append(True)
                ident='owned_connection_required' if peer_loss else 'owned_local_stop'
                return N(data={'success':False,'error':ident,'code':ident})
            return N(data={'success':True,'data':{'read_only':True}})
    mod('fastmcp',Client=Client)
    def create(raw,clients,enable_reload):
        owner=N(project=raw['project'],port=raw['local_port'],tls=N(certificate=cert,pin=pin),identity=N(clients=clients,expires_at=time.time()+300,credentials={x:N(token='fixture') for x in ('probe','unity')}))
        return o.OwnedRun(raw,owner,c.RuntimeBinding({'VRCHAT_AGENT_FIXTURE':'fixture'},threading.Event()))
    o.create_owned_run=create
    async def control(stop,timeout=None):
        if timeout==5:return b'start\n'
        while not ready.is_set():await asyncio.sleep(.001)
        revoked.set()
        if refusal_first:
            while not denied:await asyncio.sleep(.002)
        if peer_loss:return b''
        return b'stop\n'
    e.read_control=control
    def emit(row):
        if row['kind']=='ready':ready.set()
        if row['kind']=='stopped':terminal.append(row)
    e.emit=emit
    async def deliver(remote,owner,stop,offered):
        offered.set()
        while not stop.is_set():await asyncio.sleep(.002)
        await asyncio.sleep(delay);cleanup.append(True)
        return {'remote_cleanup_confirmed':True,'process_cleanup_complete':True,'code':'STOPPED'}
    mod('launcher.hermes_delivery',deliver=deliver)
    code=await asyncio.wait_for(e.run(args),5)
    assert len(terminal)==1 and ready.is_set() and revoked.is_set() and cleanup
    r=terminal[0];ret={k:r[k] for k in ('phase','code','process_cleanup_complete','probe_cleanup_complete','probe_session_cleanup_confirmed','handoff_cleanup_confirmed')}
    return dict(delay_ms=round(delay*1000),status_refused=len(denied),owner_exit=code,**ret)
if __name__=='__main__':
    results=[asyncio.run(trial(*case)) for case in [(0,),(.60,),(.60,True),(.60,True,True)]]
    print(json.dumps(results,indent=2)); assert [r['phase'] for r in results]==['stopped']*3+['error'] and results[-1]['code']=='BINDING_FAILED' and [r['owner_exit'] for r in results]==[0,0,0,1] and [r['status_refused'] for r in results[2:]]==[1,1] and all(all(v for k,v in r.items() if 'cleanup' in k) for r in results)
