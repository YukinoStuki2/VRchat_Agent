using System;
using System.Linq;
using System.IO;
using System.Net.WebSockets;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using UnityEditor.PackageManager;
using Yukino.VRChatAgent;
using Client=MCPForUnity.Editor.Services.Transport.Transports.CandidateOwnedWebSocketTransportClient;
partial class Probe {
 static readonly BindingFlags hidden=BindingFlags.Instance|BindingFlags.NonPublic;
 static void Check(bool ok,string why){if(!ok)throw new Exception(why);}
 static async Task Invoke(object obj,string name,params object[] args)=>await (Task)obj.GetType().GetMethod(name,hidden).Invoke(obj,args);
 static void Set(object obj,string name,object value)=>obj.GetType().GetField(name,hidden).SetValue(obj,value);
 static string Stage(Client client)=>(string)typeof(Client).GetProperty("LastConfirmedStage")?.GetValue(client);
 static string Screen(){Ui.Frame(null,null);typeof(CandidateWindow).GetMethod("OnGUI",hidden).Invoke(new CandidateWindow(),null);return string.Join("\n",Ui.Rows.Select(r=>r.Text+" "+r.Value));}
 static readonly BindingFlags shared=BindingFlags.Static|BindingFlags.NonPublic;
 static void Put(string field,object value)=>typeof(CandidateSession).GetField(field,shared).SetValue(null,value);
 static async Task<Client> StreamClient(bool registered){
   var uri=new Uri("wss://127.0.0.1:18404/hub/plugin");var client=new Client(uri,"CANARY",new byte[32],(c,o)=>null);
   var bytes=new MemoryStream();var ws=WebSocket.CreateFromStream(bytes,false,null,TimeSpan.Zero);
   Set(client,"_socket",ws);Set(client,"_endpointUri",uri);Set(client,"_isConnected",true);
   await Invoke(client,"SendRegisterAsync",CancellationToken.None);
   if(registered) await Invoke(client,"HandleMessageAsync","{\"type\":\"registered\",\"session_id\":\"CANARY-session\"}",CancellationToken.None);
   Put("ownedClient",client);Put("ownedEndpoint",uri);Put("ownedRevoked",false);return client;
 }
 static async Task OwnerControl(string kind,string python){
   // Test the real exact-ready check after, not instead of, a validated binding.
   using var owner=new EditorOwnerProcess(); int connected=0;
   bool started=await owner.StartAsync(python,Path.GetFullPath("Runtime~/launcher/editor_owner.py"),"fixture-project",
     (uri,b,p)=>{connected++;return Task.FromResult(true);},()=>Task.CompletedTask);
   Check(connected==1,"positive binding control missing");Check(started==(kind=="exact-ready")&&owner.Ready==started,"ready shape relaxed");
   await owner.StopAsync();Check(owner.CleanupComplete&&!owner.Ready,"original clean receipt rejected");
 }
 static async Task MainCase(string kind,string python){
   PackageInfo.TestRoot=Environment.CurrentDirectory;
   if(kind.StartsWith("R1-",StringComparison.Ordinal)){await CodexCase(kind,python);return;}
   if(kind.StartsWith("B",StringComparison.Ordinal)){await RepairCase(kind,python);return;}
   if(kind=="owner-probe"){
      File.WriteAllText(Path.GetFullPath("Runtime~/launcher/direct_python.py"),"print('{}')");
      Check(!await CandidateSession.StartLocalOwnerAsync(python),"malformed probe launched owner");
      string text=Screen();Check(CandidateSession.CanStartLocalOwner&&text.Contains("PYTHON_PROBE_INVALID")&&!text.Contains("OWNER_STARTED"),"pre-owner probe failure erased by clean disposal");return;
   }
   if(kind=="stale-callback"){
     string mode=Path.GetFullPath("Runtime~/launcher/case");File.WriteAllText(mode,"clean-reset");
     Task<bool> oldStart=CandidateSession.StartLocalOwnerAsync(python);
     var field=typeof(CandidateSession).GetField("localOwner",shared);
     var old=(EditorOwnerProcess)field.GetValue(null);
     var close=(Action<bool>)typeof(EditorOwnerProcess).GetField("Closing",hidden).GetValue(old);
     Check(!await oldStart.WaitAsync(TimeSpan.FromSeconds(8))&&CandidateSession.CanStartLocalOwner,"old run not released");
     File.WriteAllText(mode,"held-terminal");var next=CandidateSession.StartLocalOwnerAsync(python);
     try{
       var current=(EditorOwnerProcess)field.GetValue(null);Check(current!=null&&!ReferenceEquals(current,old),"new owner not active");
       close(true);Check(CandidateSession.CanStopLocalOwner&&!Screen().Contains("SSH_HOSTKEY_FAILED"),"stale owner changed current run");
     }finally{File.WriteAllText(Path.GetFullPath("Runtime~/launcher/release"),"ok");}
     Check(!await next.WaitAsync(TimeSpan.FromSeconds(8)) && Screen().Contains("AGENT_STATUS_OK") && Screen().Contains("STATUS_INVALID"),"new run diagnostics lost");return;
   }
   if(kind=="exact-ready"||kind=="extra-ready"){await OwnerControl(kind,python);return;}
   if(kind=="secondary-close"||kind=="locked-registered"||kind=="handoff-good"){
     // A full window/session teardown with actual register and peer-close handlers;
     // start the owner at its injectable connect boundary, without dialing anything.
     var owner=new EditorOwnerProcess();Put("localOwner",owner);Client client=null;
     bool ok=await owner.StartAsync(python,Path.GetFullPath("Runtime~/launcher/editor_owner.py"),"fixture-project",
          async (u,b,p)=>{client=await StreamClient(kind!="secondary-close");return true;},CandidateSession.StopOwnedAsync);
     Check(ok,"fixture exact-ready control missing");
     // Owner ready is a separate positive local fact; a failed-start owner that
     // hasn't confirmed readiness is exercised below by the real admission path.
     await Invoke(client,"HandleSocketClosureAsync","CANARY-peer-close");
     await CandidateSession.StopLocalOwnerAsync();string ui=Screen();
     Check(!ui.Contains("CANARY")&&!ui.Contains("owned_wss_receive_closed"),"secondary close displayed as primary");
     if(kind=="handoff-good") Check(ui.Contains("HANDOFF_OFFERED")&&ui.Contains("HANDOFF_FAILED"),"monitor terminal cause lost");
     else Check(ui.Contains("OWNER_READY")&&ui.Contains("未知（未观察到）"),"close-only invented first cause or lost local owner-ready");
     Check(CandidateSession.CanStartLocalOwner==(kind!="locked-registered"),"locked owner changed");return;
   }
   if(kind=="pending-lock"){
     using var owner=new EditorOwnerProcess();Put("localOwner",owner);
     var client=await StreamClient(false);
     // Terminal without ready: owner validated its bundle, but connect callback
     // only wrote the register frame and observed closure, not server admission.
     bool ok=await owner.StartAsync(python,Path.GetFullPath("Runtime~/launcher/editor_owner.py"),"fixture-project",
       async (u,b,p)=>{await Invoke(client,"HandleSocketClosureAsync","CANARY");return false;},CandidateSession.StopOwnedAsync);
     Check(!ok&&!owner.CleanupComplete,"fixture lockout missing");await CandidateSession.StopLocalOwnerAsync();string ui=Screen();
     Check(ui.Contains("REGISTER_WRITTEN")&&!ui.Contains("REGISTERED")&&ui.Contains("未知（未观察到）"),"unconfirmed cleanup erased local register stage or invented a cause");return;
   }
   if(kind=="transport-register"){
     var uri=new Uri("wss://127.0.0.1:18404/hub/plugin");
     using var client=new Client(uri,"CANARY",new byte[32],(c,o)=>null);
     using var bytes=new MemoryStream();using var ws=WebSocket.CreateFromStream(bytes,false,null,TimeSpan.Zero);
     Set(client,"_socket",ws);Set(client,"_endpointUri",uri);
     await Invoke(client,"SendRegisterAsync",CancellationToken.None);
     Check(bytes.Length>0,"register frame not actually written");
     Check(Stage(client)=="REGISTER_WRITTEN","local register write not distinguished from peer registration");
     await Invoke(client,"HandleMessageAsync","{\"type\":\"registered\",\"session_id\":\"CANARY-secret-session\"}",CancellationToken.None);
     Check(client.State.SessionId=="CANARY-secret-session","registered control not reached");
     await client.StopAsync();Check(Stage(client)=="REGISTERED","registered observation lost at stop");return;
   }
   Check(!await CandidateSession.StartLocalOwnerAsync(python),"failed start marked ready");
   await CandidateSession.StopLocalOwnerAsync();string screen=Screen();
   Check(!screen.Contains("CANARY"),"unsafe diagnostic displayed");
   Check(!CandidateSession.LocalOwnerReady,"receipt became readiness");
   bool clean=kind=="unknown"||kind=="legacy"||kind=="typed"||kind=="clean-reset"||kind=="enriched-ready"||kind=="tcp-denied";
   Check(CandidateSession.CanStartLocalOwner==clean,"retry latch changed");
   switch(kind){
    case "terminal": case "status-invalid": case "clean-reset":
     Check(screen.Contains(kind=="status-invalid"?"AGENT_STATUS_OK":"SSH_SPAWNED"),"terminal last stage lost after stop");
     Check(screen.Contains(kind=="status-invalid"?"STATUS_INVALID":"SSH_HOSTKEY_FAILED")&&!screen.Contains("BINDING_FAILED"),"first error overwritten by coarse result");
     if(kind=="clean-reset"){
       Check(!await CandidateSession.StartLocalOwnerAsync("/CANARY-missing"),"missing runtime started");
       screen=Screen();Check(!screen.Contains("SSH_")&&!screen.Contains("CANARY")&&screen.Contains("OWNER_PATH_INVALID"),"new rejected run inherited old observations");
     }else Check(screen.Contains("PROBE_SESSION_UNCONFIRMED"),"specific cleanup uncertainty missing");break;
    case "absent":Check(screen.Contains("OWNER_STARTED")&&screen.Contains("未知")&&screen.Contains("NO_TERMINAL_RECEIPT"),"missing receipt pretended to know remote progress/cause");break;
    case "project-not-connected":Check(screen.Contains("FORWARD_CONFIRMED")&&screen.Contains("PROJECT_NOT_CONNECTED")&&!screen.Contains("BINDING_FAILED"),"producer enum drift");break;
    case "nonzero-exit":Check(screen.Contains("OWNER_EXIT_UNCONFIRMED")&&screen.Contains("SSH_HOSTKEY_FAILED"),"diagnostics overrode nonzero exit");break;
    case "legacy":Check(screen.Contains("SSH_AUTH_FAILED"),"legacy failure_code lost");break;
    case "typed": case "unknown":case "enriched-ready":Check(screen.Contains("OWNER_STARTED")&&screen.Contains("未知")&&!screen.Contains("HANDOFF_OFFERED")&&!screen.Contains("SSH_"),"nonterminal or untrusted field displayed");break;
    case "tcp-denied":Check(screen.Contains("OWNER_BINDING_VALIDATED")&&screen.Contains("owned_wss_tcp_failed"),"local transport cause/stage lost when owner had no diagnostics");break;
    default:throw new Exception("unknown case");
   }
   Check(screen.Contains("最后确认阶段")&&screen.Contains("首个实质错误")&&screen.Contains("清理结果"),"three separate UI facts missing");
 }
 // Like an Editor turn, only one captured continuation runs at a time.
 sealed class EditorPump:SynchronizationContext {
   readonly System.Collections.Concurrent.BlockingCollection<Action> queue=new();
   public override void Post(SendOrPostCallback cb,object state)=>queue.Add(()=>cb(state));
   public void Join(Task task){while(!task.IsCompleted){if(queue.TryTake(out Action work,50))work();}task.GetAwaiter().GetResult();}
 }
 static int Main(string[] args){try{var pump=new EditorPump();SynchronizationContext.SetSynchronizationContext(pump);pump.Join(MainCase(args[0],args[1]));Console.WriteLine("PASS "+args[0]);return 0;}catch(Exception ex){Console.Error.WriteLine("FAIL "+args[0]+": "+ex.Message);return 1;}}
}
