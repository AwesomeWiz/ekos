"""Apply only to a temporary copy. Run from GB-2 with the GB-1 imports available."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
import tide

base = Path(tide.__file__).resolve().parents[1]
patch = Path(__file__).resolve().with_name("ledger.patch")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp) / "tide-research"
    for folder in ("tide","migrations"):
        shutil.copytree(base/folder,root/folder,ignore=shutil.ignore_patterns("__pycache__"))
    (root/"tests").mkdir()
    test = "tests/test_ledger_store.py"
    shutil.copyfile(base/test,root/test)
    subprocess.run(["git","apply","--no-index",str(patch)],cwd=tmp,check=True)
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(
        (str(root),str(base/"tests"),str(base),os.environ.get("PYTHONPATH",""))))
    subprocess.run([sys.executable,"-B","-m","pytest","-q","-p","no:cacheprovider",test],
                   cwd=root,env=env,check=True)
