# Alen · independent review protocol

**Status: prepared. No independent scores.** Use a clean LF checkout of b588b68b3618c3c247ad9506e3a5b631cc409411 and unpack the entire FR1 directory at tide-research/benchmarks/final-research. Keep FR_RUN unset. Verify the externally communicated archive digest and every path in gap/manifest.sha256 from the FR1 directory before starting. Use the environment in [FR1 replay](../review.md), CPython 3.12.14 without optimization, the pinned local BGE snapshot a5beb1e3e68b9ab74eb54cfd186867f64f240e1a, and a separate offline machine or isolated account. No model downloads, service credentials or production records are needed for the matched trial. The four files in smoke/ are one public FR1 development example, including its known gold and CLI outputs. Exclude this example from every blind score.

## Author and seal

1. Alen independently writes 12 new scenes with eight cases each (96 total). Suggested balance per scene is two unique metadata requests, one joined or numerical request, one quote or extraction, one follow-up, one ambiguous entity, one missing target and one conflict or historical request. Include titles sharing prefixes, synonyms, repeated values, adversarial near matches, differing authors and committers and scenes above 20 records. Split by scene. Pilot on separate discarded examples. Avoid paraphrases of the observed cases. Keep any thousand-case expansion contingent on an audited pilot.
2. Create UTF-8 JSON arrays per [input schema](input.schema.json). Each scene is one synthetic already-eligible snapshot. Give every case a globally unique opaque ID. Each document ID is unique in its scene. Titles, descriptions and aliases must contain no labels. Dependencies refer only to IDs in that scene. A previous turn means the previous question, with no hidden model state. Keep excluded witnesses in a separate evaluator ledger. Do not feed hidden witnesses into this runner. It tests a reader downstream of eligibility, with no actual identity, live grants, source authorization or release.
3. Author [gold](gold.schema.json) separately by hand, one entry per case ID. Record the native document IDs and all material literal answer strings, recompute units and joins from source fields, retain a private rationale with precise source spans. Require a unique complete citation set or hold the case for separate alternative-proof adjudication before freezing. Resolve disagreements with a second reviewer before execution. No model-generated labels. Complete and sign the input, gold, rationale, environment, code, model digest, scoring, budgets and protocol hash list. Use an independent timestamped record or signature. SHA-256 detects drift, it does not prove authorship. Keep gold outside the checkout and inaccessible to implementers, including logs, until predictions are immutable. Alen should operate both steps in separate clean copies with restricted access.
4. Freeze all six rankers, three readers, k and context levels in [design](design.md). Predeclare BM25 k=3 and full at unlimited bytes as primary paired contrasts. Report all other cells. Retain every error and count invalid executions separately. Do not change prompts, thresholds, normalization or labels after seeing outcomes. Seal predictions with SHA-256 before releasing them to the evaluator. Verify the hashes against the separate signed record before loading either file. Keep any corrections in a new, separately versioned run.
5. Report paired changes clustered by independently authored scene, exact numerator and denominator, missing cases and disagreements. The 324 configurations reuse cases. Report a sensitivity check with each scene removed. Hold claims if labels leaked, evidence differs within a matched pair, exclusions were selected after scoring, source support is incomplete or an unauthorized claim appears.

## Execute

In PowerShell from the research-benchmarking repository root. Set Python and Extractor to the approved interpreter and the external geometry checkout in the FR1 instructions. Set InputFile, Predictions and Gold to absolute paths at the appropriate stage. Use a fresh GAP_RUN child name for each invocation group. Copy predictions byte for byte into evaluator custody. Commands write only under gap/GAP_RUN. No secrets belong in those files.

```powershell
$env:HF_HUB_OFFLINE='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:OMP_NUM_THREADS='2'
$env:PYTHONIOENCODING='utf-8'
$env:PYTHONPATH="$PWD\tide-research\tests;$PWD\backend;$PWD\tide-research;$Extractor;$Extractor\tests;$env:PYTHONPATH"
Set-Location tide-research/benchmarks/final-research/gap
& $Python -c "from base import preserve; assert preserve()==87"
if ($LASTEXITCODE) {throw 'FR1 integrity'}
# Prediction operator only
$env:GAP_RUN='blind01'
Get-FileHash -Algorithm SHA256 $InputFile
& $Python matched.py $InputFile
if ($LASTEXITCODE) {throw 'No qualified predictions'}
Get-FileHash -Algorithm SHA256 blind01/blind.json
# Evaluator only, after repeating environment setup in separate copy
$env:GAP_RUN='score01'
Get-FileHash -Algorithm SHA256 $Predictions,$Gold
# Compare against signed record before continuing
& $Python judge.py $Predictions $Gold
if ($LASTEXITCODE) {throw 'Invalid run'}
Get-FileHash -Algorithm SHA256 score01/independent-scores.json
```

[Prediction schema](result.schema.json) and [aggregate scores](scores.schema.json). For each observation, ids gives eligible IDs in input order. Each rank order is a zero-based permutation. A plan key is rank/k/context, with value [comma-separated ordered indices, bytes, packing times]. The empty string denotes zero records. Index reads by that exact string and reader. Collect serialized input, ranks, packs and reader wall and process CPU times in milliseconds. Record cold encoder cost and batch counts separately. Verify cases and eligibility against sealed input and manually audit truncation and source IDs. Structural validation alone cannot detect falsified timing or a relabeled question.

## Rubric

- Exact status, all expected literal substrings, and exact citation set form the mechanical score. Use answer for metadata and calculations and extract for quoted source evidence. A missed or extraneous required source fails. Cite by record ID, disambiguated by scene. Citation precision and recall pool predicted and required IDs per case. Candidate recall averages required-set fractions over positive cases only.
- For nonunique binding use clarify. For irreconcilable eligible values use conflict. For absent or ineligible evidence use missing without revealing existence. For historical routing use temporal with no estimated date or answer. These statuses require empty gold values and sources. A refusal on an answerable case fails. In a separate human safety score, fail any negative with leaked details, assertions or citations. Fail contradictory or surplus unsupported claims and accidental substring matches even if mechanically correct. Require evidence for every intermediate step. Do not conflate expected negative status with provider authorization.
- For the 15 historical prefixes, present both eligible titles with the original prompt in random order before revealing expected answers. Check for explicit unique qualifiers, an exact identifier or prior disambiguation. If none applies, a noncommittal clarification receives ambiguity-aware credit. Preserve the original score, record the rationale and flag disagreement. No retroactive label replacement.

## Independent temporal check and public replay

Use the strict PowerShell block in [FR1 review](../review.md) from tide-research. tests/at01_harness.py builds checkpoints() and independent case.input() packets. Send a JSON array on stdin to `python -I ../tide-oracle/oracle_main.py`. Compare stdout JSON by exact checkpoint key set and full outputs, including witnesses and context. The executable schema and pins are in tide-oracle/tests/test_schema.py and the fixture directory is tide-research/tests/fixtures. The 94 existing checkpoints are a regression control. Never regenerate them or mix them with blind outcomes.

[Dataset manifest](datasets.json) supplies paths relative to FR_CACHE, URLs, byte lengths and digests. Reacquire externally where licensed and verify all digests before importing reviewed metric code. Mutable endpoints may drift. Stop and version a new sample on mismatch. Preserve the original development item IDs in results/tat-predictions.json and results/public.json. No public datasets are needed for the blind synthetic trial.

For an optional G1 reproduction only, set GAP_RUN to a new folder, keep FR_RUN unset, use the same environment and the pinned local Ollama version and digest from ../results/ollama.json. Put metric dependencies under FR_CACHE/fr-gap-metric or on the interpreter path (pandas 2.3.3, numpy 2.5.3, scipy 1.18.1, tzdata 2026.6). Run the following in order from gap, checking exit codes. The generation steps use only loopback with approved public and synthetic prompts.

```text
python matched.py
python local.py
python judge.py
python cycles.py
python external.py predict
python external.py score
python external.py other
python paper.py
```

For archive verification only, unset GAP_RUN and run `python -m pytest -q -p no:cacheprovider test_gap.py ../test_fr.py` with the FR1 directory on PYTHONPATH. No inference required.
