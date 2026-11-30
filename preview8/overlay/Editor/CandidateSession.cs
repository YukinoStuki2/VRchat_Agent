using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using MCPForUnity.Editor.Helpers;
using MCPForUnity.Editor.Services;
using MCPForUnity.Editor.Services.Transport;
using WebSocketTransportClient = MCPForUnity.Editor.Services.Transport.Transports.CandidateOwnedWebSocketTransportClient;
using MCPForUnity.Editor.Tools;
using Newtonsoft.Json.Linq;
using UnityEditor;
using UnityEngine;

namespace Yukino.VRChatAgent
{
    [InitializeOnLoad]
    internal static class CandidateSession
    {
        // Explicit local trust premise, not a claim to attest executed code.
        internal static readonly ProjectPluginTrust Plugins = new ProjectPluginTrust(
            PluginContext, () => {
                inventory=null;
                Gate?.StopAll("工程插件信任已失效；重新本地核对，不回退作用");
#if UNITY_EDITOR
                VisualCaptureSession.Stop("工程插件信任已撤销；视觉图片不外发");
                ScriptCandidateSession.Stop("工程插件信任已撤销；单文件授权不恢复");
#endif
            });
        // CLR load notifications only mark a version: the loader thread must never call Unity.
        static long assemblyEpoch;
        static TrustInventory inventory;
        sealed class TrustInventory
        {
            internal string Root,Project,Connection,Unity,Assemblies,Fingerprint;
            internal long Epoch;
            internal bool Rescan;
            internal System.Collections.Generic.KeyValuePair<System.Reflection.Assembly,string>[] dynamicRows;
            static string Identity(System.Reflection.Assembly a)=>a.FullName+"|"+a.ManifestModule.ModuleVersionId.ToString("D");
            internal byte[] Manifest,Lock;
            readonly byte[] buffer=new byte[16384];
            // No timestamp/length-only cache: package files can be replaced outside Unity.
            // Compare exact bytes at each ticket; close immediately, so consent never locks
            // the operator's manifests between checks. Missing/uncertain evidence denies.
            internal bool FileMatches(string name,ref byte[] baseline)
            {
                string dir=Path.Combine(Root,"Packages"),path=Path.Combine(dir,name);
                if(((File.GetAttributes(dir)|File.GetAttributes(path))&FileAttributes.ReparsePoint)!=0)return false;
                using(var f=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.Read))
                {
                    long len=f.Length;
                    if(len>1048576 || (baseline!=null && baseline.Length!=len))return false;
                    bool first=baseline==null;
                    if(first)baseline=new byte[(int)len];
                    for(int offset=0;offset<len;)
                    {
                        int n=f.Read(buffer,0,Math.Min(buffer.Length,(int)len-offset));
                        if(n==0)return false;
                        if(first)Buffer.BlockCopy(buffer,0,baseline,offset,n);
                        else if(!buffer.AsSpan(0,n).SequenceEqual(baseline.AsSpan(offset,n)))return false;
                        offset+=n;
                    }
                    return f.ReadByte()==-1;
                }
            }
            internal bool DynamicUnchanged()=>dynamicRows!=null && dynamicRows.All(row=>row.Value==Identity(row.Key));
            internal string ScanAssemblies()
            {
                var all=AppDomain.CurrentDomain.GetAssemblies();
                if(all.Length>4096)throw new IOException("assembly_budget");
                // Dynamic/collectible inventories may change without a new assembly load.
                var collectible=typeof(System.Reflection.Assembly).GetProperty("IsCollectible");
                Rescan=collectible==null ? all.Any(a=>a.IsDynamic) : all.Any(a=>(bool)collectible.GetValue(a));
                dynamicRows=Rescan?null:all.Where(a=>a.IsDynamic).Select(a=>new System.Collections.Generic.KeyValuePair<System.Reflection.Assembly,string>(a,Identity(a))).ToArray();
                var rows=all.Select(Identity).OrderBy(x=>x,StringComparer.Ordinal);
                return ProjectPluginTrust.Digest(new Newtonsoft.Json.Linq.JArray(rows).ToString(Newtonsoft.Json.Formatting.None));
            }
        }
        static string PluginContext()
        {
            if(localStop!=null||ownedRevoked)return null;
            string connection=LiveConnection(),project=CoplayProjectIdentity.GetProjectHash();
            if(string.IsNullOrEmpty(connection)||string.IsNullOrEmpty(project))return null;
            string root=Directory.GetParent(Application.dataPath).FullName;
            long epoch=System.Threading.Interlocked.Read(ref assemblyEpoch);
            var s=inventory ?? new TrustInventory{Root=root,Project=project,Connection=connection,Unity=Application.unityVersion,Epoch=epoch};
            if(s.Epoch!=epoch || s.Root!=root || s.Project!=project || s.Connection!=connection || s.Unity!=Application.unityVersion ||
                !s.FileMatches("manifest.json",ref s.Manifest) || !s.FileMatches("packages-lock.json",ref s.Lock))return null;
            if(s.Fingerprint==null)
            {
                s.Assemblies=s.ScanAssemblies();
                using(var h=SHA256.Create())
                    s.Fingerprint=ProjectPluginTrust.Digest(new JArray(project,connection,s.Unity,s.Assemblies,
                        Convert.ToBase64String(h.ComputeHash(s.Manifest)),Convert.ToBase64String(h.ComputeHash(s.Lock))).ToString(Newtonsoft.Json.Formatting.None));
            }
            else if(s.Rescan ? s.ScanAssemblies()!=s.Assemblies : !s.DynamicUnchanged())return null;
            if(System.Threading.Interlocked.Read(ref assemblyEpoch)!=epoch)return null;
            inventory=s;return s.Fingerprint;
        }
        // No process startup, EditorPrefs writes, or persistent approval on import.
        internal static readonly CandidateGate Gate = new CandidateGate(
            () => EditorApplication.timeSinceStartup, CoplayProjectIdentity.GetProjectHash,
            LiveConnection, Evidence, NativeRead,
            target => Plugins.Evidence("asset_load_callbacks",target), ReadAsset,
            (action,target) => Plugins.Evidence(action=="get_hierarchy"?"prefab_contents_callbacks":"asset_load_callbacks",target),
            MCPForUnity.Editor.Tools.Prefabs.CandidateScopedPrefabs.Read,
            target => Plugins.Evidence("test_discovery_callbacks",target), ReadDiscovery,
            new EffectCleanupLedger(
                kind => SessionState.GetString("Yukino.VRChatAgent.EffectCleanup.v1."+kind,""),
                (kind,value) => SessionState.SetString("Yukino.VRChatAgent.EffectCleanup.v1."+kind,value)), ApprovedMemory);
        static CandidateSession()
        {
            AppDomain.CurrentDomain.AssemblyLoad += (_,__) => System.Threading.Interlocked.Increment(ref assemblyEpoch);
            EditorApplication.update += Plugins.Observe;
            EditorApplication.update += Gate.Observe;
            EditorApplication.quitting += Revoke;
            AssemblyReloadEvents.beforeAssemblyReload += () => {
#if UNITY_EDITOR
                if (CandidateReload.BeforeReload()) return;
#endif
                Revoke();
            };
            EditorApplication.playModeStateChanged += _ => Revoke();
        }
        static EditorOwnerProcess localOwner;
        static Task localStop;
        // One volatile run's display facts only. Never keep a disposed owner,
        // transport, session ID, arbitrary peer string or credential for the UI.
        static string savedStage, savedProducerStage, savedError, savedProtocolError, transportStage, transportError;
        internal static string CleanupOutcome { get; private set; } = "尚未启动";
        static void ResetDiagnostics()
        {
            savedStage = savedProducerStage = savedError = savedProtocolError = transportStage = transportError = null;
            CleanupOutcome = "本轮尚未结束";
        }
        internal static string ProducerStage => localOwner?.TerminalStage ?? savedProducerStage;
        internal static string LastStage => (localOwner?.LocalStage == "OWNER_READY" ? "OWNER_READY" : null) ??
            ownedClient?.LastConfirmedStage ?? transportStage ?? localOwner?.LocalStage ?? savedStage;
        internal static string WssError => ownedClient?.FirstStartError ?? transportError;
        internal static string LocalError => WssError ?? localOwner?.ProtocolError ?? savedProtocolError;
        internal static string OwnerError => localOwner?.FirstError ?? savedError;
        // Receipt arrival is not the time of the remote observation. Only a
        // coarse binding failure adds no more specific cause to a WSS failure.
        internal static string FirstError => LocalError != null && OwnerError != null && !(WssError != null && OwnerError == "BINDING_FAILED")
            ? "先后未定（见两项来源）" : LocalError ?? OwnerError;
        internal static bool HasLocalOwner => localOwner != null;
        internal static bool CanStartLocalOwner => localOwner == null && ownedClient == null &&
            !EditorApplication.isCompiling && !EditorApplication.isUpdating && !EditorApplication.isPlayingOrWillChangePlaymode;
        internal static bool CanStopLocalOwner => localOwner != null && localStop == null;
#if UNITY_EDITOR
        internal static EditorOwnerProcess LocalOwner => localOwner;
        internal static bool AdoptReloadOwner(EditorOwnerProcess owner)
        {
            if (localOwner != null || ownedClient != null || owner == null) return false;
            ResetDiagnostics(); localOwner = owner; localStop = null;
            LocalOwnerStatus = "核验原owner中；任务权限尚未恢复";
            return true;
        }
        internal static void ReloadStatus(string value) { LocalOwnerStatus = value; }
#endif
        internal static bool LocalOwnerReady => localOwner != null && localOwner.Ready && LiveConnection() != "";
        internal static string LocalOwnerStatus { get; private set; } = "未启动";
        internal static async Task<bool> StartLocalOwnerAsync(string python = null, bool allowHermes = false, bool allowCodex = false, JObject hermesSsh = null, string codexExecutable = null, bool enableReloadControl = false)
        {
            if (!CanStartLocalOwner) return false;
            ResetDiagnostics();
            var package = UnityEditor.PackageManager.PackageInfo.FindForAssembly(typeof(CandidateSession).Assembly);
            string entry = package == null ? "" : Path.Combine(package.resolvedPath, "Runtime~", "launcher", "editor_owner.py");
            if (python == null)
            {
                try { python = EditorOwnerProcess.ResolvePortablePython(package?.resolvedPath); }
                catch { savedError = "PORTABLE_RUNTIME_INVALID"; CleanupOutcome = "未启动，无本轮进程"; LocalOwnerStatus = "随包运行时缺失、不匹配或入口校验失败；未启动且不回退本机Python"; return false; }
            }
            if (!Path.IsPathRooted(python) || !File.Exists(python) || !File.Exists(entry))
            { savedError = "OWNER_PATH_INVALID"; CleanupOutcome = "未启动，无本轮进程"; LocalOwnerStatus = "固定运行时或Python缺失，未启动"; return false; }
            var owner = new EditorOwnerProcess(); localOwner = owner; localStop = null;
            owner.Closing += failedStart => {
                if (ReferenceEquals(localOwner, owner) && localStop == null)
                    _ = BeginLocalStop(owner, failedStart, true);
            };
            LocalOwnerStatus = "正在通过私有管道绑定；没有授予任务权限";
            bool ready;
            try { ready = await owner.StartAsync(python, entry, CoplayProjectIdentity.GetProjectHash(), ConnectOwnedAsync, StopOwnedAsync, allowHermes, allowCodex, hermesSsh, codexExecutable, codexExecutable == null ? null : Path.GetDirectoryName(Application.dataPath), enableReloadControl); }
            catch { ready = false; }
            if (!ReferenceEquals(localOwner, owner)) return false;
            if (localStop != null) { await localStop; return false; }
            if (!ready || !owner.Ready) { await BeginLocalStop(owner, true); return false; }
            LocalOwnerStatus = "本地门控已连接；客户端尚需单独绑定";
            return true;
        }
        internal static Task StopLocalOwnerAsync()
        {
            Plugins.Revoke();
#if UNITY_EDITOR
            CandidateReload.Cancel();
#endif
            if (localOwner == null) return StopOwnedAsync();
            return localStop ?? BeginLocalStop(localOwner, false);
        }
        static Task BeginLocalStop(EditorOwnerProcess owner, bool failedStart, bool notifiedByOwner = false)
        {
            // Publish the one cleanup task before invoking any cleanup callback, even
            // when all awaits complete inline (e.g. a refusal before process launch).
            var done = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
            localStop = done.Task;
            // Only an explicit local Stop of this live generation may identify the
            // refusal of a racing status poll. Owner loss/failed start is not a drain.
            localDrainSession = !failedStart && !notifiedByOwner ? LiveConnection() : "";
            ownedRevoked = true; // Close admission now; retain the channel for the owner's receipt.
            Plugins.Revoke();
            Gate.StopAll("本地停止，不回退文件");
#if UNITY_EDITOR
            MaterialCandidateSession.Gate.StopAll("本地停止，不回退文件");
#endif
            CleanupOutcome = "正在关闭，尚未确认";
            LocalOwnerStatus = "正在关闭本轮会话及进程";
            _ = CloseLocalOwnerAsync(owner, failedStart, done, notifiedByOwner);
            return done.Task;
        }
        static async Task CloseLocalOwnerAsync(EditorOwnerProcess owner, bool failedStart, TaskCompletionSource<bool> done, bool notifiedByOwner)
        {
            try
            {
                // A synchronously rejected start can notify before StartAsync has
                // returned its task. Revoke above now, join on the next Editor turn.
                if (notifiedByOwner) await Task.Yield();
                try { await owner.StopAsync(); } finally { await StopOwnedAsync(); }
                if (!ReferenceEquals(localOwner, owner)) return;
                savedStage = LastStage; savedProducerStage = ProducerStage; savedError = OwnerError;
                savedProtocolError = owner.ProtocolError;
                // Snapshot before releasing the owned objects. Retry remains
                // governed by the original receipt/exit and transport cleanup.
                CleanupOutcome = owner.CleanupComplete ? "已确认" : "未确认：" + owner.CleanupReason;
                if (owner.CleanupComplete)
                {
                    owner.Dispose(); localOwner = null; localStop = null;
                    transportStage = null; // Keep the fixed WSS error until the next manual start.
                    LocalOwnerStatus = failedStart ? "启动失败，清理已确认；可手动重试" : "已停止，清理已确认；权限不恢复";
                }
                else LocalOwnerStatus = failedStart ? "启动失败，清理未确认，禁止重连" : "清理未确认，禁止重连";
            }
            catch { if (ReferenceEquals(localOwner, owner)) { CleanupOutcome = "未确认：LOCAL_CLEANUP_FAILED"; LocalOwnerStatus = "清理失败，禁止重连"; } }
            finally { done.SetResult(!ReferenceEquals(localOwner, owner)); }
        }
        static async void Revoke()
        {
            Plugins.Revoke();
#if UNITY_EDITOR
            if (CandidateReload.Pending) { CandidateReload.Cancel(); return; }
#endif
            // Another lifecycle subscriber may already have started normal stop.
            // Do not Dispose its channel while the original owner's receipt is pending.
            if (localStop != null) { try { await localStop; } catch { } return; }
            ownedRevoked = true;
            Gate.StopAll("编辑器生命周期变化，需重新批准");
#if UNITY_EDITOR
            MaterialCandidateSession.Gate.StopAll("编辑器生命周期变化，需重新批准");
#endif
            ownedClient?.ForceStop(); // Revoke before any bounded process cleanup wait.
            localOwner?.Dispose();
            if (localOwner != null) LocalOwnerStatus = "生命周期已撤权；不自动重连或恢复批准";
            try { await StopOwnedAsync(); }
            catch { Gate.StopAll("连接清理未确认，禁止重新连接"); }
        }
        static WebSocketTransportClient ownedClient;
        static Uri ownedEndpoint;
        static string ownedSession;
        static bool ownedRevoked;
        static string localDrainSession;
        static Task ownedCleanup;
        static Task<bool> ownedStart;
        // Local bootstrap caller only; never exposed as an MCP command. Values must
        // come from the owner-launched sidecar, not a discovered port or model input.
        internal static async Task<bool> ConnectOwnedAsync(Uri endpoint, string bearer, byte[] certificatePin)
        {
            if (localStop != null || ownedClient != null || EditorApplication.isCompiling || EditorApplication.isUpdating ||
                EditorApplication.isPlayingOrWillChangePlaymode) return false;
            WebSocketTransportClient client = null;
            client = new WebSocketTransportClient(endpoint, bearer, certificatePin,
                (command, args) => DispatchOwned(client, command, args));
            ownedClient = client; ownedEndpoint = endpoint; ownedRevoked = false; ownedCleanup = null; ownedSession = null;
            try
            {
                ownedStart = client.StartAsync();
                if (await ownedStart)
                {
                    var deadline = System.Diagnostics.Stopwatch.StartNew();
                    while (ReferenceEquals(ownedClient, client) && !ownedRevoked && client.IsConnected && deadline.Elapsed.TotalSeconds < 5)
                    {
                        if (LiveConnection() != "") return true;
                        await Task.Delay(20);
                    }
                }
            }
            catch { }
            if (ReferenceEquals(ownedClient, client)) await StopOwnedAsync();
            return false;
        }
        internal static Task StopOwnedAsync()
        {
            Plugins.Revoke();
            ownedRevoked = true;
            localDrainSession = null;
            Gate.StopAll("连接已撤权，不回退");
#if UNITY_EDITOR
            MaterialCandidateSession.Gate.StopAll("连接已撤权，不回退");
#endif
            if (ownedClient == null) return Task.CompletedTask;
            return ownedCleanup ?? (ownedCleanup = CloseOwnedAsync(ownedClient));
        }
        static async Task CloseOwnedAsync(WebSocketTransportClient client)
        {
            var starting = ownedStart;
            bool pendingStart = starting != null && !starting.IsCompleted;
            await client.StopAsync(); // Cancel before waiting for a late connect.
            if (pendingStart)
            {
                try { await starting; } catch { }
                await client.StopAsync();
            }
            if (ReferenceEquals(ownedClient, client))
            {
                transportStage = client.LastConfirmedStage;
                transportError = client.FirstStartError;
            }
            client.Dispose();
            if (ReferenceEquals(ownedClient, client)) { ownedClient = null; ownedEndpoint = null; }
        }
        internal static string LiveConnection()
        {
            if (EditorApplication.isCompiling || EditorApplication.isUpdating || EditorApplication.isPlayingOrWillChangePlaymode) return "";
            var client = ownedClient; var state = client?.State;
            if (ownedRevoked || client == null || !client.IsConnected || state == null || !state.IsConnected ||
                string.IsNullOrEmpty(state.SessionId) || state.SessionId == "pending" ||
                ownedEndpoint == null || state.Details != ownedEndpoint.AbsoluteUri)
            { if (ownedSession != null) ownedRevoked = true; return ""; }
            if (ownedSession != null && ownedSession != state.SessionId) { ownedRevoked = true; return ""; }
            ownedSession = state.SessionId;
            return ownedSession;
        }
#if UNITY_EDITOR
        static bool writeBusy;
        internal static JObject WithWriteLease(bool script,Func<JObject> operation)
        {
            string denial=writeBusy?"execution_in_progress":
                (script?MaterialCandidateSession.Gate.LocalPlans().Count>0:ScriptCandidateSession.HasPlans)?"project_write_busy":null;
            if(denial!=null)return new JObject{["success"]=false,["error"]=denial,["data"]=new JObject{["status"]="denied"}};
            writeBusy=true;
            try{return operation();}finally{writeBusy=false;}
        }
        static JObject DispatchWrite(bool script,JObject args)
        {
            Func<JObject> operation=()=>script?ScriptCandidateSession.Dispatch(args):MaterialCandidateSession.Gate.Dispatch(args);
            string kind=(string)args?["kind"];
            return kind=="prepare"||kind=="execute"?WithWriteLease(script,operation):operation();
        }
#endif
        static object DispatchOwned(WebSocketTransportClient source, string command, JObject args)
        {
            // This is still an error, never readiness or a route into any gate.
            if (ownedRevoked && localStop != null && !string.IsNullOrEmpty(localDrainSession) &&
                ReferenceEquals(source, ownedClient) && source != null && source.IsConnected &&
                source.State?.IsConnected == true && source.State.SessionId == localDrainSession &&
                source.State.Details == ownedEndpoint?.AbsoluteUri && command == "vrchat_agent_dispatch" &&
                args?.Count == 8 && JToken.DeepEquals(args["protocol"], new JValue(1)) &&
                JToken.DeepEquals(args["kind"], new JValue("status")) && args["body"] is JObject body && body.Count == 0 &&
                JToken.DeepEquals(args["connection_id"], new JValue(localDrainSession)) &&
                JToken.DeepEquals(args["project_id"], new JValue(CoplayProjectIdentity.GetProjectHash())) &&
                args["client_id"]?.Type == JTokenType.String && !string.IsNullOrEmpty((string)args["client_id"]) &&
                JToken.DeepEquals(args["task_id"], new JValue("")) && JToken.DeepEquals(args["plan_id"], new JValue("")))
                return new ErrorResponse("owned_local_stop");
            if (!ReferenceEquals(source, ownedClient) || LiveConnection() == "")
                return new ErrorResponse("owned_connection_required");
            if(command=="vrchat_agent_dispatch" && (string)args?["kind"]=="execute" && (string)args?["body"]?["command"]=="get_tests")
                return DispatchDiscoveryAsync(args);
            JObject result;
            if (command == "vrchat_agent_dispatch") result = Gate.Dispatch(args);
#if UNITY_EDITOR
            else if (command == "vrchat_agent_material_dispatch") result = DispatchWrite(false,args);
            else if (command == "vrchat_agent_visual_dispatch") result = VisualCaptureSession.Gate.Dispatch(args);
            else if (command == "vrchat_agent_script_dispatch") result = DispatchWrite(true,args);
#endif
            else return new ErrorResponse("candidate_command_required");
            if ((bool?)result["success"] == true) return new SuccessResponse("受控候选操作", result["data"]);
            return new ErrorResponse((string)result["error"] ?? "candidate_denied", result["data"]);
        }
        static async Task<object> DispatchDiscoveryAsync(JObject request)
        {
            var result=await Gate.DispatchAsync(request);
            if((bool?)result["success"]==true)return new SuccessResponse("受控实时发现",result["data"]);
            return new ErrorResponse((string)result["error"]??"candidate_denied",result["data"]);
        }
        static async Task<JObject> ReadDiscovery(JObject args,Func<bool> authorized)
        {
            var job=UnityEditor.TestTools.TestRunner.CandidateDiscoveryJob.Begin((string)args["mode"],authorized);
            var result=await job.Completion;
            return new JObject{["success"]=result.Success,["error"]=result.Error,["data"]=new JObject{
                ["tests"]=result.Rows==null?new JArray():JArray.FromObject(result.Rows),
                ["candidate_effects"]=new JObject{["kind"]="test_discovery_callbacks",["version"]=1,
                    ["read_only"]=false,["all_mutations_observed"]=false,["callback_effects_path_bounded"]=false,["cleanup_confirmed"]=result.CleanupConfirmed}}};
        }
        static bool LiveSceneObject(int id)
        {
            // Native ID lookup is global; reject assets/components/other scenes without loading.
            var go = GameObjectLookup.ResolveInstanceID(id) as GameObject;
            var stage = UnityEditor.SceneManagement.PrefabStageUtility.GetCurrentPrefabStage();
            var scene = stage != null ? stage.scene : UnityEditor.SceneManagement.EditorSceneManager.GetActiveScene();
            return go != null && !EditorUtility.IsPersistent(go) && scene.IsValid() && scene.isLoaded &&
                go.scene.IsValid() && go.scene.isLoaded && go.scene == scene;
        }
        static AnimationClip LoadedClip(string target)
        {
            if(!CandidateGate.ClipPath(target) || AssetDatabase.GetMainAssetTypeAtPath(target)!=typeof(AnimationClip))throw new IOException("clip_not_loaded_main_asset");
            var clip=Resources.FindObjectsOfTypeAll<AnimationClip>().SingleOrDefault(x=>x!=null && x.GetType()==typeof(AnimationClip) && AssetDatabase.IsMainAsset(x) && AssetDatabase.GetAssetPath(x)==target);
            if(clip==null)throw new IOException("clip_not_loaded_main_asset");
            return clip;
        }
        static FileStream SourceLease(string command,JObject args)
        {
            string target=command=="manage_animation"?(string)args["clipPath"]:CandidateGate.SourceParams(command,args);Evidence(target);
            string full=Path.Combine(Directory.GetParent(Application.dataPath).FullName,target);
            var lease=new FileStream(full,FileMode.Open,FileAccess.Read,FileShare.Read);
            try{if(lease.Length>131072)throw new IOException("source_budget");Evidence(target);return lease;}
            catch{lease.Dispose();throw;}
        }
        static JObject ReadAsset(JObject args,Func<bool> authorized)
        {
            return AssetObservation.Read(args,authorized,(request,ticket)=> {
                if((string)request["action"]=="get_info")return CandidateScopedAssets.Info((string)request["path"],ticket);
                request.Remove("action");return CandidateScopedAssets.Query(request,ticket);
            });
        }
        static JObject NativeRead(string command, JObject args)
        {
            // Effectful operation: separately validated and receipted by the pinned
            // native adapter, never routed through the overridable read registry.
            if (command == "get_test_job") return JobObservation.Read(args);
            // Keep a read-sharing handle while native code reopens the same file.
            // This is not an adversarial filesystem sandbox; evidence is rechecked.
            using var sourceLease=command=="manage_script" || command=="manage_shader" || (command=="manage_animation" && (string)args["action"]=="clip_get_info")?SourceLease(command,args):null;
            // CandidateGate has already restricted command, action and target.
            if ((command == "manage_scene" && (string)args["action"] == "get_hierarchy" && args.ContainsKey("parent") &&
                 !LiveSceneObject((int)args["parent"])) ||
                (command == "find_gameobjects" && (string)args["searchMethod"] == "by_id" &&
                 !LiveSceneObject(int.Parse((string)args["searchTerm"], System.Globalization.CultureInfo.InvariantCulture))))
                return new JObject { ["success"] = false };
            bool animatorRead = command == "manage_animation" && CandidateGate.AnimatorAction((string)args["action"]);
            int animatorId = 0; GameObject animatorObject = null;
            if (animatorRead)
            {
                animatorId = int.Parse((string)args["target"], System.Globalization.CultureInfo.InvariantCulture);
                if (!LiveSceneObject(animatorId)) return new JObject { ["success"] = false };
                animatorObject = (GameObject)GameObjectLookup.ResolveInstanceID(animatorId);
                var animator = animatorObject.GetComponents<Animator>().SingleOrDefault();
                if (animator == null || animator.parameterCount < 0 || animator.parameterCount > 256 ||
                    animator.layerCount < 0 || animator.layerCount > 64 ||
                    ((string)args["action"] == "animator_get_info" && animator.runtimeAnimatorController != null &&
                     animator.runtimeAnimatorController.animationClips.Length > 1024))
                    return new JObject { ["success"] = false };
            }
            bool objectRead = command == "get_gameobject" || command == "get_gameobject_components";
            if (objectRead)
            {
                int id = (int)args["instanceID"];
                if (!LiveSceneObject(id)) return new JObject { ["success"] = false };
                var go = (GameObject)GameObjectLookup.ResolveInstanceID(id);
                if (command == "get_gameobject" && (go.transform.childCount > 1024 || go.GetComponents<Component>().Length > 256))
                    return new JObject { ["success"] = false };
            }
            // Bind these new resource facades directly to pinned native classes:
            // the global registry permits later same-name overrides by other plugins.
            object response = command == "unity_reflect" ? MCPForUnity.Editor.Tools.CandidateScopedUnityReflect.HandleCommand(args) :
                command == "manage_shader" ? MCPForUnity.Editor.Tools.ManageShader.HandleCommand(args) :
                command == "manage_script" ? MCPForUnity.Editor.Tools.ManageScript.HandleCommand(args) :
                command == "manage_animation" ? MCPForUnity.Editor.Tools.Animation.ManageAnimation.HandleCommand(args) :
                command == "manage_packages" ? MCPForUnity.Editor.Tools.ManagePackages.HandleCommand(args) :
                command == "get_menu_items" ? MCPForUnity.Editor.Resources.MenuItems.GetMenuItems.HandleCommand(args) :
                command == "get_selection" ? MCPForUnity.Editor.Resources.Editor.Selection.HandleCommand(args) :
                command == "get_windows" ? MCPForUnity.Editor.Resources.Editor.Windows.HandleCommand(args) :
                command == "get_active_tool" ? MCPForUnity.Editor.Resources.Editor.ActiveTool.HandleCommand(args) :
                command == "get_prefab_stage" ? MCPForUnity.Editor.Resources.Editor.GetPrefabStage.HandleCommand(args) :
                command == "get_project_info" ? MCPForUnity.Editor.Resources.Project.ProjectInfo.HandleCommand(args) :
                command == "get_tags" ? MCPForUnity.Editor.Resources.Project.Tags.HandleCommand(args) :
                command == "get_layers" ? MCPForUnity.Editor.Resources.Project.Layers.HandleCommand(args) :
                command == "get_gameobject" ? MCPForUnity.Editor.Resources.Scene.GameObjectResource.HandleCommand(args) :
                command == "get_gameobject_components" ? MCPForUnity.Editor.Resources.Scene.GameObjectComponentsResource.HandleCommand(args) :
                command == "manage_scene" ? ManageScene.HandleCommand(args) :
                command == "read_console" ? ReadConsole.HandleCommand(args) :
                command == "find_gameobjects" ? FindGameObjects.HandleCommand(args) :
                command == "manage_material" ? ManageMaterial.HandleCommand(args) :
                throw new InvalidOperationException("unsupported_native_read");
            JObject result = response as JObject ?? JObject.FromObject(response);
            // Validate only native success data here; the core sanitizes every
            // failure and revokes. Unknown/partial output is never a success.
            if (result["success"]?.Type == JTokenType.Boolean && (bool)result["success"] &&
                (!NativeReadContract.Valid(command, result, args) ||
                 (objectRead && !LiveSceneObject((int)args["instanceID"])) ||
                 (animatorRead && (!LiveSceneObject(animatorId) ||
                    ((string)args["action"] == "animator_get_info" && (string)result["data"]["gameObject"] != animatorObject.name))) ||
                 (command == "get_gameobject" &&
                    (!((JArray)result["data"]["children"]).All(id => LiveSceneObject((int)id)) ||
                     (result["data"]["parent"].Type != JTokenType.Null && !LiveSceneObject((int)result["data"]["parent"])))) ||
                 (command == "find_gameobjects" && !((JArray)result["data"]["instanceIDs"]).All(id => LiveSceneObject((int)id)))))
                return new JObject { ["success"] = false };
            if(command=="unity_reflect" && (bool?)result["success"]==true)
                result["data"]["candidate_scope"]=new JObject{["type_set"]="unity-engine-core-v1",["all_loaded_types"]=false,["extension_methods_included"]=false};
            return result;
        }
        static string Evidence(string assetPath)
        {
            // Explicit live Console capability: not a file, not a frozen log snapshot.
            // Project/session identity is rechecked by the gate; log appends are expected.
            // Live scopes are not content snapshots. Connection is a separate grant
            // binding, not evidence bytes; authenticated reload creates a new binding.
            if (CandidateGate.JobTarget(assetPath)) return "live-test-job:" + CoplayProjectIdentity.GetProjectHash() + ":" + assetPath;
            if (assetPath == "ApiMetadata") return "core-api-metadata-v1:" + Application.unityVersion + ":" + CoplayProjectIdentity.GetProjectHash();
            if (assetPath == "Console") return "live-console:" + CoplayProjectIdentity.GetProjectHash();
            // Scene metadata is a live project-scoped read, never a file grant.
            if (assetPath == "Scenes") return "live-scenes:" + CoplayProjectIdentity.GetProjectHash();
            if (assetPath == "EditorMetadata") return "live-editor-metadata:" + CoplayProjectIdentity.GetProjectHash();
            if (assetPath == "ProjectMetadata") return "live-project-metadata:" + CoplayProjectIdentity.GetProjectHash();
            string project = Directory.GetParent(Application.dataPath).FullName;
            string full = Path.GetFullPath(Path.Combine(project, assetPath));
            if (!full.StartsWith(Path.GetFullPath(Application.dataPath) + Path.DirectorySeparatorChar, StringComparison.Ordinal)) throw new IOException("target_outside_assets");
            string current = full;
            while (current != project)
            {
                if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse_target_unsupported");
                current = Path.GetDirectoryName(current);
            }
            // Evidence, not an OS sandbox. Bounded target + .meta raw disk hashes catch
            // external edits even before Unity import. Dependency hash is Unity's own
            // imported-dependency view; full unimported dependency evidence is still pending.
            var state = new StringBuilder();
            if(CandidateGate.SourcePath(assetPath))
                return assetPath+"|"+HashFile(full,131072)+"|"+HashFile(full+".meta",131072);
            long budget=CandidateGate.ClipPath(assetPath)?131072:16*1024*1024;
            state.Append(assetPath).Append('|').Append(HashFile(full,budget)).Append('|').Append(HashFile(full+".meta",budget));
            var resident=ResidentObjects(assetPath); // Refuse a cold target before consulting imported metadata.
            state.Append('|').Append(AssetDatabase.AssetPathToGUID(assetPath)).Append('|').Append(AssetDatabase.GetAssetDependencyHash(assetPath));
            foreach (var obj in resident)
                state.Append('|').Append(obj.GetInstanceID()).Append(':').Append(EditorUtility.GetDirtyCount(obj)).Append(':').Append(EditorUtility.IsDirty(obj));
            return ProjectPluginTrust.Digest(state.ToString());
        }
        // No load or serialization to obtain a pending manifest. Cold targets must be
        // opened independently by the operator, not by the agent's read-only gate.
        static UnityEngine.Object[] ResidentObjects(string path)
        {
            if(CandidateGate.ClipPath(path)) return new UnityEngine.Object[]{LoadedClip(path)};
            var mainType=path.EndsWith(".mat",StringComparison.Ordinal)?typeof(Material):typeof(UnityEditor.Animations.AnimatorController);
            var objects=Resources.FindObjectsOfTypeAll<UnityEngine.Object>()
                .Where(o=>o!=null && AssetDatabase.GetAssetPath(o)==path).Take(4097).OrderBy(o=>o.GetInstanceID()).ToArray();
            if(objects.Length>4096 || objects.Count(o=>AssetDatabase.IsMainAsset(o) && o.GetType()==mainType)!=1)
                throw new IOException("resident_main_asset_required");
            // Never serialize project-defined subassets/callbacks under ordinary read consent.
            foreach(var obj in objects)
            {
                var t=obj.GetType();
                if(t!=mainType && !(mainType==typeof(UnityEditor.Animations.AnimatorController) &&
                    (t==typeof(UnityEditor.Animations.AnimatorState) || t==typeof(UnityEditor.Animations.AnimatorStateMachine) ||
                     t==typeof(UnityEditor.Animations.AnimatorTransition) || t==typeof(UnityEditor.Animations.AnimatorStateTransition) ||
                     t==typeof(UnityEditor.Animations.BlendTree)))) throw new IOException("unsupported_resident_asset");
            }
            return objects;
        }
        static string ApprovedMemory(string path)
        {
            var state=new StringBuilder();int total=0;
            foreach(var obj in ResidentObjects(path))
            {
                if(obj is AnimationClip clip && (AnimationUtility.GetCurveBindings(clip).Length>512 || AnimationUtility.GetAnimationEvents(clip).Length>1024))throw new IOException("clip_budget");
                string json=EditorJsonUtility.ToJson(obj);
                if(json==null || json.Length>4*1024*1024 || (total+=json.Length)>16*1024*1024 ||
                    (obj is AnimationClip && Encoding.UTF8.GetByteCount(json)>1024*1024)) throw new IOException("evidence_too_large");
                state.Append(obj.GetInstanceID()).Append(':').Append(ProjectPluginTrust.Digest(json)).Append('|');
            }
            return ProjectPluginTrust.Digest(state.ToString());
        }
        static string HashFile(string path,long budget=16*1024*1024)
        {
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw new IOException("reparse_target_unsupported");
            using (var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (input.Length > budget) throw new IOException("evidence_too_large");
                using (var hash = SHA256.Create()) return BitConverter.ToString(hash.ComputeHash(input));
            }
        }
    }

    // Compatibility tombstone: deliberately absent from global tool discovery.
    public static class VrchatAgentDispatch
    {
        public static object HandleCommand(JObject parameters)
        {
            return new ErrorResponse("owned_connection_required");
        }
    }
}
