"""Export only reviewed Arnold sources to an ignored isolated import directory."""
from pathlib import Path
from subprocess import check_output

SHA = "4a45e1624f8b9f467373298aa8a5179b4220b4b2"
ROOT = Path(__file__).resolve().parents[3]
TEMPORAL = "d23e97a98b4dda9fb4b55f9a4efa1b42e4b07de2"


def temporal():
    import io
    from zipfile import ZipFile
    data = check_output(["git","archive","--format=zip",TEMPORAL,"tide-research/tide",
                         "tide-research/migrations","tide-research/tests/test_coverage_registry.py",
                         "tide-research/tests/test_maintenance_a2.py","tide-research/tests/issue_examples.py",
                         "tide-research/tests/fixtures"],cwd=ROOT)
    with ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if not name.endswith((".py",".sql",".json")):
                continue
            if ".." in Path(name).parts or not name.startswith("tide-research/"):
                raise ValueError("unexpected path")
            dest=ROOT/".pytest_cache/t2/temporal"/name
            dest.parent.mkdir(exist_ok=True,parents=True)
            if not dest.exists():
                with dest.open("xb") as stream:
                    stream.write(archive.read(name))
            if dest.read_bytes()!=archive.read(name):
                raise ValueError("temporal export changed")


def prepare():
    tree = check_output(["git","ls-tree","-r","--name-only",SHA,"tide-research"],cwd=ROOT)
    for path in tree.decode().splitlines():
        if ("/document_extraction/" in path or path.endswith("requirements-extraction.txt")
                or ("/tests/" in path and path.endswith(".py") and
                    any(word in path for word in ("diagram_", "geometry", "document_", "pdfium_reference")))):
            data = check_output(["git","show",SHA+":"+path],cwd=ROOT)
            dest = ROOT/".pytest_cache/t2/upstream"/path.split("/",1)[1]
            dest.parent.mkdir(exist_ok=True,parents=True)
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write(data)
            if dest.read_bytes() != data:
                raise ValueError("Local export differs from pinned upstream")


if __name__ == "__main__":
    prepare()
    temporal()
