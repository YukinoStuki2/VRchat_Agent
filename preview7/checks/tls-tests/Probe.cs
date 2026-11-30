using System;
using System.Linq;
using System.Threading.Tasks;
using MCPForUnity.Editor.Services.Transport.Transports;

class Probe
{
    const string Bearer = "fixture.canary-not-a-real-token";
    static void Check(bool value, string label) { if (!value) throw new Exception(label); }
    static async Task Main(string[] args)
    {
        var pin = Enumerable.Range(0, 32).Select(i => Convert.ToByte(args[1].Substring(2*i, 2), 16)).ToArray();
        if (args[2] == "options") {
            var good = new Uri(args[0]);
            void Reject(Uri uri, string token, byte[] digest) {
                try { new CandidateOwnedWebSocketTransportClient(uri, token, digest, (n,p) => null).Dispose(); }
                catch (ArgumentException ex) when (ex.Message == "owned_transport_options_invalid") { return; }
                throw new Exception("invalid bootstrap accepted");
            }
            foreach (string uri in new[] { "ws://127.0.0.1:3000/hub/plugin", "wss://localhost:3000/hub/plugin", "wss://127.1:3000/hub/plugin", "wss://127.0.0.1:443/hub/plugin", args[0]+"?x", args[0]+"#x", args[0].Replace("/hub/plugin", "/a/../hub/plugin"), args[0].Replace("//", "//user@") }) Reject(new Uri(uri), Bearer, pin);
            foreach (string invalid in new[]{"", "bad\r\nheader", "bad\ttoken", "nonascii-\u00ff", "a=b"}) Reject(good,invalid,pin);
            Reject(good,Bearer,new byte[31]);
            using var stopped = new CandidateOwnedWebSocketTransportClient(good,Bearer,pin,(n,p) => null);
            stopped.ForceStop(); Check(!await stopped.StartAsync(), "late start after stop"); return;
        }
        var entered = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var release = new TaskCompletionSource<object>(TaskCreationOptions.RunContinuationsAsynchronously);
        var client = new CandidateOwnedWebSocketTransportClient(new Uri(args[0]), Bearer, pin,
            (name, parameters) => {
                Check(name == "vrchat_agent_dispatch", "unexpected dispatch");
                if (args[2] != "stop-dispatch") return "fixture-result";
                entered.SetResult(true); return release.Task;
            });
        Array.Clear(pin, 0, pin.Length);
        try {
            var starting = client.StartAsync();
            if (args[2] == "stop") {
                Check(await Task.Run(() => Console.ReadLine()) == "stop", "stop signal");
                client.ForceStop();
                await client.StopAsync();
            }
            bool started = await starting;
            if (args[2] == "ok") {
                Check(started, "correct self-signed leaf rejected");
                Check(await Task.Run(() => Console.ReadLine()) == "done", "wire exchange incomplete");
                Check(client.State.SessionId == "private-fixture-session", "missing registration");
            } else if (args[2] == "stop-dispatch") {
                Check(started, "connect before stop"); await entered.Task;
                var cleanup = client.StopAsync();
                try { Check(!client.IsConnected && !cleanup.IsCompleted, "premature cleanup/admission"); }
                finally { release.TrySetResult("late-result"); }
                await cleanup;
            } else if (args[2] == "duplicate-session") {
                Check(started && await Task.Run(() => Console.ReadLine()) == "closed", "wire close incomplete");
                await Task.WhenAll(client.StopAsync(),client.StopAsync());
                Check(!client.IsConnected && !client.State.IsConnected, "closed transport still connected");
            } else {
                Check(!started && !client.IsConnected, "failed open");
                Console.WriteLine("error=" + client.State.Error);
            }
            Check(!await client.StartAsync(), "restarted");
            Check(OwnedFixtureObservation.EndpointReads == 0 && OwnedFixtureObservation.ProjectWrites == 0 &&
                OwnedFixtureObservation.GlobalCalls == 0 && UnityEditor.EditorPrefs.Reads == 0, "shared state accessed");
        } finally { await client.StopAsync(); client.Dispose(); }
    }
}
