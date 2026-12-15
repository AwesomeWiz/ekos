# Frozen inputs and oracle startup

## Recovery of the original measured bytes

The Ubuntu job at 43fe798 ran Python 3.12.16 and stopped at the first mismatch, r6-fixtures.json, with 226 passed and one failed. The archived Windows manifests contain the digests of the bytes read by the benchmark. Git at the recorded base 3694bc1 stores these source files with LF. The original test permits an exact match or a CRLF-to-LF conversion. LF checkout bytes cannot be converted to the expected CRLF or mixed representation by that rule. The failing run had no uploaded artifacts. [Original Actions run](https://github.com/AwesomeWiz/ekos/actions/runs/49222548689)

Commit fe0aac35b5c318d98cb6645c3219c656de2ae397 restores the measured byte sequences for all seven files. Every replacement passes its pre-existing SHA-256 and produces exactly the prior Git bytes after CRLF-to-LF conversion. The original test, manifest hashes, result values, Git attribute policy and source logic are unchanged. No benchmark regeneration or normative rule change was needed.

| Path | Expected SHA-256 | 43fe798 Git blob SHA-256 | Matching representation |
|---|---|---|---|
| backend/embeddings/bge_embeddings.py | `7932f2b495b9bbed92ef6483ef28dc34739c511e03186b467336c23c58091ba2` | `fcd87908c4f0482b8598a098f3698799defab6531cc85c3a1bc967a28a4db1f0` | Mixed EOL |
| backend/vector_db/chroma_service.py | `84347d5e3c6edc50c4e92919ef3c3b0fb5b560149495a66ca29c2df4528986ee` | `f604a501dbd89a617e3cd68d15e903a39011cab4b4cc8cc1aad4591ab936e8c3` | Mixed EOL |
| tide-research/benchmarks/agents/results/r6-fixtures.json | `de907abf5f0b3d49af0bc32e0f4608038a92323d947fcc8cc41c2eb42c4c0360` | `56696ed44c3a369dca16c002a71037388d01db089d0e8dd2e7e09357c03a4732` | CRLF |
| tide-research/benchmarks/enterprise/results/r7-fixtures.json | `38117d8c1be2fcbe83b9599a9c925906c4beaf377bb025bc30acd56f68861d3f` | `78a41a4a86e4af2e30caebd952e6a4c2e2236c3f35561cf186baaddaf7b92352` | CRLF |
| tide-research/benchmarks/evidence_support/results/r5-fixtures.json | `fc62fa93275ab7bd689360a0f5a1e6f2e8c61fdf011fe432aae301e462dcee0a` | `69102c51e973442c80e49fc1a17f1081a25462814f0c0fe6c89f05d18e26ad95` | CRLF |
| tide-research/benchmarks/integration/results/r8-consolidated.json | `6e3719a63c98bfe1484d1baadaef7a6f8e8fab008a7461007570a1d037cb23da` | `966765f5a6fd89d3307c6bc7dcf7ca1b695cf48498140d6de8a5d81e193ab9d5` | CRLF |
| tide-research/benchmarks/models/results/r4-local-pilot.json | `d5e311f92ea56cd798c6ed84924e843c102fcacc6c88f5c239074e01418193c3` | `65a86c6e3d0e1054b4a946654f91f6f2e29b49884177d86fc1c80000c4aca5d4` | CRLF |

The five JSON files use CRLF for every line terminator. For the two sources the positions below are **one-based**. Each listed line ends with CRLF. Every other line, including each file's last line, ends with LF.

| Historical path | Blob at 3694bc1 | CRLF lines | Digest evidence |
|---|---|---|---|
| backend/embeddings/bge_embeddings.py | 6656cc14047bde886ee764996b19e27d7aef8d45 | 8–22 | R3 measured and simulated manifests, plus the R4 local pilot |
| backend/vector_db/chroma_service.py | 97cd1f46ac7b199c113c47fd34afd283fdf89e45 | 1–19, 24–38, 40–41 | R3 measured and simulated manifests inside r3-frozen-artifacts.zip |

The investigation compared reachable revisions, including the files at the recorded benchmark base, and the original manifest generators' byte hashing. Searching the unchanged lines with different contiguous LF/CRLF runs recovered the exact expected SHA-256 for both sources. The digests authenticate the recovered bytes against the historical inventory. They do not identify the person or editor that produced those endings. Independent release signatures were unavailable.

To reproduce from 43fe798, read the indicated blobs with git cat-file, split their LF-terminated lines, and rejoin with the terminators above. For the JSON manifests, expand each LF to CRLF. Hash the resulting bytes against the original inventory before using them. On the repaired tree ordinary checkout suffices. Git checkout-index with core.autocrlf=false, input and true produced the same seven byte sequences. The existing frozen test then passed. The checkout-mode comparison ran on macOS. A separate hosted Ubuntu workflow verified the repaired tree. Native Windows execution remains unverified.

A direct cross-check on the repaired checkout uses only the Python standard library. Run this from the repository root. It reports exact byte equality to the historical digests without applying any conversion.

```python
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

results = Path("tide-research/benchmarks/integration/results")
inventory = json.loads((results / "r8-frozen-inputs.json").read_bytes())
expected = {p: item["manifest_sha256"] for p, item in inventory["source_manifest_checks"].items()
            if "::" not in p}
with ZipFile(results / "r3-frozen-artifacts.zip") as archive:
    for lane in ("r3-measured", "r3-simulated"):
        name = f"{lane}/manifest.json"
        manifest = archive.read(name)
        assert sha256(manifest).hexdigest() == inventory["r3_archive_entries_sha256"][name]
        hashes = json.loads(manifest)["files_sha256"]
        for path in ("backend/embeddings/bge_embeddings.py", "backend/vector_db/chroma_service.py"):
            assert expected.setdefault(path, hashes[path]) == hashes[path]
assert len(expected) == 7
for path, digest in expected.items():
    assert sha256(Path(path).read_bytes()).hexdigest() == digest, path
print("All seven historical byte digests match")
```

## Independent process

On Homebrew Python 3.14.3, python -I automatically imports the distributor's sitecustomize from the framework standard library. A new --without-pip venv alone reproduces it. With -I -S the module is absent, but adding -S to the oracle test would change the acceptance environment. The ordinary python.org installation can also acquire _distutils_hack via site startup. The following clean python.org 3.13.2 virtual environment passed the original isolated-child check and all 2,849 tests, using the 94 neutral packets. The runner had access to the installed pure-Python pytest tooling. The oracle subprocess uses isolated mode and ignores the parent PYTHONPATH. No oracle or test changes were needed.

```sh
# ROOT is the checkout and STAGE is a disposable export containing independent-packets.json.
VENV=$(mktemp -d)/env
/Library/Frameworks/Python.framework/Versions/3.13/bin/python3 -m venv --without-pip "$VENV"
cd "$STAGE/tide-oracle"
env PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPATH="$ROOT/.venv/lib/python3.14/site-packages" \
  TIDE_RESEARCH_FIXTURES="$STAGE/tide-research/tests/fixtures" \
  TIDE_AT01_PACKETS="$STAGE/independent-packets.json" \
  "$VENV/bin/python" -m pytest --strict-config --strict-markers -p no:cacheprovider -q tests
```

This run supports independent evaluation of the current neutral packets. It gives no guarded-cache, provider-ACL or distributed release certification.
