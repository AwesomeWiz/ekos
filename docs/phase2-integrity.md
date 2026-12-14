# Frozen inputs and oracle startup

The frozen check accepts the raw bytes or LF after CRLF removal. The local checkout has no repository .gitattributes governing these files. core.autocrlf, core.eol and core.safecrlf were unset. Five recorded digests can be reconstructed by expanding LF to CRLF on the checked-in bytes. The two Python entries do not match that transformation or the examined reachable file revisions. This establishes exact byte differences. It does not establish who produced them or whether measured semantics changed.

Read selected_input_sha256, verified every r3_archive_entries_sha256 member inside r3-frozen-artifacts.zip, parsed each source_manifest_checks manifest (including archive members), and compared its source_sha256, source_hashes or files_sha256 records against the working file and git show HEAD:path. The table lists all mismatches among the examined pairs.
Unique source or selected file/digest pairs: 84

| Path | Expected SHA-256 | Git blob SHA-256 | Matching representation |
|---|---|---|---|
| backend/embeddings/bge_embeddings.py | `7932f2b495b9bbed92ef6483ef28dc34739c511e03186b467336c23c58091ba2` | `fcd87908c4f0482b8598a098f3698799defab6531cc85c3a1bc967a28a4db1f0` | Unresolved |
| backend/vector_db/chroma_service.py | `84347d5e3c6edc50c4e92919ef3c3b0fb5b560149495a66ca29c2df4528986ee` | `f604a501dbd89a617e3cd68d15e903a39011cab4b4cc8cc1aad4591ab936e8c3` | Unresolved |
| tide-research/benchmarks/agents/results/r6-fixtures.json | `de907abf5f0b3d49af0bc32e0f4608038a92323d947fcc8cc41c2eb42c4c0360` | `56696ed44c3a369dca16c002a71037388d01db089d0e8dd2e7e09357c03a4732` | CRLF |
| tide-research/benchmarks/enterprise/results/r7-fixtures.json | `38117d8c1be2fcbe83b9599a9c925906c4beaf377bb025bc30acd56f68861d3f` | `78a41a4a86e4af2e30caebd952e6a4c2e2236c3f35561cf186baaddaf7b92352` | CRLF |
| tide-research/benchmarks/evidence_support/results/r5-fixtures.json | `fc62fa93275ab7bd689360a0f5a1e6f2e8c61fdf011fe432aae301e462dcee0a` | `69102c51e973442c80e49fc1a17f1081a25462814f0c0fe6c89f05d18e26ad95` | CRLF |
| tide-research/benchmarks/integration/results/r8-consolidated.json | `6e3719a63c98bfe1484d1baadaef7a6f8e8fab008a7461007570a1d037cb23da` | `966765f5a6fd89d3307c6bc7dcf7ca1b695cf48498140d6de8a5d81e193ab9d5` | CRLF |
| tide-research/benchmarks/models/results/r4-local-pilot.json | `d5e311f92ea56cd798c6ed84924e843c102fcacc6c88f5c239074e01418193c3` | `65a86c6e3d0e1054b4a946654f91f6f2e29b49884177d86fc1c80000c4aca5d4` | CRLF |

The owner should provide the original two source files, generating commit, interpreter and exact checkout settings. Preserve the frozen inventory and publish any canonicalization policy as a versioned, independently reviewed amendment. The combined suite still fails tests/test_team_integrity.py.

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
