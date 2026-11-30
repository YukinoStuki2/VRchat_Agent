"""Owned TLS readiness observer; no installer, endpoint discovery, or reconnect.

Before the first connection only ECONNREFUSED is retried while the owned child
starts. After TLS admission the SDK connection is single-use. A missing Unity
peer may arrive during startup; after readiness ANY loss revokes readiness.
"""
import asyncio
import hashlib
import ssl
import time


async def observe_runtime(owner, binding, *, stop=None, drain=None, receipt=None, transport_ready=None, startup_timeout=12):
    import httpx
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport
    from fastmcp.exceptions import ToolError
    receipt = {} if receipt is None else receipt
    diagnostics = getattr(binding, 'diagnostics', None)
    def cancelled():
        return binding.cancelled.is_set() or (stop is not None and stop.is_set())
    started = time.monotonic()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=owner.tls.certificate.decode('ascii'))
    deadline = started + startup_timeout
    while not binding.started.is_set():
        if cancelled():return
        if time.monotonic() >= deadline:raise TimeoutError('owned_start_missing')
        await asyncio.sleep(.05)
    while not cancelled():
        if time.monotonic() >= deadline:raise TimeoutError('owned_start_timeout')
        try:
            reader, writer = await asyncio.wait_for(asyncio.open_connection(
                '127.0.0.1',owner.port,ssl=context,ssl_handshake_timeout=2),3)
            try:
                cert = writer.get_extra_info('ssl_object').getpeercert(binary_form=True)
                if hashlib.sha256(cert).hexdigest() != owner.tls.pin:
                    raise PermissionError('owned_server_pin_mismatch')
            finally:
                writer.close()
                await writer.wait_closed()
            break
        except ConnectionRefusedError:
            await asyncio.sleep(.05)
    if cancelled():return
    if transport_ready is not None:transport_ready.set()
    session_id = None
    async def record_response(response):
        nonlocal session_id
        if response.request.method == 'POST' and response.is_success:
            current = response.headers.get('mcp-session-id')
            if current:
                session_id = current
                receipt['session_created'] = True
        if (response.request.method == 'DELETE' and response.status_code == 200
                and session_id is not None and response.request.headers.get('mcp-session-id') == session_id):
            receipt['session_cleanup_confirmed'] = True
    def factory(**kwargs):
        kwargs.update(verify=context,trust_env=False,follow_redirects=False,timeout=httpx.Timeout(3),event_hooks={"response":[record_response]})
        return httpx.AsyncClient(**kwargs)
    transport = StreamableHttpTransport(f'https://127.0.0.1:{owner.port}/mcp',
        headers={'Authorization':'Bearer '+owner.identity.credentials['probe'].token},
        httpx_client_factory=factory)
    async with Client(transport, timeout=3) as client:
        while not cancelled():
            if time.time() >= owner.identity.expires_at:raise TimeoutError('owned_run_expired')
            control=getattr(binding,'reload_control',None)
            if (drain is not None and drain.is_set()) or (control is not None and control.pending()):
                binding.ready.clear()
                await asyncio.sleep(.02)
                continue
            try:
                binding.probe_inflight.set()
                try:result = await client.call_tool('agent_status',{})
                finally:binding.probe_inflight.clear()
            except ToolError as exc:
                if str(exc)=='expected_project_not_connected':
                    if not binding.ready.is_set() and time.monotonic()<deadline:
                        await asyncio.sleep(.1)
                        continue
                    if diagnostics is not None and not cancelled(): diagnostics.fail('PROJECT_NOT_CONNECTED')
                raise
            data = result.data
            # DispatchOwned can refuse an already queued status *before* the owner
            # receives the private stop. Match only its exact denial; never translate
            # malformed status, an SDK error, peer loss, or a later EOF into Stop.
            if (drain is not None and type(data) is dict and data.get('success') is False and
                    data == {'success':False,'code':'owned_local_stop','error':'owned_local_stop'}):
                binding.ready.clear()
                cutoff = time.monotonic() + 3
                while not drain.is_set():
                    if cancelled() or time.monotonic() >= cutoff or time.time() >= owner.identity.expires_at:
                        raise PermissionError('unconfirmed_local_stop')
                    await asyncio.sleep(.02)
                continue  # Hold this SDK session until client close, then observe its DELETE.
            if (type(data) is not dict or data.get('success') is not True
                    # Effect ceilings describe authority, not transport readiness.
                    or type(data.get('data')) is not dict or type(data['data'].get('read_only')) is not bool
                    or data['data'].get('ready', True) is not True
                    or data['data'].get('status') == 'planned_reload_frozen'):
                # Until the owner has a verified suspend/reattach state, a frozen
                # runtime is NOT ready. Never preserve liveness by faking readiness.
                binding.ready.clear()
                if diagnostics is not None and not cancelled(): diagnostics.fail('STATUS_INVALID')
                raise PermissionError('owned_gate_status_invalid')
            if (drain is not None and drain.is_set()) or (control is not None and control.pending()):binding.ready.clear()
            else:
                if diagnostics is not None: diagnostics.advance('AGENT_STATUS_OK')
                binding.ready.set()
            await asyncio.sleep(.2)
