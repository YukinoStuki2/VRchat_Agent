"""Assemble only launcher Python files into a throwaway CI fixture, with frozen input hashes."""
from pathlib import Path
from zipfile import ZipFile
import hashlib,json,subprocess,sys

here=Path(__file__).resolve().parent;source=here.parent
base,out=map(Path,sys.argv[1:]); out.mkdir(exist_ok=False,parents=True)
with base.open('rb') as f:
    if hashlib.file_digest(f,'sha256').hexdigest()!='65da28b3d69519fd58502bd1b7790e1962bae3cae30d6f06e0d42ee1214b3e83':raise ValueError('wrong input package')
changes=json.loads((source/'members.json').read_bytes())
with ZipFile(base) as z:
    for n in z.namelist():
        if not (n.startswith('Runtime~/launcher/') and n.endswith('.py')):continue
        b=z.read(n)
        if n in changes:
            before=hashlib.sha256(b).hexdigest();b=(source/'overlay'/n).read_bytes()
            if changes[n]!={'old':before,'new':hashlib.sha256(b).hexdigest()}:raise ValueError('launcher drift')
        dest=out/n;dest.parent.mkdir(exist_ok=True,parents=True);dest.write_bytes(b)
subprocess.run([sys.executable,'-X','utf8','-IB',here/'test_preflight.py',out],check=True)
