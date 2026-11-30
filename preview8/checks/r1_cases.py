"""Drive the packaged Codex observer through the real Editor owner, never a native client."""
from contextlib import nullcontext
import threading
from types import SimpleNamespace as NS


def exercise(f, group, codex, case, terminal_lines):
    assert case in ('R1-exit17', 'R1-exit0', 'R1-stop', 'R1-prior')
    clean = case == 'R1-exit0'
    stopping = case == 'R1-stop'
    prior = case == 'R1-prior'
    exit_code = 0 if clean else 17
    ready, earlier, closed = (threading.Event() for _ in range(3))
    emit, serve, fail = f.editor.emit, codex.serve, f.launch.ProducerDiagnostics.fail
    controls = {}; results = []; exits = []

    def observe(frame):
        emit(frame)
        if frame == {'kind':'ready'}: ready.set()

    async def watch_serve(*args, **kwargs):
        controls.update(kwargs)  # forward unchanged, including the real stop and (on G3) collector
        result = await serve(*args, **kwargs)
        results.append(result)
        return result

    def poll():
        if not ready.is_set() or prior and not earlier.is_set(): return None
        stopped = controls['stop'].is_set()
        if stopping and not stopped: return None
        assert controls['started'].is_set() and stopped == stopping
        exits.append(exit_code)
        return exit_code

    def observed_fail(diag, code):
        won = fail(diag, code)
        if code == 'STATUS_INVALID':
            assert won
            earlier.set()
            # The probe worker has classified the real invalid status. Hold its teardown
            # until the Codex observer has handled exit 17, without racing a timer.
            assert closed.wait(3), 'missing Codex close after prior probe error'
        return won

    def close(): closed.set(); return True

    def spawn(argv, env, *, new_console):
        assert new_console and argv == ['fixture-only'] and env == {}
        return NS(poll=poll)

    group.replace(f.editor, 'emit', observe)
    group.replace(codex, 'serve', watch_serve)
    group.replace(codex, '_owner', lambda: NS(alive=lambda:True, close=close, spawn=spawn))
    group.replace(codex, 'profile', lambda *_: nullcontext((['fixture-only'], {})))
    group.replace(codex, 'verify_native', f.AsyncMock(return_value=None))
    if prior: group.replace(f.launch.ProducerDiagnostics, 'fail', observed_fail)
    rc, rows, _ = group.exercise(private=False, runtime_error=False, remote=False,
        codex=True, codex_only=True, stop_on_ready=stopping, terminal_lines=terminal_lines,
        probe=lambda: {} if prior and ready.is_set() else f.VALID)
    assert [r['kind'] for r in rows] == ['unity_binding','ready','stopped']
    assert rows[0]['clients'] == ['codex'] and ready.is_set() and closed.is_set()
    assert exits and set(exits) == {exit_code} and earlier.is_set() == prior
    result, = results
    assert result == dict(code='CODEX_CLOSED' if clean else 'CODEX_EXIT_FAILED',
                          process_cleanup_complete=True, profile_cleanup_complete=True)
    row = rows[-1]
    assert rc == (0 if clean else 1) and row['phase'] == ('stopped' if clean else 'blocked')
    assert row['code'] == ('STOPPED' if clean else 'CODEX_EXIT_FAILED')
    assert type(row['diagnostics_version']) is int and row['diagnostics_version'] == 1
    assert row['last_stage'] == 'AGENT_STATUS_OK' and 'handoff_cleanup_confirmed' not in row
    assert all(row[k] is True for k in ('codex_cleanup_complete','process_cleanup_complete',
                                        'probe_cleanup_complete','probe_session_cleanup_confirmed'))
    # Editor checks the primary cause independently in the emitted bytes AND on screen.
