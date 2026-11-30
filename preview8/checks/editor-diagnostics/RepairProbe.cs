using System;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;
using Yukino.VRChatAgent;

partial class Probe {
 static string Fact(string name) => Ui.Rows.Single(r=>r.Text==name).Value;
 static async Task CodexCase(string kind,string python){
   var owner=new EditorOwnerProcess(); Put("localOwner",owner);
   string exe=Path.GetFullPath("fixture-only.exe"); File.WriteAllBytes(exe,Array.Empty<byte>());
   int binds=0;
   bool started=await owner.StartAsync(python,Path.GetFullPath("Runtime~/launcher/editor_owner.py"),"fixture-project",
      async (uri,b,p)=>{binds++;await StreamClient(true);return true;},CandidateSession.StopOwnedAsync,
      false,true,null,exe,Environment.CurrentDirectory);
   Check(started&&binds==1,"missing exact Codex ready");
   await CandidateSession.StopLocalOwnerAsync();
   bool clean=kind=="R1-exit0";
   string first=kind=="R1-exit17"?"CODEX_EXIT_FAILED":kind=="R1-prior"?"STATUS_INVALID":null;
   string ui=Screen(), shown=Fact("首个实质错误");
   Check(!ui.Contains("CANARY")&&!CandidateSession.LocalOwnerReady,"redaction or revocation failed");
   Check(CandidateSession.CanStartLocalOwner==clean && Fact("清理结果")==
      (clean?"已确认":"未确认：STOP_PHASE_UNCONFIRMED"),"wrong cleanup lock");
   Check(Fact("最后确认阶段（Editor 本地）")=="OWNER_READY" && Fact("最后确认阶段（Owner 回执）")=="AGENT_STATUS_OK","lost positive stages");
   Check(shown==(first??"未知（未观察到）"),"expected "+(first??"unknown")+", saw "+shown);
   var field=JObject.Parse(File.ReadAllText("Runtime~/launcher/receipt"))["first_error"];
   Check(first==null?field==null:field?.Type==JTokenType.String && (string)field==first,"incorrect producer first_error");
 }
 static async Task RepairCase(string kind,string python){
   var owner=new EditorOwnerProcess(); Put("localOwner",owner);
   var remote=kind=="B1-handoff"||kind.StartsWith("B2-")||kind.StartsWith("B6-");
   var settings=remote?new JObject{["host"]="fixture.invalid",["port"]=22,["remote_port"]=20481,["user"]=""}:null;
   int binds=0;
   bool started=await owner.StartAsync(python,Path.GetFullPath("Runtime~/launcher/editor_owner.py"),"fixture-project",
      async (uri,b,p)=>{
         binds++;
         if(kind.StartsWith("B3-")){
            Check(Environment.GetEnvironmentVariable("REPAIR_SECCOMP")=="1","requires isolated runner");
            return await CandidateSession.ConnectOwnedAsync(uri,b,p);
         }
         await StreamClient(true);
         if(kind=="B5-cancel") _ = owner.StopAsync(); // release the peer; do not await our own start
         return true;
      },CandidateSession.StopOwnedAsync,remote,false,settings);
   if(kind=="B1-legacy"||kind=="B1-version-only"||kind.StartsWith("B1-unmarked-")){
      Check(!started&&binds==0,"terminal receipt admitted");await CandidateSession.StopLocalOwnerAsync();
      string text=Screen(), reason=Fact("首个实质错误");
      Check(!text.Contains("CANARY")&&!CandidateSession.CanStartLocalOwner&&!CandidateSession.LocalOwnerReady,"retry or redaction changed");
      Check(reason==(kind=="B1-legacy"?"RUNTIME_DEPENDENCY":"未知（未观察到）"),"bad schema fallback: "+reason);return;
   }
   if(kind.StartsWith("B5-")){
      Check(!started&&!owner.Ready&&binds==(kind=="B5-binding"?0:1),"malformed or stopped frame admitted");
      await CandidateSession.StopLocalOwnerAsync();string text=Screen(), reason=Fact("首个实质错误");
      Check(CandidateSession.CanStartLocalOwner&&!CandidateSession.LocalOwnerReady&&Fact("清理结果")=="已确认"&&!text.Contains("CANARY"),"failed cleanup/revocation/redaction");
      if(kind=="B5-dual"){
         Check(reason.Contains("先后未定")&&text.Contains("OWNER_READY_INVALID")&&text.Contains("PROCESS_EXITED"),"protocol refusal hid another source: "+reason);return;
      }
      string expected=kind=="B5-binding"?"OWNER_BINDING_INVALID":(kind=="B5-ready"||kind=="B5-json")?"OWNER_READY_INVALID":"未知（未观察到）";
      Check(reason==expected,"expected "+expected+", saw "+reason);return;
   }
   if(kind.StartsWith("B3-")){
      Check(!started&&binds==1,"failed WSS admitted");await CandidateSession.StopLocalOwnerAsync();
      string text=Screen(), reason=Fact("首个实质错误");
      Check(!text.Contains("CANARY")&&text.Contains("owned_wss_tcp_failed")&&!CandidateSession.CanStartLocalOwner&&!CandidateSession.LocalOwnerReady,"did not exercise locked failed WSS");
      if(kind=="B3-owner") Check(text.Contains("PROCESS_EXITED")&&reason.Contains("先后未定")&&text.Contains("本地 WSS")&&text.Contains("Owner 错误"),"lost source or invented order: "+reason);
      else Check(reason=="owned_wss_tcp_failed","coarse binding result hid specific WSS failure");return;
   }
   if(kind.StartsWith("B2-")||kind.StartsWith("B6-")){
      Check(!started&&binds==0,"terminal receipt granted admission");await CandidateSession.StopLocalOwnerAsync();
      string text=Screen(), reason=Fact("首个实质错误");
      string expected=kind=="B2-ssh-first"?"SSH_HOSTKEY_FAILED":kind=="B2-probe-first"?"STATUS_INVALID":kind=="B6-dns"?"SSH_DNS_FAILED":"SSH_REFUSED";
      Check(!CandidateSession.CanStartLocalOwner&&!CandidateSession.LocalOwnerReady&&text.Contains("SSH_SPAWNED")&&!text.Contains("CANARY"),"cleanup lock, stage or redaction changed");
      Check(reason==expected,"expected "+expected+", saw "+reason);return;
   }
   Check(started&&owner.Ready&&binds==1&&Screen().Contains("OWNER_READY"),"did not reach exact ready");
   await CandidateSession.StopLocalOwnerAsync();
   string ui=Screen();Check(!ui.Contains("CANARY")&&!CandidateSession.LocalOwnerReady,"unsafe display or readiness");
   string first=Fact("首个实质错误"), cleanup=Fact("清理结果");
   if(kind.StartsWith("B1")){
      Check(!CandidateSession.CanStartLocalOwner&&cleanup.Contains(remote?"HANDOFF_CLEANUP_UNCONFIRMED":"PROBE_SESSION_UNCONFIRMED"),"lost cleanup lock: "+cleanup);
      Check(first=="未知（未观察到）","cleanup became primary: "+first);return;
   }
   Check(kind=="B4-stop"&&CandidateSession.CanStartLocalOwner&&first=="未知（未观察到）"&&cleanup=="已确认","bad clean-stop control");
   Check(ui.Contains("OWNER_READY")&&ui.Contains("AGENT_STATUS_OK"),"completed run lost positive stage");
 }
}
