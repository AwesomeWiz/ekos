"""Run versioned routing, simulation or local measured retrieval experiments."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path
from statistics import mean, stdev

from adaptive_planner.contracts import Cost, Route, Status

from . import measured
from .catalog_v1 import VERSION
from .dataset import SPLITS, load_dataset
from .replay import BASELINES, BASE_COST, CAPABILITIES, TARGET_COST, Config, compare_pairs, replay_case, summarize

ROOT = Path(__file__).resolve().parents[3]
UNAVAILABLE = "Validated TIDE A3 provider and approved dispatch contract unavailable."


def _encode(value):
    if isinstance(value, (set, frozenset)):
        return sorted(value)
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"Cannot serialize {type(value).__name__}")


def _json(path, payload):
    path.write_text(json.dumps(payload, indent=2, sort_keys=True, default=_encode) + "\n", encoding="utf-8")


def _jsonl(path, rows):
    with path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, sort_keys=True, default=_encode) + "\n")


def _git(*args):
    result = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)
    return result.stdout.strip() if result.returncode == 0 else None


def _manifest(args, config, cases):
    directory = Path(__file__).parent
    repo_data = [
        ROOT / "tide-research" / package / name
        for package, names in (
            ("adaptive_planner", ("contracts.py", "planner.py", "synthetic.py")),
            ("tide", ("evaluator.py", "issue_evaluator.py", "visibility.py")),
            ("../backend", ("embeddings/bge_embeddings.py", "services/semantic_search_service.py",
                            "vector_db/chroma_service.py")),
        ) for name in names
    ]
    paths = [*directory.glob("*.py"), *repo_data]
    return {
        "dataset": args.dataset, "partition": args.partition, "mode": args.mode,
        "measured_corpus": measured.CORPUS_VERSION if args.mode == "measured" else None,
        "seed": args.seed, "git_commit": _git("rev-parse", "HEAD"),
        "working_tree_has_changes": bool(_git("status", "--porcelain")), "argv": sys.argv[1:],
        "files_sha256": {p.resolve().relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
        "python": platform.python_version(), "platform": platform.platform(), "processor": platform.processor(),
        "logical_cores": os.cpu_count(), "config": asdict(config),
        "strategies": {route.value: asdict(capability) for route, capability in CAPABILITIES.items()},
        "simulated_base_cost": {route.value: asdict(cost) for route, cost in BASE_COST.items()},
        "simulated_per_target_cost": asdict(TARGET_COST), "timing_reserve_multiplier": 1.25,
        "request_budgets": sorted({(*case.query.budget.limit.units, case.query.budget.max_steps,
                                   case.query.budget.max_invocations) for case in cases}),
        "heldout_perturbation_seeds": list(range(args.seed, args.seed + 5)) if args.sensitivity else [],
    }


def _sensitivity(cases, nominal, config):
    variations = {
        "zero-price": replace(config, prices=Cost()), "cpu-heavy": replace(config, prices=replace(config.prices, cpu_ms=16)),
        "wall-heavy": replace(config, prices=replace(config.prices, elapsed_ms=12)),
        "token-heavy": replace(config, prices=replace(config.prices, tokens=5)),
        "vector-utility-plus-100": replace(config, utility_shift=((Route.VECTOR, 100),)),
        "vector-unavailable": replace(config, disabled=config.disabled | {Route.VECTOR}),
        "one-step": replace(config, max_steps=1),
        "two-steps": replace(config, max_steps=2),
    }
    for error in (0.2, 0.5):
        for seed in range(config.seed, config.seed + 5):
            variations[f"timing-error-{error:g}-seed-{seed}"] = replace(config, cost_error=error, seed=seed)
    outputs, outcomes = [], {}
    for name, variation in variations.items():
        rows = [replay_case(case, variation, "adaptive") for case in cases]
        outputs.extend({"variation": name, **row} for row in rows)
        outcomes[name] = {
            **compare_pairs(rows, nominal), "correct": sum(row["correct"] for row in rows),
            "changed_first_route": sum(a["called"][:1] != b["called"][:1] for a, b in zip(rows, nominal, strict=True)),
            "cpu_ms": sum(row["simulated_consumed"]["cpu_ms"] for row in rows),
            "overruns": sum(row["simulated_consumption_overrun"] for row in rows),
        }
    errors = {}
    for error in (0.2, 0.5):
        replicates = [row for name, row in outcomes.items() if name.startswith(f"timing-error-{error:g}-")]
        errors[f"{error:g}"] = {}
        for key in ("changed_first_route", "correct", "cpu_ms", "overruns"):
            samples = [row[key] for row in replicates]
            center = mean(samples)
            # Two-sided t interval for five independent perturbation draws, df=4.
            half_width = 2.776 * stdev(samples) / len(samples) ** 0.5
            errors[f"{error:g}"][key] = {"mean": center, "min": min(samples), "max": max(samples),
                                       "seed_mean_95pct_t_interval": [center - half_width, center + half_width]}
    return {"variations": outcomes, "perturbation_summary": errors}, outputs


def _counterfactuals(adaptive):
    counters = {
        name: sum(row["offline_counterfactual"].get(name) is True for row in adaptive)
        for name in ("unfiltered_ineligible", "no_temporal_filter_ineligible", "no_modality_filter_ineligible",
                     "ignoring_conflict_would_admit")
    }
    thresholds = {}
    for threshold in (0.5, 1.0):
        accepted = []
        for row in adaptive:
            obs = row["offline_counterfactual"]
            if (obs["declared_needs"] and obs["first_batch_in_bounds"] and obs["first_batch_scope_valid"]
                    and not obs["first_batch_conflict"]
                    and obs["first_observed_needs"] / obs["declared_needs"] >= threshold):
                accepted.append((row, obs))
        thresholds[str(threshold)] = {
            "accepted_after_first_batch": len(accepted),
            "wrongly_accepted": sum(
                Status.SUFFICIENT not in row["acceptable"] or obs["first_batch_required_needs"] < obs["required_needs"]
                for row, obs in accepted
            ),
        }
    return {"non_executing": counters, "first_batch_thresholds": thresholds}


def _label_record(case):
    query = case.query
    point = query.point
    return {
        "id": query.query_id, "version": case.version, "family": case.family, "split": case.split,
        "category": case.category, "question": query.question, "answer": query.answer, "intent": query.intent,
        "reasoning": query.reasoning,
        "bound_template": query.exact.query.to_payload() if query.exact else None,
        "snapshot_id": query.exact.snapshot_id if query.exact else None,
        "mapping": asdict(query.exact.mapping) if query.exact and query.exact.mapping else None,
        "temporal": {"valid_at": point.valid_at.isoformat(), "known_epoch": point.known_epoch} if point else None,
        "authorization": asdict(query.authorization), "scope": query.scope, "required_evidence": sorted(
            (asdict(need) for need in query.needs), key=lambda need: (need["name"], need["modality"]),
        ),
        "enabled_capabilities": query.capabilities,
        "available_fixture_routes": (set(CAPABILITIES) | ({Route.FRESH} if case.snapshot else set())) - case.unavailable,
        "applicable_routes": case.allowed_routes, "acceptable_outcomes": case.acceptable,
        "requires_abstention": not case.acceptable & {Status.EXACT, Status.SUFFICIENT},
        "reference_evidence": [asdict(item) for item in case.sources if item.evidence_id in case.qrels],
        "reference_exact": case.expected_exact, "label_origin": case.label_origin, "budget": asdict(query.budget),
    }


def execute(args):
    config = Config(Cost(*args.prices), args.max_steps, args.max_evidence, frozenset(args.disable),
                    tuple((Route(name), int(value)) for name, value in (x.split("=", 1) for x in args.utility_shift)),
                    args.cost_error, args.seed)
    cases = load_dataset(args.dataset, args.partition)
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = _manifest(args, config, cases)
    rows, variations = [], []
    methods = args.baseline or BASELINES
    report = {
        "dataset": args.dataset, "partition": args.partition, "mode": args.mode,
        "unavailable": {"future-tide": UNAVAILABLE}, "dataset_counts": dict(sorted(Counter(case.category for case in cases).items())),
    }
    if args.mode == "measured":
        report["dataset_counts"] = {"vector-document-pilot": len(measured.QUESTIONS)}
        report["unavailable"].update({
            method: "No vetted local measured adapter for this control."
            for method in methods if method not in {"future-tide", "fixed-vector"}
        })
        if "fixed-vector" in methods:
            report["vector_pilot"], rows = measured.run(
                args.output, ROOT, explicit_model=args.model_dir, repeats=args.repeats, seed=args.seed, top_k=args.top_k,
            )
        else:
            report["vector_pilot"] = {"status": "not selected"}
        failures = [row for row in rows if "error" in row or row.get("authorization_violation") or row.get("recall", 1) < 1]
    else:
        by_method = {
            method: [replay_case(case, config, method, routing=args.mode == "routing") for case in cases]
            for method in methods if method != "future-tide"
        }
        rows = [row for per_method in by_method.values() for row in per_method]
        report["methods"] = {method: summarize(items) for method, items in by_method.items()}
        report["by_category"] = {
            method: {category: summarize([row for row in items if row["category"] == category])
                     for category in report["dataset_counts"]} for method, items in by_method.items()
        }
        adaptive = by_method.get("adaptive", [])
        if adaptive:
            report["paired"] = {method: compare_pairs(adaptive, items) for method, items in by_method.items()
                                if method != "adaptive"}
            report["offline_ablations"] = _counterfactuals(adaptive)
        variant_group = {method: [
            row for row in items if row["category"] in {"multi-part", "cross-document"}
        ] for method, items in by_method.items()}
        report["conditional"] = {method: summarize(items) for method, items in variant_group.items() if items}
        if args.sensitivity:
            report["sensitivity"], variations = _sensitivity(cases, adaptive, config)
        _jsonl(args.output / "labels.jsonl", map(_label_record, cases))
        failures = [row for row in rows if not row["correct"] or any(
            value for key, value in row.items() if key.endswith("_violation") or key == "termination_failure"
        )]
    _json(args.output / "manifest.json", manifest)
    _json(args.output / "summary.json", report)
    _jsonl(args.output / "cases.jsonl", rows)
    _jsonl(args.output / "failures.jsonl", failures)
    if variations:
        _jsonl(args.output / "sensitivity-cases.jsonl", variations)
    summary = [f"# {args.mode.capitalize()} benchmark", "", f"Dataset {args.dataset}, partition {args.partition}.", ""]
    if "methods" in report:
        summary += ["| Baseline | Correct / cases | Calls | Simulated consumed CPU ms |",
                    "| --- | ---: | ---: | ---: |"]
        summary.extend(
            f"| {method} | {item['correct']} / {item['cases']} | {item['retrieval_calls']} | "
            f"{(item['simulated_consumed'] or {}).get('cpu_ms', 'omitted')} |"
            for method, item in report["methods"].items()
        )
    else:
        pilot = report["vector_pilot"]
        summary.append(f"Vector pilot **{pilot['status']}**. {pilot.get('reason', '')}")
        if pilot.get("n", 0):
            summary.append(f"{pilot['n']} observations. Recall@{pilot['top_k']} {pilot['recall']:.3f}, top-1 {pilot['top1']:.3f}.")
    summary += ["", f"See cases.jsonl and failures.jsonl for {len(rows)} records and {len(failures)} flagged outcomes.", ""]
    (args.output / "summary.md").write_text("\n".join(summary), encoding="utf-8")
    print("\n".join(summary))
    return report


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", choices=[VERSION], default=VERSION)
    parser.add_argument("--partition", choices=(*SPLITS, "all"), default="heldout")
    parser.add_argument("--mode", choices=("routing", "simulated", "measured"), default="simulated")
    parser.add_argument("--baseline", choices=BASELINES, action="append")
    parser.add_argument("--prices", nargs=4, type=int, default=(4, 2, 1, 20), metavar=("CPU", "WALL", "TOKENS", "INFERENCES"))
    parser.add_argument("--max-steps", type=int, default=4)
    parser.add_argument("--max-evidence", type=int, default=20)
    parser.add_argument("--disable", type=Route, choices=list(Route), action="append", default=[])
    parser.add_argument("--utility-shift", metavar="ROUTE=POINTS", action="append", default=[])
    parser.add_argument("--cost-error", type=float, default=0.0)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--sensitivity", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args(argv)
    if args.sensitivity and (args.mode != "simulated" or (args.baseline and "adaptive" not in args.baseline)):
        parser.error("--sensitivity requires simulated mode with the adaptive baseline")
    if args.mode == "measured" and args.partition != "heldout":
        parser.error("Measured corpus v1 defines a separate heldout pilot only")
    return args


if __name__ == "__main__":
    execute(parse())
