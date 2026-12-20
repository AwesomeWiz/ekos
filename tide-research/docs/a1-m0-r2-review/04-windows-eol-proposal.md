# Proposal · Windows line endings on the frozen AT01 fixtures

For team review, separate from the A1 decisions. Integrity owner: Abhishikth. Review: all four. **Status: proposal. Nothing has been changed.**

## Problem
- On Windows with `core.autocrlf=true`, the four frozen fixtures in `tide-research/tests/fixtures/` are written with CRLF line endings on checkout.
- The independent oracle's strict raw-byte check, `tide-oracle/tests/test_schema.py::test_frozen_at01_fixture_files_are_unmodified`, then fails under `verify_team.py`.
- The committed blobs are correct. They hash exactly to the frozen values `e97b…`, `a3c3…`, `cef1…` and `6063…`, which are also recorded in `r8-frozen-inputs.json`.
- The research-side `test_team_integrity.py` passes only because it falls back to CRLF→LF normalization for `.json`.
- Ubuntu CI is unaffected.

## Proposal
Add four lines to the root `.gitattributes`. They follow its existing purpose: "Retain measured bytes authenticated by the frozen research manifests".

```gitattributes
/tide-research/tests/fixtures/at01-replay-v1.json -text
/tide-research/tests/fixtures/issues-list-count-proposed-v1.json -text
/tide-research/tests/fixtures/issues-resolvers-proposed-v1.json -text
/tide-research/tests/fixtures/ownership-v1.json -text
```

- `whitespace=cr-at-eol` is not needed, because these files contain no CRs.
- No change to fixture contents, expected hashes, tests or `verify_team.py`.
- The strict check stays strict.

## Evidence
Tested on native Windows, CPython 3.13, `core.autocrlf=true`, in throwaway clones of `6fbac88`:

| Clone | Checked-out SHA-256 | CR count | Oracle frozen-fixture test |
|---|---|---|---|
| Without the attribute | `8180…`, `bd7e…`, `39ee…`, `71d1…` | 835 / 900 / 937 / 106 | 1 failed |
| With the attribute | `e97b…`, `a3c3…`, `cef1…`, `6063…` (frozen values) | 0 | 1 passed |

`git status` stays clean in both clones.

## Migration for existing Windows checkouts (tested)
The attribute alone does **not** repair an existing checkout. Git treats the files as unchanged, and `git checkout -- <paths>` leaves them CRLF. Each Windows developer must refresh them once, after pulling the attribute change:

```sh
rm -- tide-research/tests/fixtures/at01-replay-v1.json tide-research/tests/fixtures/issues-list-count-proposed-v1.json \
      tide-research/tests/fixtures/issues-resolvers-proposed-v1.json tide-research/tests/fixtures/ownership-v1.json
git checkout -- tide-research/tests/fixtures/at01-replay-v1.json tide-research/tests/fixtures/issues-list-count-proposed-v1.json \
      tide-research/tests/fixtures/issues-resolvers-proposed-v1.json tide-research/tests/fixtures/ownership-v1.json
```

## Rejected alternatives
- **Normalize CRLF in the oracle test.** This weakens integrity, because it accepts bytes that differ from the frozen ones, and it modifies the independent oracle.
- **Hash Git blobs in `verify_team.py`.** This changes a shared script, and it stops checking the bytes the tests actually load.
- **`core.autocrlf=false` on each machine.** Not reproducible across the team, and broader than needed.
- **Per-developer `.git/info/attributes`.** Acceptable only as a private interim workaround, because it is invisible to everyone else.

## Optional hardening
A research test asserting that `git check-attr text` reports `unset` for the four paths. It would catch later removal of the attribute.
