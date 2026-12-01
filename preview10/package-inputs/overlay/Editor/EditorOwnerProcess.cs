using System;
using System.ComponentModel;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;
using Newtonsoft.Json.Linq;

namespace Yukino.VRChatAgent
{
    // Local, single-use owner. Never registered as a tool or given model-provided paths.
    internal sealed class EditorOwnerProcess : IDisposable
    {
        // Fixed package-relative entry only; no PATH search or system fallback.
        internal static string ResolvePortablePython(string package)
        {
            if (string.IsNullOrWhiteSpace(package) || !Path.IsPathRooted(package))
                throw new InvalidOperationException("portable_package_required");
            bool windows = Environment.OSVersion.Platform == PlatformID.Win32NT;
            if ((!windows && !RuntimeInformation.IsOSPlatform(OSPlatform.Linux)) ||
                RuntimeInformation.ProcessArchitecture != Architecture.X64)
                throw new InvalidOperationException("portable_platform_unsupported");
            string executable = windows ? "python/python.exe" : "python/bin/python3.11";
            string python = Path.Combine(Path.GetFullPath(package), "Runtime~", executable);
            string runtime = Path.Combine(Path.GetFullPath(package), "Runtime~");
            var descriptor = Parse(new UTF8Encoding(false, true).GetString(
                PortableBytes(Path.Combine(runtime, "portable-launch.json"), 8192)));
            if (!descriptor.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(
                new[] {"files", "platform", "python_version", "schema"}) ||
                descriptor["schema"].Type != JTokenType.Integer || (int)descriptor["schema"] != 1 ||
                descriptor["platform"].Type != JTokenType.String ||
                (string)descriptor["platform"] != (windows ? "windows-x86_64" : "linux-x86_64") ||
                descriptor["python_version"].Type != JTokenType.String || (string)descriptor["python_version"] != "3.11.16" ||
                !(descriptor["files"] is JObject files))
                throw new InvalidOperationException("portable_descriptor_invalid");
            var names = new[] {executable, "launcher/editor_owner.py", "launcher/direct_python.py"};
            if (!files.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(names.OrderBy(x=>x)))
                throw new InvalidOperationException("portable_file_set_invalid");
            foreach (string name in names)
            {
                if (files[name].Type != JTokenType.String) throw new InvalidOperationException("portable_hash_invalid");
                using (var hash = SHA256.Create())
                {
                    string digest = BitConverter.ToString(hash.ComputeHash(PortableBytes(Path.Combine(runtime, name), 128 * 1024 * 1024))).Replace("-", "").ToLowerInvariant();
                    if (digest != (string)files[name]) throw new InvalidOperationException("portable_entry_drift");
                }
            }
            return python;
        }

        static byte[] PortableBytes(string path, int limit)
        {
            // Reject existing links/junctions, but do not claim OS sandbox/atomic
            // hash-to-exec identity. An actor able to replace the package is trusted.
            for (string current = path; current != null; current = Path.GetDirectoryName(current))
                if ((File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0)
                    throw new IOException("portable_reparse_refused");
            using (var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (input.Length > limit) throw new IOException("portable_file_oversize");
                using (var output = new MemoryStream())
                {
                    var buffer = new byte[8192]; int count;
                    while ((count = input.Read(buffer, 0, buffer.Length)) != 0)
                    {
                        if (output.Length + count > limit) throw new IOException("portable_file_oversize");
                        output.Write(buffer, 0, count);
                    }
                    return output.ToArray();
                }
            }
        }

        // Only the no-shell Start call is in this filter, never Id or pipe setup by our caller.
        // A Win32Exception (even ENOENT) from another throw site is not a create refusal.
        // Unknown BCL layouts, including unavailable throw-site metadata, stay locked out.
        static bool NativeCreateRefused(Win32Exception error)
        {
            var site = error.TargetSite;
            if (site?.DeclaringType != typeof(System.Diagnostics.Process)) return false;
            int code = error.NativeErrorCode;
            bool linux = RuntimeInformation.IsOSPlatform(OSPlatform.Linux);
            if (linux && site.Name == "ForkAndExecProcess")
                return code == 2 || code == 8 || code == 13; // ENOENT, ENOEXEC, EACCES
            if (site.Name == "StartWithCreateProcess" && (Environment.OSVersion.Platform == PlatformID.Win32NT ||
                (linux && Type.GetType("Mono.Runtime") != null)))
                return code == 2 || code == 3 || code == 5 || code == 193 ||
                    (Environment.OSVersion.Platform == PlatformID.Win32NT && code == 216); // CreateProcess refused the executable's machine type.
            return false;
        }
        static bool StartDirectChild(Process child)
        {
            try { return child.Start(); }
            catch (Win32Exception error) when (NativeCreateRefused(error)) { return false; }
        }

        // Shared credential-free interpreter preflight; keeps exact-child checks.
        static async Task SelectDirectPythonAsync(ProcessStartInfo info,string metadataEntry,Func<bool> stopped,Action<bool> probeActive=null)
        {
            string python=info.FileName;
            // Inspect only interpreter metadata before issuing any credential.
            // The selected Windows venv is a redirector; CPython's own launch
            // hint preserves that venv while the real interpreter is our child.
            string arguments = info.Arguments;
            info.Arguments = "-I -B " + Quote(metadataEntry);
            using (var probe = new Process {StartInfo = info})
            {
                if (stopped()) throw new InvalidOperationException("python_probe_refused");
                probeActive?.Invoke(true);
                if (!StartDirectChild(probe))
                {
                    probeActive?.Invoke(false);
                    throw new InvalidOperationException("python_probe_refused");
                }
                var drain = DrainAsync(probe.StandardError);
                try
                {
                    probe.StandardInput.Close();
                    var metadata = Parse(await ReadLineAsync(probe.StandardOutput, 5));
                    if (!probe.WaitForExit(3000) || probe.ExitCode != 0 || metadata.Count != 3 ||
                        metadata["executable"]?.Type != JTokenType.String || metadata["selected"]?.Type != JTokenType.String ||
                        metadata["windows"]?.Type != JTokenType.Boolean)
                        throw new InvalidOperationException("python_probe_invalid");
                    bool windows = Environment.OSVersion.Platform == PlatformID.Win32NT;
                    var comparison = windows ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal;
                    string direct = (string)metadata["executable"], selected = (string)metadata["selected"];
                    if ((bool)metadata["windows"] != windows || !Path.IsPathRooted(direct) || !File.Exists(direct) ||
                        !string.Equals(Path.GetFullPath(selected), Path.GetFullPath(python), comparison))
                        throw new InvalidOperationException("python_probe_mismatch");
                    info.FileName = direct;
                    if (windows) info.EnvironmentVariables["__PYVENV_LAUNCHER__"] = selected;
                }
                finally
                {
                    if (!probe.HasExited) { probe.Kill(); probe.WaitForExit(3000); }
                    await drain;
                    probe.StandardOutput.Dispose(); probe.StandardError.Dispose();
                    if (probe.HasExited) probeActive?.Invoke(false);
                }
            }
            info.Arguments = arguments;
        }

        // Local explicit selection only; no tool, listener, credential or grant.
        // python=null requires the bundled runtime; a non-null value is the same
        // explicit development-only opt-in as StartAsync, never a fallback.
        internal static Task<byte[]> CaptureReviewAsync(string package,string root,string name,
            System.Threading.CancellationToken cancel,string python=null)
        {
            // No Unity API on this worker. Process cleanup must continue even if
            // the Editor message pump pauses; the review core resumes on its caller.
            return Task.Run(()=>CaptureReviewCoreAsync(package,root,name,cancel,python));
        }
        static async Task<byte[]> CaptureReviewCoreAsync(string package,string root,string name,
            System.Threading.CancellationToken cancel,string python)
        {
            try
            {
                cancel.ThrowIfCancellationRequested();
                if(string.IsNullOrWhiteSpace(package) || !Path.IsPathRooted(package) ||
                    string.IsNullOrWhiteSpace(root) || !Path.IsPathRooted(root) || string.IsNullOrEmpty(name))
                    throw new IOException();
                string runtime=Path.Combine(package,"Runtime~");
                string entry=Path.Combine(runtime,"diagnostics","asset_review.py");
                if(python==null)python=ResolvePortablePython(package);
                if(!Path.IsPathRooted(python) || !File.Exists(python) || !File.Exists(entry))throw new IOException();
                byte[] request=new UTF8Encoding(false,true).GetBytes(new JObject{["root"]=root,["name"]=name}.ToString(Newtonsoft.Json.Formatting.None));
                if(request.Length>8192)throw new IOException();
                var info=new ProcessStartInfo(python){Arguments="-I -B "+Quote(entry)+" --owned-parent "+Process.GetCurrentProcess().Id,
                    UseShellExecute=false,CreateNoWindow=true,RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                    StandardOutputEncoding=new UTF8Encoding(false,true),StandardErrorEncoding=Encoding.UTF8,WorkingDirectory=runtime};
                info.EnvironmentVariables.Clear();
                foreach(string key in new[]{"SystemRoot","WINDIR","TEMP","TMP","HOME","USERPROFILE"})
                {string value=Environment.GetEnvironmentVariable(key);if(value!=null)info.EnvironmentVariables[key]=value;}
                await SelectDirectPythonAsync(info,Path.Combine(runtime,"launcher","direct_python.py"),()=>cancel.IsCancellationRequested);
                cancel.ThrowIfCancellationRequested();
                using(var child=new Process{StartInfo=info})
                {
                    if(!child.Start())throw new IOException();
                    Task<byte[]> output=null,errors=null;Task writing=null;
                    try
                    {
                        output=ReadReviewBytesAsync(child.StandardOutput.BaseStream,262144);
                        errors=ReadReviewBytesAsync(child.StandardError.BaseStream,512);
                        writing=SendReviewSelectionAsync(child,request);
                        var timer=Stopwatch.StartNew();
                        while(!child.HasExited || !output.IsCompleted || !errors.IsCompleted || !writing.IsCompleted)
                        {
                            cancel.ThrowIfCancellationRequested();
                            if(timer.Elapsed.TotalSeconds>=12 || output.IsFaulted || errors.IsFaulted || writing.IsFaulted)throw new IOException();
                            await Task.Delay(20);
                        }
                        cancel.ThrowIfCancellationRequested();await writing;
                        byte[] data=await output;
                        if(child.ExitCode!=0 || (await errors).Length!=0 || data.Length==0)throw new IOException();
                        return data;
                    }
                    finally
                    {
                        // Fixed helper creates no children. Terminate only this held
                        // Process, then join both bounded readers before releasing it.
                        if(!child.HasExited)child.Kill();
                        if(!child.WaitForExit(3000))throw new IOException();
                        foreach(Task task in new Task[]{writing,output,errors})if(task!=null){try{await task;}catch{}}
                        child.StandardInput.Dispose();child.StandardOutput.Dispose();child.StandardError.Dispose();
                    }
                }
            }
            catch { throw new IOException("local_review_capture_refused"); }
        }
        static async Task SendReviewSelectionAsync(Process child,byte[] request)
        {
            await child.StandardInput.BaseStream.WriteAsync(request,0,request.Length);
            await child.StandardInput.BaseStream.FlushAsync();child.StandardInput.Close();
        }
        static async Task<byte[]> ReadReviewBytesAsync(Stream input,int limit)
        {
            using(var result=new MemoryStream())
            {
                byte[] buffer=new byte[8192];int count;
                while((count=await input.ReadAsync(buffer,0,buffer.Length))!=0)
                {if(result.Length+count>limit)throw new IOException();result.Write(buffer,0,count);}
                return result.ToArray();
            }
        }

        internal static string HermesArguments(JObject settings, bool allowed)
        {
            if (settings == null) return "";
            var names = settings.Properties().Select(p => p.Name).ToArray();
            var allowedNames = new[] { "host", "port", "remote_port", "user", "identity_file", "known_hosts_file" };
            if (!allowed || names.Any(name => !allowedNames.Contains(name)) ||
                !new[] { "host", "port", "remote_port", "user" }.All(name => names.Contains(name)) ||
                settings["host"].Type != JTokenType.String || settings["user"].Type != JTokenType.String ||
                settings["port"].Type != JTokenType.Integer || settings["remote_port"].Type != JTokenType.Integer)
                throw new ArgumentException("owner_ssh_settings_invalid");
            string host=(string)settings["host"], user=(string)settings["user"];
            long port=(long)settings["port"], remote=(long)settings["remote_port"];
            string identity = settings["identity_file"]?.Type == JTokenType.String ? (string)settings["identity_file"] : null;
            string knownHosts = settings["known_hosts_file"]?.Type == JTokenType.String ? (string)settings["known_hosts_file"] : null;
            if ((settings["identity_file"] != null && identity == null) ||
                (settings["known_hosts_file"] != null && knownHosts == null) ||
                !System.Text.RegularExpressions.Regex.IsMatch(host, @"\A[A-Za-z0-9][A-Za-z0-9._-]{0,252}\z") ||
                (user.Length>0 && !System.Text.RegularExpressions.Regex.IsMatch(user, @"\A[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}\z")) ||
                port<1 || port>65535 || remote<1024 || remote>65535 ||
                !ValidSshPath(identity) || !ValidSshPath(knownHosts))
                throw new ArgumentException("owner_ssh_settings_invalid");
            string result = " --hermes-host "+Quote(host)+" --hermes-user "+Quote(user)+
                " --hermes-port "+port+" --hermes-forward-port "+remote;
            if (identity != null) result += " --hermes-identity-file " + Quote(identity);
            if (knownHosts != null) result += " --hermes-known-hosts-file " + Quote(knownHosts);
            return result;
        }
        static bool ValidSshPath(string value)
        {
            if (value == null) return true; // Option omitted.
            if (value.Length == 0 || value.Length > 4096) return false;
            for (int i = 0; i < value.Length; i++)
            {
                var category = CharUnicodeInfo.GetUnicodeCategory(value, i);
                if (category == UnicodeCategory.Control || category == UnicodeCategory.Format ||
                    category == UnicodeCategory.Surrogate || category == UnicodeCategory.LineSeparator ||
                    category == UnicodeCategory.ParagraphSeparator) return false;
                if (char.IsSurrogatePair(value, i)) i++;
            }
            // Match the launcher's lexical checks without probing or rewriting the selected file.
            bool windows = Path.DirectorySeparatorChar == '\\';
            if (windows ? !Regex.IsMatch(value, @"\A[A-Za-z]:[/\\]") : value[0] != '/' || value.Contains("\\"))
                return false;
            string tail = value.Substring(windows ? 3 : 1).Replace('\\', '/');
            if (tail.IndexOfAny(":\"<>|*?[]%".ToCharArray()) >= 0 || tail.Contains("${")) return false;
            return tail.Split('/').All(part => part.Length > 0 && !part.EndsWith(".", StringComparison.Ordinal) &&
                !part.EndsWith(" ", StringComparison.Ordinal) && !(windows && Regex.IsMatch(part,
                    @"\A(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]) *(?:\.|\z)",
                    RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)));
        }
        internal static string CodexArguments(string executable, string project, bool allowed)
        {
            if (executable == null && project == null) return "";
            if (!allowed || string.IsNullOrWhiteSpace(executable) || string.IsNullOrWhiteSpace(project) ||
                !Path.IsPathRooted(executable) || !Path.IsPathRooted(project) ||
                !string.Equals(Path.GetExtension(executable), ".exe", StringComparison.OrdinalIgnoreCase) ||
                !File.Exists(executable) || !Directory.Exists(project))
                throw new ArgumentException("owner_codex_settings_invalid");
            return " --codex-executable " + Quote(executable) + " --codex-project " + Quote(project);
        }
        bool remoteHandoff, localCodex, reloadEnabled, restored, restoring;
        string restoreHandoff, runProject;
        long runExpiry;
        bool detached;
        JObject armedTicket;
        EditorPeerChannel.HeldPeer reloadPeer;
        EditorPeerChannel reloadChannel;
        Process process;
        Task stderrDrain, monitor, starting, stopTask;
        Func<Task> disconnect;
        bool used, stopping, disposed;
        // Notification only; the pipe reader still owns the final cleanup receipt.
        internal event Action<bool> Closing;
        public bool Ready { get; private set; }
        internal bool ReloadAvailable => Ready && reloadPeer != null && reloadChannel != null && armedTicket == null && !stopping;
        public bool CleanupComplete { get; private set; }
        public int OwnerPid { get; private set; }

        // Display-only projections. No frame, peer text or bootstrap material is
        // retained here; none of these values participate in receipt acceptance.
        internal string LocalStage { get; private set; }
        internal string TerminalStage { get; private set; }
        internal string FirstError { get; private set; }
        internal string ProtocolError { get; private set; }
        // Read first: cancellation, timeout and EOF are not rejected frames.
        async Task<JObject> ReadStartupAsync(int seconds, string invalid)
        {
            string line = await ReadLineAsync(process.StandardOutput, seconds);
            try { return Parse(line); }
            catch (Newtonsoft.Json.JsonException) { if (!stopping) ProtocolError = invalid; throw; }
        }
        internal string CleanupReason { get; private set; } = "NO_TERMINAL_RECEIPT";
        static string Field(JObject row,string key) => row?[key]?.Type == JTokenType.String ? (string)row[key] : null;
        static string KnownFailure(string code)
        {
            switch (code)
            {
                case "BINDING_REQUIRED": case "BINDING_INVALID": case "BINDING_FAILED":
                case "LOCAL_PORT_BUSY": case "PROJECT_BUSY": case "RUNTIME_DEPENDENCY":
                case "RUNTIME_ARGUMENTS": case "RUNTIME_PORT_BUSY": case "PROCESS_EXITED":
                case "PARENT_EXITED": case "START_TIMEOUT": case "INTERNAL_ERROR":
                case "PROJECT_NOT_CONNECTED": case "STATUS_INVALID": case "SSH_AUTH_FAILED":
                case "SSH_HOSTKEY_FAILED": case "SSH_FORWARD_FAILED": case "SSH_REFUSED":
                case "SSH_DNS_FAILED": case "SSH_TIMEOUT": case "HANDOFF_FAILED": case "CODEX_EXIT_FAILED": return code;
                default: return null; // Includes stop, cleanup and consequential close notices.
            }
        }
        // These two legacy codes also describe teardown with no prior failure.
        static string LegacyFailure(string code) => code == "BINDING_FAILED" || code == "HANDOFF_FAILED" ? null : KnownFailure(code);
        void ObserveTerminal(JObject row, bool pipe)
        {
            if (Field(row,"kind") != "stopped") return;
            switch (Field(row,"last_stage"))
            {
                case "AGENT_STATUS_OK": case "SSH_SPAWNED": case "FORWARD_CONFIRMED": case "HANDOFF_OFFERED":
                    TerminalStage = (string)row["last_stage"]; break;
            }
            // Fall back only on legacy-shaped receipts. Unknown/ill-typed new
            // fields must not turn a cleanup outcome into a connection failure.
            bool legacy = row.Property("diagnostics_version") == null && row.Property("first_error") == null && row.Property("last_stage") == null;
            FirstError = FirstError ?? KnownFailure(Field(row,"first_error")) ?? (legacy ?
                LegacyFailure(Field(row,"failure_code")) ?? LegacyFailure(Field(row,"code")) : null);
            CleanupReason = !Confirmed(row,"process_cleanup_complete") ? "PROCESS_CLEANUP_UNCONFIRMED" :
                !Confirmed(row,"probe_cleanup_complete") ? "PROBE_CLEANUP_UNCONFIRMED" :
                !Confirmed(row,"probe_session_cleanup_confirmed") ? "PROBE_SESSION_UNCONFIRMED" :
                remoteHandoff && !Confirmed(row,"handoff_cleanup_confirmed") ? "HANDOFF_CLEANUP_UNCONFIRMED" :
                localCodex && !Confirmed(row,"codex_cleanup_complete") ? "CODEX_CLEANUP_UNCONFIRMED" :
                reloadEnabled && (!Confirmed(row,"reload_control_cleanup_complete") || pipe && !Confirmed(row,"editor_control_cleanup_complete")) ? "CONTROL_CLEANUP_UNCONFIRMED" :
                Field(row,"phase") != "stopped" ? "STOP_PHASE_UNCONFIRMED" : "OWNER_EXIT_UNCONFIRMED";
        }

        internal Task<bool> StartAsync(string python, string entry, string project,
            Func<Uri, string, byte[], Task<bool>> connect, Func<Task> close, bool allowHermes = false, bool allowCodex = false, JObject hermesSsh = null, string codexExecutable = null, string codexProject = null, bool enableReloadControl = false)
        {
            if (used || disposed) throw new InvalidOperationException("owner_single_use");
            used = true; disconnect = close; reloadEnabled = enableReloadControl; runProject = project;
            var task = StartCoreAsync(python, entry, project, connect, allowHermes, allowCodex, hermesSsh == null ? null : (JObject)hermesSsh.DeepClone(), codexExecutable, codexProject);
            starting = task;
            return task;
        }
        async Task<bool> StartCoreAsync(string python, string entry, string project,
            Func<Uri, string, byte[], Task<bool>> connect, bool allowHermes, bool allowCodex, JObject hermesSsh, string codexExecutable, string codexProject)
        {
            bool probeActive = false;
            JObject startupFrame = null;
            string checking = null; // Set only while validating a complete, non-terminal frame.
            try
            {
                if (!Path.IsPathRooted(python) || !Path.IsPathRooted(entry) || !File.Exists(python) ||
                    !File.Exists(entry) || string.IsNullOrWhiteSpace(project) || project.Length > 256)
                    throw new InvalidOperationException("owner_path_invalid");
                string sshArguments = HermesArguments(hermesSsh, allowHermes);
                remoteHandoff = hermesSsh != null;
                string codexArguments = CodexArguments(codexExecutable, codexProject, allowCodex);
                localCodex = codexExecutable != null;
                var info = new ProcessStartInfo(python) {
                    Arguments = "-I -B " + Quote(entry) + " --project " + Quote(project) +
                        " --parent-pid " + Process.GetCurrentProcess().Id +
                        (allowHermes ? " --client hermes" : "") + (allowCodex ? " --client codex" : "") + sshArguments + codexArguments + (reloadEnabled ? " --reload-control" : ""),
                    UseShellExecute = false, CreateNoWindow = true,
                    RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true,
                    StandardOutputEncoding = new UTF8Encoding(false, true), StandardErrorEncoding = Encoding.UTF8,
                    WorkingDirectory = Path.GetDirectoryName(entry)
                };
                info.EnvironmentVariables.Clear();
                foreach (string name in new[] {"SystemRoot","WINDIR","PATH","COMSPEC","PATHEXT","TEMP","TMP","HOME","USERPROFILE","SSH_AUTH_SOCK"})
                {
                    string value = Environment.GetEnvironmentVariable(name);
                    if (value != null) info.EnvironmentVariables[name] = value;
                }
                if (remoteHandoff && Environment.OSVersion.Platform == PlatformID.Win32NT)
                {
                    string programData = Environment.GetEnvironmentVariable("ProgramData");
                    if (!string.IsNullOrEmpty(programData)) info.EnvironmentVariables["ProgramData"] = programData;
                }
                info.EnvironmentVariables["PYTHONUTF8"] = "1";
                info.EnvironmentVariables["PYTHONDONTWRITEBYTECODE"] = "1";
                info.EnvironmentVariables["DISABLE_TELEMETRY"] = "true";
                await SelectDirectPythonAsync(info,Path.Combine(Path.GetDirectoryName(entry),"direct_python.py"),()=>stopping,active=>probeActive=active);
                if (stopping) throw new InvalidOperationException("owner_start_refused");
                process = new Process {StartInfo = info};
                if (!StartDirectChild(process))
                {
                    process.Dispose(); process = null; // Proven unused; there are no owner streams or receipt.
                    throw new InvalidOperationException("owner_start_refused");
                }
                OwnerPid = process.Id;
                LocalStage = "OWNER_STARTED";
                stderrDrain = DrainAsync(process.StandardError); // Discard, never persist child logs/secrets.
                await process.StandardInput.WriteAsync("start\n"); await process.StandardInput.FlushAsync();
                JObject bundle = startupFrame = await ReadStartupAsync(12, "OWNER_BINDING_INVALID");
                if (Field(bundle,"kind") != "stopped") checking = "OWNER_BINDING_INVALID";
                var expected = new[] {"kind","version","owner_pid","project","endpoint","pin","unity_bearer","expires_at","clients"};
                if (reloadEnabled) expected=expected.Concat(new[]{"reload"}).ToArray();
                if (!bundle.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(expected.OrderBy(x=>x)) ||
                    bundle["version"].Type != JTokenType.Integer || (int)bundle["version"] != (reloadEnabled ? 3 : 2) ||
                    bundle["owner_pid"].Type != JTokenType.Integer || (int)bundle["owner_pid"] != OwnerPid ||
                    bundle["kind"].Type != JTokenType.String || (string)bundle["kind"] != "unity_binding" ||
                    bundle["project"].Type != JTokenType.String || (string)bundle["project"] != project ||
                    bundle["expires_at"].Type != JTokenType.Integer)
                    throw new InvalidOperationException("owner_bundle_invalid");
                var clients = new JArray();
                if (allowHermes) clients.Add("hermes");
                if (allowCodex) clients.Add("codex");
                if (!JToken.DeepEquals(bundle["clients"], clients))
                    throw new InvalidOperationException("owner_client_selection_mismatch");
                runExpiry=(long)bundle["expires_at"];
                long remaining = runExpiry - DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                if (remaining <= 0 || remaining > 3600) throw new InvalidOperationException("owner_expired");
                foreach (string key in new[] {"endpoint","pin","unity_bearer"})
                    if (bundle[key].Type != JTokenType.String) throw new InvalidOperationException("owner_bundle_type");
                var uri = new Uri((string)bundle["endpoint"], UriKind.Absolute);
                if (uri.Scheme != "wss" || uri.Host != "127.0.0.1" || uri.Port < 1 ||
                    uri.AbsolutePath != "/hub/plugin" || uri.Query != "" || uri.Fragment != "" || uri.UserInfo != "")
                    throw new InvalidOperationException("owner_endpoint_invalid");
                string pin = (string)bundle["pin"], bearer = (string)bundle["unity_bearer"];
                if (pin.Length != 64 || pin.Any(ch=>!Uri.IsHexDigit(ch)) || bearer.Length < 32 ||
                    bearer.Length > 8192 || bearer.Any(ch=>!(char.IsLetterOrDigit(ch) || ch=='.' || ch=='_' || ch=='-')))
                    throw new InvalidOperationException("owner_material_invalid");
                byte[] bytes = Enumerable.Range(0,32).Select(i=>Convert.ToByte(pin.Substring(i*2,2),16)).ToArray();
                if (reloadEnabled)
                {
                    var local=bundle["reload"] as JObject;
                    if(local==null || !local.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(new[]{"address","created"}) ||
                        local["address"].Type!=JTokenType.String || local["created"].Type!=JTokenType.Integer)
                        throw new IOException("owner_control_bootstrap_invalid");
                    checking = null; // The following OS/channel operations are not bundle checks.
                    // Creation tuple arrived over the original held child's anonymous
                    // stdout, NOT a discovered PID or an unauthenticated peer claim.
                    reloadPeer=new EditorPeerChannel.HeldPeer(OwnerPid,(long)local["created"]);
                    reloadChannel=await EditorPeerChannel.ConnectAsync((string)local["address"],reloadPeer,remaining,System.Threading.CancellationToken.None);
                    var hello=Parse(Encoding.UTF8.GetString(await reloadChannel.ExchangeAsync(Encoding.UTF8.GetBytes(
                        new JObject{["kind"]="hello",["version"]=1,["project"]=project}.ToString(Newtonsoft.Json.Formatting.None)),5,System.Threading.CancellationToken.None)));
                    if(!JToken.DeepEquals(hello,new JObject{["kind"]="editor_control_ready",["version"]=1}))
                        throw new IOException("owner_control_handshake_invalid");
                }
                checking = null;
                LocalStage = "OWNER_BINDING_VALIDATED";
                bundle.RemoveAll();
                if (stopping || !await connect(uri,bearer,bytes)) throw new InvalidOperationException("owner_connect_refused");
                bearer = null;
                JObject ready = startupFrame = await ReadStartupAsync(remoteHandoff ? 36 : 6, "OWNER_READY_INVALID");
                if (Field(ready,"kind") != "stopped") checking = "OWNER_READY_INVALID";
                if (stopping || ready.Count != 1 || (string)ready["kind"] != "ready")
                    throw new InvalidOperationException("owner_gate_not_ready");
                checking = null;
                LocalStage = "OWNER_READY";
                Ready = true; monitor = MonitorAsync(remaining);
                return true;
            }
            catch (Exception error)
            {
                if (checking != null && !stopping) ProtocolError = checking;
                // These fixed refusals predate the owner pipe. Never copy an
                // exception's text, or attribute cleanup EOF to the primary fault.
                if (!stopping && process == null)
                    switch (error.Message)
                    {
                        case "python_probe_invalid": FirstError = "PYTHON_PROBE_INVALID"; break;
                        case "python_probe_refused": FirstError = "PYTHON_PROBE_REFUSED"; break;
                        case "python_probe_mismatch": FirstError = "PYTHON_PROBE_MISMATCH"; break;
                        case "owner_start_refused": FirstError = "OWNER_START_REFUSED"; break;
                        case "owner_ssh_settings_invalid": FirstError = "SSH_SETTINGS_INVALID"; break;
                        case "owner_codex_settings_invalid": FirstError = "CODEX_SETTINGS_INVALID"; break;
                    }
                Ready = false;
                Closing?.Invoke(true);
                // No supervisor was launched, or require its own terminal frame and
                // exit. EOF/Dispose/child exit alone say nothing about probe sessions.
                CleanupComplete = process == null && !probeActive;
                if (process != null)
                {
                    try
                    {
                        // Without a completed start and captured identity, even a terminal-looking
                        // frame cannot settle an ambiguous launch. Still clean up the held process.
                        if (OwnerPid <= 0) throw new InvalidOperationException("owner_start_unconfirmed");
                        if ((string)startupFrame?["kind"] != "stopped")
                        {
                            process.StandardInput.Close();
                            startupFrame = Parse(await ReadLineAsync(process.StandardOutput, 12));
                            if ((string)startupFrame["kind"] == "ready") startupFrame = Parse(await ReadLineAsync(process.StandardOutput, 12));
                        }
                        await ConfirmPipeStopAsync(startupFrame);
                    }
                    catch { CleanupComplete = false; }
                    if (!CleanupComplete) Terminate();
                }
                CloseReloadControl();
                if (stderrDrain != null) { try { await stderrDrain; } catch { } }
                if (disconnect != null) await disconnect();
                return false;
            }
        }
        static bool Confirmed(JObject row, string key) => row[key]?.Type == JTokenType.Boolean && (bool)row[key];
        bool StoppedReceipt(JObject row) => (string)row["kind"] == "stopped" && (string)row["phase"] == "stopped" &&
            Confirmed(row,"process_cleanup_complete") && Confirmed(row,"probe_cleanup_complete") && Confirmed(row,"probe_session_cleanup_confirmed") &&
            (!remoteHandoff || Confirmed(row,"handoff_cleanup_confirmed")) && (!localCodex || Confirmed(row,"codex_cleanup_complete")) &&
            (!reloadEnabled || Confirmed(row,"reload_control_cleanup_complete"));
        async Task ConfirmPipeStopAsync(JObject result)
        {
            ObserveTerminal(result, true);
            if (!StoppedReceipt(result) || (reloadEnabled && !Confirmed(result,"editor_control_cleanup_complete"))) return;
            var deadline = Stopwatch.StartNew();
            while (!process.HasExited && deadline.Elapsed.TotalSeconds < 5) await Task.Delay(20);
            CleanupComplete = process.HasExited && process.ExitCode == 0;
        }
        async Task MonitorAsync(long lifetime)
        {
            try
            {
                JObject result;
                try { result = Parse(await ReadLineAsync(process.StandardOutput, lifetime + 8)); }
                finally { if (!detached) { Ready = false; Closing?.Invoke(false); } }
                await ConfirmPipeStopAsync(result);
            }
            catch { CleanupComplete = false; }
            finally
            {
                Ready = false;
                if(!detached)
                {
                    if (!CleanupComplete) Terminate();
                    CloseReloadControl();
                    try { if (stderrDrain != null && process != null && process.HasExited) await stderrDrain; }
                    finally { if (disconnect != null) await disconnect(); }
                }
            }
        }
        internal async Task<JObject> ArmReloadAsync(string handoff, string[] transfers, double editorNow, double window)
        {
            if(!Ready || armedTicket!=null || reloadPeer==null)throw new InvalidOperationException("owner_arm_unavailable");
            try
            {
                if(transfers==null || transfers.Length<1 || transfers.Length>2)throw new IOException("owner_transfer_invalid");
                var response=await RequestReloadControlAsync(new JObject{["kind"]="arm",["handoff_id"]=handoff,
                    ["transfers"]=new JArray(transfers),["editor_now"]=editorNow,["window"]=window});
                var digests=new JArray();
                foreach(string raw in transfers)using(var hash=SHA256.Create())
                    digests.Add(BitConverter.ToString(hash.ComputeHash(new UTF8Encoding(false,true).GetBytes(raw))).Replace("-","").ToLowerInvariant());
                if(response.Count!=4 || (string)response["kind"]!="armed" || (string)response["handoff_id"]!=handoff ||
                    response["next_address"]?.Type!=JTokenType.String || !JToken.DeepEquals(response["digests"],digests))
                    throw new IOException("owner_arm_changed");
                armedTicket=new JObject{["version"]=1,["project"]=runProject,["owner_pid"]=OwnerPid,["created"]=reloadPeer.Created,
                    ["address"]=(string)response["next_address"],["expires_at"]=runExpiry,["handoff_id"]=handoff,["digests"]=digests,
                    ["remote_handoff"]=remoteHandoff,["local_codex"]=localCodex};
                return (JObject)armedTicket.DeepClone();
            }
            catch{await StopAsync();throw;}
        }
        internal async Task<JObject> DetachReloadAsync()
        {
            if(!Ready || armedTicket==null || detached)throw new InvalidOperationException("owner_detach_unavailable");
            try
            {
                var reply=await RequestReloadControlAsync(new JObject{["kind"]="detach",["handoff_id"]=(string)armedTicket["handoff_id"]});
                if(reply.Count!=2 || (string)reply["kind"]!="detached" || (string)reply["handoff_id"]!=(string)armedTicket["handoff_id"])
                    throw new IOException("owner_detach_changed");
                detached=true;Ready=false;CloseReloadControl();
                if(!restored)
                {
                    process.StandardInput.Close();
                    // The surviving owner closes its old stdout/stderr on the
                    // explicitly allowed EOF. Join readers rather than orphan I/O.
                    var readers=Task.WhenAll(monitor??Task.CompletedTask,stderrDrain??Task.CompletedTask);
                    if(await Task.WhenAny(readers,Task.Delay(5000))!=readers)throw new IOException("owner_detach_readers_pending");
                    await readers;ReleasePipeProcess();
                }
                else if(monitor!=null)await monitor;
                return (JObject)armedTicket.DeepClone();
            }
            catch
            {
                // No unauthorized retry or replacement owner. A failed detach
                // remains blocked; the original finite owner deadline still applies.
                Ready=false;CloseReloadControl();throw;
            }
        }
        long LoadReloadTicket(JObject ticket,string project)
        {
            string[] fields={"version","project","owner_pid","created","address","expires_at","handoff_id","digests","remote_handoff","local_codex"};
            if(ticket==null || !ticket.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(fields.OrderBy(x=>x)) ||
                ticket["version"].Type!=JTokenType.Integer || (int)ticket["version"]!=1 ||
                ticket["project"].Type!=JTokenType.String || (string)ticket["project"]!=project ||
                ticket["owner_pid"].Type!=JTokenType.Integer || ticket["created"].Type!=JTokenType.Integer ||
                ticket["expires_at"].Type!=JTokenType.Integer || ticket["address"].Type!=JTokenType.String ||
                ticket["handoff_id"].Type!=JTokenType.String || ticket["remote_handoff"].Type!=JTokenType.Boolean ||
                ticket["local_codex"].Type!=JTokenType.Boolean || !(ticket["digests"] is JArray digests) || digests.Count<1 || digests.Count>2 ||
                digests.Any(d=>d.Type!=JTokenType.String || !System.Text.RegularExpressions.Regex.IsMatch((string)d,@"\A[0-9a-f]{64}\z")) ||
                !System.Text.RegularExpressions.Regex.IsMatch((string)ticket["handoff_id"],@"\A[0-9a-f]{32}\z"))
                throw new IOException("owner_ticket_invalid");
            long expiry=(long)ticket["expires_at"], remaining=expiry-DateTimeOffset.UtcNow.ToUnixTimeSeconds();
            if(remaining<=0 || remaining>3600)throw new IOException("owner_expired");
            OwnerPid=(int)ticket["owner_pid"];restoreHandoff=(string)ticket["handoff_id"];runExpiry=expiry;runProject=project;
            remoteHandoff=(bool)ticket["remote_handoff"];localCodex=(bool)ticket["local_codex"];
            return remaining;
        }
        // Cancellation validates routing metadata but never requests Unity admission.
        internal void PrepareReloadCancellation(JObject ticket,string project,Func<Task> close)
        {
            if(used || disposed)throw new InvalidOperationException("owner_single_use");
            used=true;LoadReloadTicket(ticket,project);disconnect=close;reloadEnabled=true;
            armedTicket=(JObject)ticket.DeepClone();detached=true;
        }
        // Ticket contains non-secret routing/integrity metadata, never a grant.
        // The original surviving owner must authenticate this same OS Editor and
        // return its still-live transfers; no authority is loaded from SessionState.
        internal async Task<JArray> ReattachAsync(JObject ticket, string project,
            Func<Uri,string,byte[],Task<bool>> connect, Func<Task> close)
        {
            if(used || disposed)throw new InvalidOperationException("owner_single_use");
            used=true;restored=true;restoring=true;reloadEnabled=true;disconnect=close;
            try
            {
                long remaining=LoadReloadTicket(ticket,project),expiry=runExpiry;var digests=(JArray)ticket["digests"];
                reloadPeer=new EditorPeerChannel.HeldPeer(OwnerPid,(long)ticket["created"]);
                reloadChannel=await EditorPeerChannel.ConnectAsync((string)ticket["address"],reloadPeer,remaining,System.Threading.CancellationToken.None);
                var request=new JObject{["kind"]="resume",["version"]=1,["project"]=project,["handoff_id"]=restoreHandoff};
                var response=Parse(Encoding.UTF8.GetString(await reloadChannel.ExchangeAsync(Encoding.UTF8.GetBytes(request.ToString(Newtonsoft.Json.Formatting.None)),20,System.Threading.CancellationToken.None)));
                if(!response.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(new[]{"handoff_id","kind","transfers","unity_binding"}) ||
                    (string)response["kind"]!="reattach" || (string)response["handoff_id"]!=restoreHandoff ||
                    !(response["transfers"] is JArray transfers) || transfers.Count!=digests.Count || !(response["unity_binding"] is JObject material))
                    throw new IOException("owner_resume_invalid");
                for(int i=0;i<transfers.Count;i++)
                {
                    if(transfers[i].Type!=JTokenType.String)throw new IOException("owner_transfer_invalid");
                    using(var hash=SHA256.Create())
                        if(BitConverter.ToString(hash.ComputeHash(new UTF8Encoding(false,true).GetBytes((string)transfers[i]))).Replace("-","").ToLowerInvariant()!=(string)digests[i])
                            throw new IOException("owner_transfer_changed");
                }
                if(!material.Properties().Select(p=>p.Name).OrderBy(x=>x).SequenceEqual(new[]{"endpoint","expires_at","pin","unity_bearer"}) ||
                    material["expires_at"].Type!=JTokenType.Integer || (long)material["expires_at"]!=expiry ||
                    new[]{"endpoint","pin","unity_bearer"}.Any(k=>material[k].Type!=JTokenType.String))throw new IOException("owner_material_invalid");
                var uri=new Uri((string)material["endpoint"],UriKind.Absolute);
                string pin=(string)material["pin"],bearer=(string)material["unity_bearer"];
                if(uri.Scheme!="wss" || uri.Host!="127.0.0.1" || uri.Port<1 || uri.AbsolutePath!="/hub/plugin" || uri.Query!="" || uri.Fragment!="" || uri.UserInfo!="" ||
                    pin.Length!=64 || pin.Any(ch=>!Uri.IsHexDigit(ch)) || bearer.Length<32 || bearer.Length>8192 ||
                    bearer.Any(ch=>!(char.IsLetterOrDigit(ch)||ch=='.'||ch=='_'||ch=='-')))throw new IOException("owner_material_invalid");
                byte[] bytes=Enumerable.Range(0,32).Select(i=>Convert.ToByte(pin.Substring(i*2,2),16)).ToArray();
                material.RemoveAll();
                if(stopping || !await connect(uri,bearer,bytes))throw new IOException("owner_connect_refused");
                bearer=null;
                monitor=MonitorRestoredAsync(expiry);
                // Ready remains false: local gates must stage/revalidate and commit.
                return (JArray)transfers.DeepClone();
            }
            catch
            {
                restoring=false;Ready=false;CloseReloadControl();
                if(disconnect!=null)await disconnect();
                return null;
            }
        }
        async Task MonitorRestoredAsync(long expiry)
        {
            while(!stopping && reloadPeer!=null && reloadPeer.Alive && DateTimeOffset.UtcNow.ToUnixTimeSeconds()<expiry)await Task.Delay(20);
            if(!stopping && !detached){Ready=false;restoring=false;CloseReloadControl();if(disconnect!=null)await disconnect();}
        }
        async Task StopRestoredAsync(JObject firstRequest = null)
        {
            try
            {
                var result=Parse(Encoding.UTF8.GetString(await reloadChannel.ExchangeAsync(Encoding.UTF8.GetBytes((firstRequest??new JObject{["kind"]="stop"}).ToString(Newtonsoft.Json.Formatting.None)),12,System.Threading.CancellationToken.None)));
                var timer=Stopwatch.StartNew();
                while(reloadPeer.Alive && timer.Elapsed.TotalSeconds<12)await Task.Delay(20);
                ObserveTerminal(result, false);
                CleanupComplete=!reloadPeer.Alive && StoppedReceipt(result);
            }
            catch{CleanupComplete=false;}
            finally{CloseReloadControl();if(disconnect!=null)await disconnect();}
        }
        internal async Task<JObject> RequestReloadControlAsync(JObject request)
        {
            if((!Ready && !restoring) || stopping || reloadChannel==null ||
                (restoring && ((string)request?["kind"]!="commit" || (string)request?["handoff_id"]!=restoreHandoff)))
                throw new InvalidOperationException("owner_control_unavailable");
            try
            {
                var bytes=Encoding.UTF8.GetBytes(request.ToString(Newtonsoft.Json.Formatting.None));
                var reply=Parse(Encoding.UTF8.GetString(await reloadChannel.ExchangeAsync(bytes,60,System.Threading.CancellationToken.None)));
                if(restoring && !stopping)
                {
                    if(reply.Count!=2 || (string)reply["kind"]!="committed" || (string)reply["handoff_id"]!=restoreHandoff)throw new IOException("owner_commit_changed");
                    restoring=false;Ready=true;
                }
                if(!Ready || stopping)throw new IOException("owner_control_stopped");
                return reply;
            }
            catch {Ready=false;await StopAsync();throw;}
        }
        void CloseReloadControl()
        {
            reloadChannel?.Dispose();reloadChannel=null;
            reloadPeer?.Dispose();reloadPeer=null;
        }
        internal Task StopAsync() => stopTask ?? (stopTask = StopCoreAsync());
        async Task StopCoreAsync()
        {
            Ready = false; stopping = true;
            if(detached)
            {
                try
                {
                    long left=runExpiry-DateTimeOffset.UtcNow.ToUnixTimeSeconds();
                    if(left<=0)throw new IOException("owner_expired");
                    reloadPeer=new EditorPeerChannel.HeldPeer(OwnerPid,(long)armedTicket["created"]);
                    reloadChannel=await EditorPeerChannel.ConnectAsync((string)armedTicket["address"],reloadPeer,left,System.Threading.CancellationToken.None);
                    await StopRestoredAsync(new JObject{["kind"]="cancel",["version"]=1,["project"]=runProject,["handoff_id"]=(string)armedTicket["handoff_id"]});
                }
                catch{CleanupComplete=false;CloseReloadControl();if(disconnect!=null)await disconnect();}
                return;
            }
            if(restored){await StopRestoredAsync();if(monitor!=null)await monitor;return;}
            try
            {
                if (process != null && !process.HasExited)
                { await process.StandardInput.WriteAsync("stop\n"); await process.StandardInput.FlushAsync(); process.StandardInput.Close(); }
            }
            catch { }
            if (starting != null) { try { await starting; } catch { } }
            try
            {
                if (monitor != null)
                {
                    if (await Task.WhenAny(monitor,Task.Delay(12000)) != monitor) Terminate();
                    await monitor;
                }
                else if (starting == null && disconnect != null) await disconnect(); // Failed startup already disconnected.
            }
            finally
            {
                // Keep the failure latch, not the redirected streams of a dead child.
                // Never discard the handle to a supervisor whose exit is uncertain.
                if (process != null && OwnerPid > 0 && process.HasExited) ReleasePipeProcess();
            }
        }
        void ReleasePipeProcess()
        {
            process.StandardInput.Dispose(); process.StandardOutput.Dispose(); process.StandardError.Dispose();
            process.Dispose(); process = null;
        }
        static async Task DrainAsync(StreamReader reader)
        {
            char[] buffer = new char[512];
            while (await reader.ReadAsync(buffer,0,buffer.Length) != 0) { }
        }
        static async Task<string> ReadLineAsync(StreamReader reader, double seconds)
        {
            var text = new StringBuilder(); char[] ch = new char[1];
            Task deadline = Task.Delay(TimeSpan.FromSeconds(seconds));
            while (text.Length <= 16384)
            {
                var read = reader.ReadAsync(ch,0,1);
                if (await Task.WhenAny(read,deadline) != read) throw new TimeoutException("owner_pipe_timeout");
                if (await read == 0) throw new IOException("owner_pipe_closed");
                if (ch[0]=='\n') return text.ToString();
                text.Append(ch[0]);
            }
            throw new IOException("owner_pipe_oversize");
        }
        static JObject Parse(string line) => JObject.Parse(line,
            new JsonLoadSettings {DuplicatePropertyNameHandling=DuplicatePropertyNameHandling.Error});
        static string Quote(string value)
        {
            if (value.IndexOfAny(new[] {'\0','\r','\n'}) >= 0) throw new ArgumentException("owner_argument_invalid");
            var text = new StringBuilder("\""); int slashes = 0;
            foreach(char ch in value)
            {
                if(ch=='\\') { slashes++; continue; }
                text.Append('\\',ch=='"' ? slashes*2+1 : slashes); text.Append(ch); slashes=0;
            }
            return text.Append('\\',slashes*2).Append('"').ToString();
        }
        void Terminate()
        {
            // A restored object never signals a PID or starts a replacement owner.
            // Closing the authenticated channel revokes the original surviving run.
            if(detached || restored){CloseReloadControl();return;}
            try
            {
                if (process == null || process.HasExited) return;
                // EOF reaches the owned supervisor even while Unity's main thread
                // cannot run continuations during domain reload. Let it delete its
                // probe session and close its exact runtime owner before exiting.
                process.StandardInput.Close();
                if (process.WaitForExit(12000)) return;
                // Windows has the verified kill-on-close runtime Job. Linux has
                // no equivalent supervisor-crash promise; never orphan it by Kill.
                if (Environment.OSVersion.Platform == PlatformID.Win32NT)
                { process.Kill(); process.WaitForExit(3000); }
                CleanupComplete = false;
            }
            catch { CleanupComplete = false; }
        }
        public void Dispose()
        {
            if(disposed)return; disposed=true; stopping=true; Ready=false;
            Terminate(); CloseReloadControl(); process?.Dispose();
        }
    }
}
