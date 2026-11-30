using System;
using System.Collections.Generic;
using System.IO;
using System.Net;
using System.Net.Security;
using System.Net.Sockets;
using System.Net.WebSockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using MCPForUnity.Editor.Helpers;

namespace MCPForUnity.Editor.Services.Transport.Transports
{
    public sealed partial class CandidateOwnedWebSocketTransportClient
    {
        readonly object _ownedLock = new object();
        readonly TaskCompletionSource<bool> _abortDone = NewCompletion();
        TaskCompletionSource<bool> _startupDone;
        volatile bool _ownedStopped;
        Socket _ownedTcp;
        // Only positive local observations. Shutdown never rewinds them and a peer
        // close/cancellation is not evidence of the first cause of a failed start.
        private volatile string _lastConfirmedStage, _firstStartError;
        public string LastConfirmedStage => _lastConfirmedStage;
        public string FirstStartError => _firstStartError;

        static TaskCompletionSource<bool> NewCompletion() =>
            new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);

        static bool IsBearerToken(string token)
        {
            bool padding = false;
            foreach (char ch in token)
            {
                if (ch == '=') { padding = true; continue; }
                if (padding || !(ch >= 'a' && ch <= 'z' || ch >= 'A' && ch <= 'Z' ||
                    ch >= '0' && ch <= '9' || "-._~+/".IndexOf(ch) >= 0)) return false;
            }
            return token.Length > 0 && token[0] != '=';
        }

        bool MatchesLeaf(X509Certificate leaf)
        {
            if (leaf == null) return false;
            using var sha = SHA256.Create();
            var digest = sha.ComputeHash(leaf.GetRawCertData());
            int diff = 0;
            for (int i = 0; i < digest.Length; ++i) diff |= digest[i] ^ _ownedPin[i];
            return diff == 0;
        }

        // Mono's managed ClientWebSocket creates SslStream without forwarding the
        // options callback. Own TLS and the HTTP upgrade; use framework WS framing.
        async Task<bool> StartPinnedAsync()
        {
            CancellationToken lifetime;
            lock (_ownedLock)
            {
                if (_ownedStopped) return false;
                _endpointUri = _ownedEndpoint;
                _lifecycleCts = new CancellationTokenSource();
                lifetime = _lifecycleCts.Token;
                _startupDone = NewCompletion();
            }
            string stage = "owned_wss_tcp_failed";
            int pinVerdict = 0;
            WebSocket ws = null;
            SslStream tls = null;
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(lifetime);
            try
            {
                deadline.CancelAfter(TimeSpan.FromSeconds(10));
                Socket tcp;
                lock (_ownedLock)
                {
                    if (_ownedStopped) throw new OperationCanceledException();
                    tcp = _ownedTcp = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
                }
                // Old Mono does not reliably interrupt connect/TLS reads with a token alone.
                using var interrupt = deadline.Token.Register(tcp.Dispose);
                await tcp.ConnectAsync(new IPEndPoint(IPAddress.Loopback, _ownedEndpoint.Port)).ConfigureAwait(false);
                _lastConfirmedStage = "TCP_CONNECTED";
                stage = "owned_wss_tls_failed";
                tls = new SslStream(new NetworkStream(tcp, ownsSocket: true), false, (_, leaf, chain, errors) =>
                {
                    bool match = MatchesLeaf(leaf);
                    Interlocked.Exchange(ref pinVerdict, match ? 1 : -1);
                    return match;
                });
                await tls.AuthenticateAsClientAsync("127.0.0.1", null, SslProtocols.Tls12, false).ConfigureAwait(false);
                // A successful handshake without proof from this stream is not authority.
                stage = "owned_wss_pin_unconfirmed";
                if (Volatile.Read(ref pinVerdict) != 1 || !tls.IsAuthenticated || !tls.IsEncrypted || !MatchesLeaf(tls.RemoteCertificate))
                    throw new AuthenticationException();
                _lastConfirmedStage = "TLS_PIN_CONFIRMED";
                stage = "owned_wss_upgrade_failed";
                await UpgradeAsync(tls, deadline.Token).ConfigureAwait(false);
                _lastConfirmedStage = "WS_UPGRADED";
                ws = WebSocket.CreateFromStream(tls, false, null, _socketKeepAliveInterval);
                tls = null; // WebSocket now owns the stream.
                lock (_ownedLock)
                {
                    if (_ownedStopped) throw new OperationCanceledException();
                    _socket = ws;
                    ws = null; // Only AbortPinned disposes the published WebSocket.
                }
                stage = "owned_wss_register_failed";
                await SendRegisterAsync(deadline.Token).ConfigureAwait(false);
                deadline.CancelAfter(Timeout.Infinite);
                lock (_ownedLock)
                {
                    deadline.Token.ThrowIfCancellationRequested();
                    if (_ownedStopped) throw new OperationCanceledException();
                    _state = TransportState.Connected(TransportDisplayName, sessionId: "pending", details: _endpointUri.AbsoluteUri);
                    _isConnected = true;
                    StartBackgroundLoops(lifetime);
                }
                return true;
            }
            catch (Exception)
            {
                string error;
                lock (_ownedLock)
                {
                    error = _ownedStopped ? "owned_wss_cancelled" : deadline.IsCancellationRequested ? "owned_wss_timeout" :
                        Volatile.Read(ref pinVerdict) < 0 ? "owned_wss_pin_mismatch" : stage;
                    if (!_ownedStopped) _firstStartError = error;
                    _state = TransportState.Disconnected(TransportDisplayName, error);
                }
                AbortPinned();
                ws?.Dispose(); tls?.Dispose();
                McpLog.Error(error); // Never log the request, peer response, pin, or exception text.
                return false;
            }
            finally { _startupDone.TrySetResult(true); }
        }

        void AbortPinned()
        {
            CancellationTokenSource lifetime;
            WebSocket ws;
            Socket tcp;
            lock (_ownedLock)
            {
                if (_ownedStopped) return;
                _ownedStopped = true;
                _isConnected = false;
                _state = TransportState.Disconnected(TransportDisplayName, _state.IsConnected ? null : _state.Error);
                lifetime = _lifecycleCts; ws = _socket; tcp = _ownedTcp;
            }
            try
            {
                try { lifetime?.Cancel(); }
                finally
                {
                    try { tcp?.Dispose(); }
                    finally { try { ws?.Abort(); } finally { ws?.Dispose(); } }
                }
                _abortDone.TrySetResult(true);
            }
            catch (Exception)
            {
                McpLog.Error("owned_wss_cleanup_failed");
                _abortDone.TrySetException(new IOException("owned_wss_cleanup_failed"));
            }
        }

        async Task StopPinnedAsync()
        {
            AbortPinned();
            await _abortDone.Task.ConfigureAwait(false);
            if (_startupDone != null) await _startupDone.Task.ConfigureAwait(false);
            // Abort never erases these tasks. Concurrent Stop/remote-close callers
            // must all observe actual loop exit, not just a closed socket.
            if (_receiveTask != null) await _receiveTask.ConfigureAwait(false);
            await _ownedDiscovery.ConfigureAwait(false); // actual gate/iterator cleanup, not socket close
            if (_keepAliveTask != null) await _keepAliveTask.ConfigureAwait(false);
            lock (_ownedLock)
            {
                _lifecycleCts?.Dispose(); _lifecycleCts = null;
                _socket = null; _ownedTcp = null;
            }
        }

        async Task UpgradeAsync(SslStream tls, CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            var nonce = new byte[16];
            using (var rng = RandomNumberGenerator.Create()) rng.GetBytes(nonce);
            string key = Convert.ToBase64String(nonce);
            string expected;
            using (var sha = SHA1.Create()) // RFC 6455 accept calculation, not certificate trust.
                expected = Convert.ToBase64String(sha.ComputeHash(Encoding.ASCII.GetBytes(key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11")));
            byte[] request = Encoding.ASCII.GetBytes("GET /hub/plugin HTTP/1.1\r\nHost: " + _ownedEndpoint.Authority +
                "\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key +
                "\r\nAuthorization: Bearer " + _ownedBearer + "\r\n\r\n");
            try { await tls.WriteAsync(request, 0, request.Length, token).ConfigureAwait(false); }
            finally { Array.Clear(request, 0, request.Length); }

            // Never read past CRLFCRLF: the first frame may share the same TLS record.
            byte[] header = new byte[8192];
            for (int n = 0; n < header.Length; n++)
            {
                if (await tls.ReadAsync(header, n, 1, token).ConfigureAwait(false) != 1) break;
                if (n >= 3 && header[n-3] == 13 && header[n-2] == 10 && header[n-1] == 13 && header[n] == 10)
                {
                    if (ValidUpgrade(header, n-3, expected)) return;
                    break;
                }
            }
            throw new InvalidDataException();
        }

        static bool HttpToken(string value)
        {
            if (value.Length == 0) return false;
            foreach (char ch in value)
                if (!char.IsLetterOrDigit(ch) && "!#$%&'*+-.^_`|~".IndexOf(ch) < 0) return false;
            return true;
        }

        static bool HasUpgradeToken(string value)
        {
            bool found = false;
            foreach (string item in value.Split(','))
            {
                string token = item.Trim(' ', '\t');
                if (!HttpToken(token) || token.Equals("close", StringComparison.OrdinalIgnoreCase)) return false;
                if (token.Equals("upgrade", StringComparison.OrdinalIgnoreCase)) found = true;
            }
            return found;
        }

        static bool ValidUpgrade(byte[] buf, int length, string expected)
        {
            for (int i = 0; i < length; i++)
            {
                byte b = buf[i];
                if (b == 13 && i+1 < length && buf[i+1] == 10) { i++; continue; }
                if (b != 9 && (b < 32 || b > 126)) return false;
            }
            var lines = Encoding.ASCII.GetString(buf, 0, length).Split(new[] { "\r\n" }, StringSplitOptions.None);
            if (lines.Length > 65 || !lines[0].StartsWith("HTTP/1.1 101 ", StringComparison.Ordinal)) return false;
            var fields = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 1; i < lines.Length; i++)
            {
                int colon = lines[i].IndexOf(':');
                if (colon <= 0) return false;
                string name = lines[i].Substring(0,colon);
                if (!HttpToken(name) || fields.ContainsKey(name)) return false;
                fields.Add(name, lines[i].Substring(colon+1).Trim(' ', '\t'));
            }
            return fields.TryGetValue("Upgrade", out var u) && string.Equals(u, "websocket", StringComparison.OrdinalIgnoreCase) &&
                fields.TryGetValue("Connection", out var c) && HasUpgradeToken(c) &&
                fields.TryGetValue("Sec-WebSocket-Accept", out var a) && a == expected &&
                !fields.ContainsKey("Sec-WebSocket-Extensions") && !fields.ContainsKey("Sec-WebSocket-Protocol") &&
                !fields.ContainsKey("Transfer-Encoding") && !fields.ContainsKey("Content-Length");
        }
    }
}
