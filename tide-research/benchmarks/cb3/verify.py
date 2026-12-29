"""Offline paired-score and manuscript input integrity checks."""
from pathlib import Path
import hashlib,json,sys,subprocess
from protocol import groups,root
if not __debug__:raise RuntimeError("enable assertions")
assert hashlib.sha256(json.dumps(list(groups())).encode()).hexdigest()=="85982aafebfba2ef6b03c00001ca442cc0b7d4f303b8d63d5116ccc4ad36119c"
for script in ("report.py","costs.py"):
    subprocess.run([sys.executable,"-B",str(root/script)],check=True)
for line in (root/"manuscript.sha256").read_text().splitlines():
    path=root/line[66:]
    assert hashlib.sha256(path.read_bytes()).hexdigest()==line[:64],path
print("Verified question pin, scorecards and manuscript inputs")
