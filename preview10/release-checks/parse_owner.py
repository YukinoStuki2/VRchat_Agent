"""Scratch editor_owner entry. Exercise packaged parsing/config, stop before ownership."""
import importlib
import json
import os
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from typing import Any

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
owner: Any = importlib.import_module('launcher.packaged_owner')
launch: Any = importlib.import_module('launcher.candidate_launch')

def audit(event, args):
    if event.startswith("socket.") or event in {"subprocess.Popen", "os.system", "os.spawn"}:
        raise RuntimeError("unexpected network or child process in parser fixture")
sys.addaudithook(audit)

class EndOfProjection(Exception): pass
def stop(*args, **kwargs): raise EndOfProjection()
# Only the config projection is live; no real port reservation, SDK or owner creation.
class Port:
    def __enter__(self): return self
    def __exit__(self, *exc): pass
    def bind(self, address): assert address == ("127.0.0.1", 0)
    def getsockname(self): return ("127.0.0.1", 18123)
async def control(*args): return b"start\n"
owner.read_control = control
owner.socket = SimpleNamespace(socket=Port)
for name, attrs in {'owned_run': dict(create_owned_run=stop, supervise_owned=None),
                    'hermes_delivery': dict(deliver=None), 'codex_local': dict(serve=None)}.items():
    module = ModuleType('launcher.' + name)
    module.__dict__.update(attrs)
    sys.modules[module.__name__] = module
configs = []
validate = launch.validate_config
def record(raw):
    config = validate(raw)
    configs.append(config)
    return config
launch.validate_config = record

parse = owner.Parser.parse_args
def capture(parser, *a, **kw):
    parsed = parse(parser, *a, **kw)
    assert parsed.parent_pid == os.getppid() and parsed.client == ["hermes"] and input() == "start"
    try: owner.run(parsed).send(None)  # no event loop, no real sockets
    except EndOfProjection: pass
    else: raise RuntimeError("owner configuration boundary changed")
    launch.validate_config = validate
    [raw] = configs
    data = dict(ssh=raw["ssh"], tunnel=launch.build_commands(raw)[1], handoff=launch.build_handoff_command(raw))
    with Path("parsed.json").open("x", encoding="utf-8") as f: json.dump(data, f)
    # Only a terminal receipt; never a binding/endpoint/credential.
    print(json.dumps(dict(kind="stopped", phase="stopped", process_cleanup_complete=True,
                          probe_cleanup_complete=True, probe_session_cleanup_confirmed=True, handoff_cleanup_confirmed=True)), flush=True)
    raise SystemExit(0)
owner.Parser.parse_args = capture
owner.main()  # the receiver's actual parser declarations; never start the real owner
