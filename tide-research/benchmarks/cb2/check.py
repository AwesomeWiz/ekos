from profile_cb import *
base=Path(tide.__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)/"tide-research"
    for folder in ("tide","migrations","tests"):
        shutil.copytree(base/folder,root/folder)
    shutil.copytree(base.parent/"tide-oracle",Path(tmp)/"tide-oracle")
    patch=here/"identifier.patch"
    if not patch.exists():
        patch.write_text((here/"decode.patch").read_text().split("--- a/tide-research/tide/store_codec.py")[0],newline="\n")
    subprocess.run(["git","apply","--no-index",str(patch)],cwd=tmp,check=True)
    env=dict(os.environ,PYTHONPATH=str(root)+os.pathsep+str(root/"tests")+os.pathsep+os.environ["PYTHONPATH"],
             TIDE_AT01_STRICT="1",TIDE_AT01_STORE="at01_store_adapter:real_store",
             TIDE_AT01_POLICY="at01_policy_adapter:acquire",TIDE_AT01_ORACLE=str(base.parent/"tide-oracle/oracle_main.py"))
    files=["ledger_store","at01_integration","release","guarded_release","certification_vt","coverage_registry"]
    subprocess.run([sys.executable,"-B","-m","pytest","-p","no:cacheprovider","-q","--tb=short",
                    *[str(root/"tests"/("test_"+f+".py")) for f in files]],env=env,cwd=root,check=True)
