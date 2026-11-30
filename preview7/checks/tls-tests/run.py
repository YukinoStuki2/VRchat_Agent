"""Portable loopback wire regressions. See README.md for prerequisites."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shutil
import socket
import ssl
import struct
import subprocess as sp
import tempfile

HERE = Path(__file__).resolve().parent
GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
CANARY = b'fixture.canary-not-a-real-token'
CASES = ('ok', 'bad-pin', 'redirect', 'bad-accept', 'duplicate', 'extensions', 'oversize', 'stop-tls', 'stop-upgrade', 'timeout', 'plaintext', 'missing-upgrade', 'protocol', 'bad-connection', 'duplicate-session', 'options', 'tcp-refused', 'stop-dispatch')


def build(args, tmp):
    dotnet = shutil.which(args.dotnet) or args.dotnet
    version = sp.check_output([dotnet, '--version'], text=True).strip()
    sdks = sp.check_output([dotnet, '--list-sdks'], text=True).splitlines()
    sdk = Path(next(row.split('[', 1)[1][:-1] for row in sdks if row.startswith(version+' '))) / version
    inputs = [*sorted((args.package/'Editor/OwnedTransport').glob('*.cs')), HERE/'Probe.cs', *sorted((HERE/'support').glob('*.cs'))]
    if args.mono:
        profile = args.profile
        if profile is None:
            profile = Path(shutil.which(args.mono) or args.mono).resolve().parents[1]/'lib/mono/4.5'
        lib = sdk/'Sdks/Microsoft.NET.Sdk/tools/net472/Newtonsoft.Json.dll'
        exe = tmp/'Probe.exe'
        sp.run([dotnet, str(sdk/'Roslyn/bincore/csc.dll'), '-nologo', '-langversion:9', '-nostdlib+', '-out:'+str(exe),
                *['-r:'+str(profile/(n+'.dll')) for n in ('mscorlib', 'System', 'System.Core', 'System.Numerics', 'System.Xml', 'System.Xml.Linq', 'System.Runtime.Serialization')], '-r:'+str(lib), *map(str,inputs)], check=True)
        shutil.copy(lib,tmp)
        return [args.mono, str(exe)]
    for src in inputs:
        shutil.copy(src, tmp)
    (tmp/'Probe.csproj').write_text('<Project Sdk="Microsoft.NET.Sdk"><PropertyGroup><TargetFramework>net8.0</TargetFramework><OutputType>Exe</OutputType></PropertyGroup><ItemGroup><Reference Include="Newtonsoft.Json"><HintPath>$(MSBuildSDKsPath)/../Newtonsoft.Json.dll</HintPath></Reference></ItemGroup></Project>')
    (tmp/'NuGet.Config').write_text('<configuration><packageSources><clear/></packageSources></configuration>')
    sp.run([dotnet,'build','--disable-build-servers','--nologo','-v:q','-p:UseSharedCompilation=false'], cwd=tmp, check=True)
    return [dotnet, str(tmp/'bin/Debug/net8.0/Probe.dll')]


def frame(payload):
    data = json.dumps(payload).encode()
    assert len(data) < 126
    return bytes((0x81,len(data))) + data


def recv_json(f):
    fin, length = f.read(2)
    assert fin == 0x81 and length & 128, 'expected masked client text'
    size = length & 127
    if size == 126:
        size, = struct.unpack('!H', f.read(2))
    assert size < 4096
    mask = f.read(4)
    data = f.read(size)
    assert len(data) == size
    return json.loads(bytes(b ^ mask[i%4] for i,b in enumerate(data)))


def peer(raw, ctx, proc, case, port):
    raw.settimeout(4 if case.startswith('stop-') else 18)
    if case in ('stop-tls', 'plaintext'):
        assert raw.recv(1) == b'\x16', 'expected TLS ClientHello'
        if case == 'stop-tls':
            proc.stdin.write(b'stop\n'); proc.stdin.flush()
        else:
            raw.sendall(b'HTTP/1.1 200 OK\r\n\r\n'); raw.shutdown(socket.SHUT_WR)
        data = bytearray()
        try:
            while chunk := raw.recv(4096): data.extend(chunk)
        except ConnectionResetError: pass
        assert CANARY not in data
        return
    try:
        tls = ctx.wrap_socket(raw, server_side=True)
    except (ssl.SSLError, ConnectionResetError):
        if case != 'bad-pin': raise
        return
    with tls, tls.makefile('rb') as f:
        if case == 'bad-pin':
            try: data = f.read(1)
            except (ssl.SSLError,ConnectionResetError): data = b''
            assert not data, 'application bytes before pin acceptance'
            return
        assert f.readline(256) == b'GET /hub/plugin HTTP/1.1\r\n'
        headers = {}
        for _ in range(32):
            line = f.readline(1024)
            if line == b'\r\n': break
            k,v = line.split(b':',1); k = k.lower()
            assert k not in headers
            headers[k] = v.strip()
        else: raise AssertionError('request headers not terminated')
        assert headers[b'authorization'] == b'Bearer '+CANARY and headers[b'host'] == f'127.0.0.1:{port}'.encode()
        assert headers[b'sec-websocket-version'] == b'13' and len(base64.b64decode(headers[b'sec-websocket-key'],validate=True)) == 16
        assert headers[b'upgrade'].lower() == b'websocket' and headers[b'connection'].lower() == b'upgrade'
        accept = base64.b64encode(hashlib.sha1(headers[b'sec-websocket-key']+GUID).digest())
        reply = b'HTTP/1.1 101 Switching Protocols\r\nConnection: keep-alive, Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: '+accept+b'\r\n'
        if case == 'redirect': reply = b'HTTP/1.1 302 Found\r\nLocation: /forbidden\r\n'
        if case == 'bad-accept': reply = reply.replace(accept, b'wrong')
        if case == 'duplicate': reply += b'Sec-WebSocket-Accept: '+accept+b'\r\n'
        if case == 'missing-upgrade': reply = reply.replace(b'Upgrade: websocket\r\n', b'')
        if case == 'bad-connection': reply = reply.replace(b'keep-alive, Upgrade', b'Upgrade, not a token')
        if case == 'protocol': reply += b'Sec-WebSocket-Protocol: surprise\r\n'
        if case == 'extensions': reply += b'Sec-WebSocket-Extensions: permessage-deflate\r\n'
        if case == 'oversize': reply += b'X-Large: '+b'z'*16384+b'\r\n'
        if case == 'stop-upgrade':
            proc.stdin.write(b'stop\n'); proc.stdin.flush()
        elif case != 'timeout':
            tls.sendall(reply+b'\r\n'+(frame({'type':'registered','session_id':'private-fixture-session'}) if case in ('ok','duplicate-session','stop-dispatch') else b''))
        if case in ('ok', 'duplicate-session', 'stop-dispatch'):
            assert recv_json(f)['type'] == 'register'
            tls.sendall(frame({'type':'ping'})); assert recv_json(f) == {'type':'pong','session_id':'private-fixture-session'}
            if case == 'duplicate-session':
                tls.sendall(frame({'type':'registered','session_id':'second'}))
                assert not f.read(1), 'duplicate registration left socket open'
                proc.stdin.write(b'closed\n'); proc.stdin.flush(); return
            tls.sendall(frame({'type':'execute','id':'denied','name':'execute_anything'}))
            denied = recv_json(f)
            assert denied['id'] == 'denied' and denied['result']['status'] == 'error'
            tls.sendall(frame({'type':'execute','id':'check','name':'vrchat_agent_dispatch'}))
            if case == 'stop-dispatch':
                assert not f.read(1), 'late command result sent after stop'
                return
            assert recv_json(f)['result']['result'] == 'fixture-result'
            proc.stdin.write(b'done\n'); proc.stdin.flush()
        else:
            try: data = f.read(1)
            except (ConnectionResetError,ssl.SSLError): data = b''
            assert not data, 'unexpected bytes after failed upgrade'


def run(cmd, ctx, pin, case):
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',0))
        if case != 'tcp-refused': listener.listen()
        listener.settimeout(6)
        port = listener.getsockname()[1]
        arg = 'stop' if case in ('stop-tls','stop-upgrade') else case
        if case == 'bad-pin': pin = f'{int(pin[:2],16)^1:02x}'+pin[2:]
        with sp.Popen([*cmd, f'wss://127.0.0.1:{port}/hub/plugin', pin, arg], stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.STDOUT) as proc:
            try:
                if case not in ('options','tcp-refused'):
                    raw,_ = listener.accept()
                    with raw: peer(raw, ctx, proc, case, port)
                out,_ = proc.communicate(timeout=5)
            except BaseException:
                try: out,_ = proc.communicate(timeout=1)
                except sp.TimeoutExpired:
                    proc.kill(); out,_ = proc.communicate()
                print(out.decode(errors='replace')); raise
        assert not any(word in out for word in (CANARY, pin.encode(), b'private-fixture-session', b'/fixture/Assets')), 'unsafe log'
        assert proc.returncode == 0, out.decode(errors='replace')
        if case not in ('ok','duplicate-session','stop-dispatch','options'):
            code = {'tcp-refused':'tcp_failed','bad-pin':'pin_mismatch','stop-tls':'cancelled','stop-upgrade':'cancelled','timeout':'timeout','plaintext':'tls_failed'}.get(case, 'upgrade_failed')
            assert b'error=owned_wss_'+code.encode() in out, out
        if case != 'tcp-refused':
            listener.settimeout(.05)
            try: extra,_ = listener.accept()
            except socket.timeout: pass
            else: extra.close(); raise AssertionError('unexpected retry')
    print('PASS', case, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', type=Path, default=HERE.parent/'candidate'); parser.add_argument('--dotnet',default='dotnet')
    parser.add_argument('--mono'); parser.add_argument('--profile',type=Path); parser.add_argument('--case',choices=CASES)
    args = parser.parse_args()
    if not __debug__: raise SystemExit('Do not disable assertions')
    with tempfile.TemporaryDirectory() as td:
        tmp=Path(td); cmd=build(args,tmp); cert=tmp/'cert.pem'; key=tmp/'key.pem'
        sp.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)], check=True, capture_output=True)
        ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(cert,key)
        pin=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
        for case in [args.case] if args.case else CASES: run(cmd,ctx,pin,case)


if __name__=='__main__': main()
