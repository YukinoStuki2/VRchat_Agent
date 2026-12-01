"""Run the product regression on two ZIPs. Reject overlay-only/one-ZIP passes."""
import os
from pathlib import Path
import runpy
import sys

script, base, candidate = map(Path, sys.argv[1:])
required = {base.resolve(strict=True), candidate.resolve(strict=True)}
assert len(required) == 2 and __debug__
seen = set()

def audit(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo"}:
        raise RuntimeError("offline SSH selection test attempted " + event)
    if event == "open" and isinstance(args[0], str) and args[1] == "r":
        path = Path(os.path.abspath(args[0]))
        if path in required:
            seen.add(path)

sys.addaudithook(audit)
sys.argv = [str(script), str(base), str(candidate)]
try:
    runpy.run_path(str(script), run_name="__main__")
except SystemExit as e:
    if e.code not in (None, 0):
        raise
if seen != required:
    raise RuntimeError("test did not read BOTH supplied ZIPs")
print("PASS product regression read the public baseline and recovered candidate")
