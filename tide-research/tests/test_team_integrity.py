"""Validate R8's inventory, including the archived R3 files, across Git EOL settings."""
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
RESULTS = ROOT / "tide-research/benchmarks/integration/results"


def check(path, digest):
    data = (ROOT / path).read_bytes()
    if sha256(data).hexdigest() != digest and Path(path).suffix in {".py", ".json", ".md"}:
        data = data.replace(b"\r\n", b"\n")
    assert sha256(data).hexdigest() == digest, path
    return data


def test_frozen_research_inputs():
    frozen = json.loads((RESULTS / "r8-frozen-inputs.json").read_bytes())
    for path, digest in frozen["selected_input_sha256"].items():
        check(path, digest)
    with ZipFile(RESULTS / "r3-frozen-artifacts.zip") as archive:
        for name, digest in frozen["r3_archive_entries_sha256"].items():
            assert sha256(archive.read(name)).hexdigest() == digest
        for path, entry in frozen["source_manifest_checks"].items():
            data = archive.read(path.split("::")[1]) if "::" in path else check(path, entry["manifest_sha256"])
            manifest = json.loads(data)
            sources = next(manifest[k] for k in ("source_sha256", "source_hashes", "files_sha256") if k in manifest)
            assert len(sources) == entry["verified_entries"]
            for file, digest in sources.items():
                check(file, digest)
