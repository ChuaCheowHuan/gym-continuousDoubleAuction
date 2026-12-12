"""Search the gated predictor's settings with CMA-ES, then judge the best once on episodes the
search never saw (the 11 Dec design, "Predictor + ES-tuned gate").

    python -m cda_rsi.gate_search plan   --out DIR [--set KEY=VALUE ...]
    python -m cda_rsi.gate_search run    --out DIR --workers 6
    python -m cda_rsi.gate_search report --out DIR

Why: the frozen panel v5 predictor has the edge (+0.135% on validation) but trades in markets
that carry no information and loses there (no-harm -0.194%). A public sit-out gate fixed that in
a scratch test on 2026-12-07 (edge +0.130%, no-harm +0.005% at `min_prints` 1.2), but its
threshold was picked on the episodes it was scored on. Here the gate, the threshold and the
sizing are searched on *tuning* episodes, and the official validation episodes are scored once.

The seat is the evaluator's `gated_predictor` (`evaluator/baselines.py`), so every score is an
official record under the evaluator's digest. Nothing trains.

`tune_sets` (default 1) scores each point on several tuning seed sets and averages them;
`fitness_margin` (default the panel's) lets the fitness aim inside the no-harm margin (G3).

`run` has three stages, each resumable (a stopped run replays what is on disk and goes on):

1. **search**: CMA-ES over `SPACE` (the unit cube, integers rounded), `popsize` points per
   generation, until `budget` evaluations, on the validation regimes and opponents with the
   panel's `base_seed` replaced by `tune_base_seed` (its own namespace, never a ledger salt's).
   Fitness is the L2 searches' (`l0.search.fitness`): edge - penalty x max(0, -margin -
   no_harm), less `idle_penalty` under `min_trades` trades per episode. Every evaluation is a
   line of `evals.jsonl`; CMA-ES with the same seed asks the same points after the same
   answers, so a restart re-asks and evaluates only what is missing.
2. **holdout**: the best searched point (highest fitness, then earliest) on the official
   validation episodes, with passive and random, through the sanity gate (`sanity_gate.decide`)
   plus the candidate rule (edge >= `min_edge`, no-harm >= -margin). Beside it, on the same
   episodes: the ungated predictor of 2026-12-10, the 2026-12-07 hand gate, and the best point
   with its gate open (`min_prints` 0, `warmup` 0, `persist` 1), which shows what the gate adds.
3. **replicate**, only after a holdout pass: the gate again on `replicates` fresh seed sets
   (the ledger's own salts, the next ones unused on this panel version), at the ledger's alpha
   counting this search as one more arm. Replicated means every one passes. The results are
   written in the ledger's replication format; adding them to the ledger is a recorded step
   afterwards (docs/gate_search.md), as is the sealed test, which needs Huan's OK.

`plan` writes `plan.json`, the pre-registration: the settings, the space, the start point, the
rules, the evaluator digest, the model's sha256 and a sha256 over all of it. `run` refuses a
plan that no longer matches (a changed evaluator, model or setting is a new search).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.learner import common

VERSION = 1
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PLAN = "plan.json"
EVALS = "evals.jsonl"
KIND = "gated_predictor"

#: Searched settings: name -> (type, low, high). Integers are rounded after decoding.
SPACE: Dict[str, tuple] = {
    "threshold": ("float", 0.5, 4.0),
    "contracts": ("int", 1, 10),
    "max_position": ("int", 5, 200),
    "gate_window": ("int", 8, 64),
    "min_prints": ("float", 0.0, 3.0),
    "warmup": ("int", 0, 32),
    "persist": ("int", 1, 4),
    "flatten_last": ("int", 0, 128),
}

#: Where CMA-ES starts: the 2026-12-07 hand gate (threshold 2, 5 contracts, 32-step window,
#: 1.2 orders per step, 16-step warm-up, the seats' 200-contract cap), exactly as scored then.
#: Huan widened the cap's range from 5-50 to 5-200 on 2026-12-11, after the smoke run showed a
#: 42-contract cap holding the edge to about +0.05% where the hand gate made +0.13%.
START: Dict[str, Any] = {
    "threshold": 2.0,
    "contracts": 5,
    "max_position": 200,
    "gate_window": 32,
    "min_prints": 1.2,
    "warmup": 16,
    "persist": 1,
    "flatten_last": 0,
}

#: Seats scored beside the best point in the holdout (their own settings; `model` added).
REFERENCES: Dict[str, Dict[str, Any]] = {
    # The ungated predictor scored on 2026-12-10 (edge +0.135%, no-harm -0.194%).
    "predictor_10dec": {"kind": "predictor", "params": {"contracts": 5, "threshold": 2.0}},
    # The scratch gate of 2026-12-07, threshold 1.2 (in-sample: +0.130% / +0.005%).
    "hand_gate_7dec": {
        "kind": KIND,
        "params": {
            "contracts": 5,
            "threshold": 2.0,
            "gate_window": 32,
            "min_prints": 1.2,
            "warmup": 16,
        },
    },
}

DEFAULTS: Dict[str, Any] = {
    "model": "docs/results/panel_v5_20261206/model.json",
    "budget": 200,
    "popsize": 10,
    "sigma0": 0.25,
    "seed": 20261213,
    "tune_salt": 1,
    # Fitness, as S3/S4 (l0.search): edge - penalty * shortfall, less idle_penalty under
    # min_trades trades per episode.
    "penalty": 2.0,
    "min_trades": 5.0,
    "idle_penalty": 0.0005,
    # The candidate rule, as every L2 search: edge >= min_edge and no-harm >= -margin.
    "min_edge": 0.0003,
    "replicates": 5,
    # Added for G3 (2026-12-12), after G2's stress test found its no-harm on the margin itself:
    # score each point on `tune_sets` tuning seed sets (salts tune_salt, tune_salt + 1, ...) and
    # average them, and let the fitness aim inside the margin (`fitness_margin`, e.g. 5e-5 for
    # -0.005%; None = the panel's). The holdout and replication rules keep the panel's margin.
    "tune_sets": 1,
    "fitness_margin": None,
}

#: Settings added after G2's plan, and their values then; at these values they stay out of a
#: plan's settings, so plans written before them still check.
LEGACY: Dict[str, Any] = {"tune_sets": 1, "fitness_margin": None}


# --- the space ------------------------------------------------------------------------------


def encode(point: Mapping[str, Any]) -> np.ndarray:
    return np.array(
        [(float(point[k]) - lo) / (hi - lo) for k, (_, lo, hi) in SPACE.items()], dtype=float
    )


def decode(x: Sequence[float]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for v, (k, (kind, lo, hi)) in zip(x, SPACE.items()):
        val = lo + float(np.clip(v, 0.0, 1.0)) * (hi - lo)
        out[k] = int(round(val)) if kind == "int" else round(val, 4)
    return out


# --- settings and the plan ------------------------------------------------------------------


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    unknown = set(overrides or {}) - set(DEFAULTS)
    if unknown:
        raise KeyError(f"unknown settings {sorted(unknown)}; known: {sorted(DEFAULTS)}")
    cfg = dict(DEFAULTS, **(overrides or {}))
    if int(cfg["tune_salt"]) < 1:
        raise ValueError("tune_salt is 1 or more (0 would be the panel's own seeds)")
    if int(cfg["budget"]) < 1 or int(cfg["popsize"]) < 2:
        raise ValueError("budget >= 1 and popsize >= 2")
    if int(cfg["tune_sets"]) < 1:
        raise ValueError("tune_sets is 1 or more")
    if cfg["fitness_margin"] is not None and float(cfg["fitness_margin"]) < 0:
        raise ValueError("fitness_margin is a margin (>= 0), or None for the panel's")
    return cfg


def tune_salts(cfg: Mapping[str, Any]) -> List[int]:
    first = int(cfg["tune_salt"])
    return list(range(first, first + int(cfg["tune_sets"])))


def model_path(cfg: Mapping[str, Any]) -> str:
    p = str(cfg["model"])
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def tune_base_seed(base_seed: int, salt: int) -> int:
    """The tuning episodes' base seed: its own namespace, so no ledger salt can draw it."""
    state = np.random.SeedSequence([int(base_seed), 0x6A7E, int(salt)]).generate_state(1)[0]
    return int(state) & 0x7FFFFFFF


def tune_panel(panel: Dict[str, Any], salt: int) -> Dict[str, Any]:
    out = copy.deepcopy(panel)
    out["protocol"]["base_seed"] = tune_base_seed(int(panel["protocol"]["base_seed"]), salt)
    out["protocol"]["tuning_salt"] = int(salt)
    return out


def plan_record(cfg: Mapping[str, Any], panel: Optional[Dict[str, Any]] = None) -> Dict:
    from cda_rsi.evaluator import freeze
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel or panel_mod.load_panel()
    body = {
        "version": VERSION,
        "seat": KIND,
        "settings": {k: v for k, v in cfg.items() if k not in LEGACY or v != LEGACY[k]},
        "space": {k: list(v) for k, v in SPACE.items()},
        "start": START,
        "references": REFERENCES,
        "model_sha256": sha256_file(model_path(cfg)),
        "tuning": _tuning_text(cfg, int(panel["protocol"]["base_seed"])),
        "fitness": (
            "edge - penalty * max(0, -margin - no_harm), less idle_penalty when trades per "
            "episode < min_trades"
        )
        + (
            ""
            if cfg["fitness_margin"] is None
            else f"; margin here is fitness_margin {cfg['fitness_margin']}, not the panel's"
        ),
        "holdout_rule": (
            "the best searched point (highest fitness, earliest on ties) on the official "
            "validation episodes passes the sanity gate (vs passive and random, Holm) and has "
            "edge >= min_edge and no_harm >= -margin"
        ),
        "replication_rule": (
            "after a holdout pass only: the sanity gate on `replicates` fresh ledger salts at "
            "the ledger's alpha counting this search as one more arm; replicated = all pass"
        ),
        "sealed_test": "not run by this command; once, with Huan's typed OK",
        "evaluator_digest": freeze.digest(freeze.current()),
        "panel_version": panel.get("version"),
        "no_harm_margin": panel["protocol"].get("no_harm_margin"),
    }
    body["sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()
    return body


def _tuning_text(cfg: Mapping[str, Any], base_seed: int) -> str:
    salts = tune_salts(cfg)
    if len(salts) == 1:
        return (
            "validation regimes and opponents, base_seed "
            f"{tune_base_seed(base_seed, salts[0])} "
            f"(tune_salt {salts[0]}); the official validation seeds are not used"
        )
    seeds = ", ".join(str(tune_base_seed(base_seed, s)) for s in salts)
    return (
        f"validation regimes and opponents on {len(salts)} seed sets, base_seeds {seeds} "
        f"(tune_salt {', '.join(map(str, salts))}), each point the mean of its sets; the "
        "official validation seeds are not used"
    )


def write_plan(out: str, overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    path = os.path.join(out, PLAN)
    if os.path.exists(path):
        raise SystemExit(f"{path} exists: a plan is written once; use a new --out")
    rec = plan_record(settings(overrides))
    common.write_json(rec, path)
    return rec


def check_plan(out: str) -> Dict[str, Any]:
    saved = common.read_json(os.path.join(out, PLAN))
    if saved is None:
        raise SystemExit(f"no {os.path.join(out, PLAN)}: run `plan` first")
    now = plan_record(settings(saved["settings"]))
    if saved.get("sha256") != now["sha256"]:
        changed = sorted(k for k in now if k != "sha256" and now[k] != saved.get(k))
        raise SystemExit(
            f"{out}/{PLAN} does not match what this code would run (changed: {changed}). "
            "A changed plan is a new search: use a new --out."
        )
    return saved


# --- scoring --------------------------------------------------------------------------------


def spec(name: str, kind: str, params: Mapping[str, Any], model: Dict) -> Dict[str, Any]:
    return {"name": name, "kind": kind, "params": dict(params, model=model)}


def slim(rec: Mapping[str, Any]) -> Dict[str, Any]:
    """What the search keeps of an evaluator record."""
    return {
        "status": rec.get("status"),
        "score": rec.get("score"),
        "edge": rec.get("edge_score"),
        "no_harm": rec.get("no_harm_score"),
        "trades": (rec.get("activity") or {}).get("trades"),
        "episodes": rec.get("episodes"),
        "digest": (rec.get("evaluator") or {}).get("digest"),
    }


def objective(res: Mapping[str, Any], cfg: Mapping[str, Any], margin: float) -> Dict:
    from cda_rsi.l0.search import fitness

    if cfg.get("fitness_margin") is not None:
        margin = float(cfg["fitness_margin"])
    ok = res.get("status") == "ok"
    f = (
        fitness(
            res.get("edge"),
            res.get("no_harm"),
            margin,
            cfg["penalty"],
            res.get("trades"),
            cfg["min_trades"],
            cfg["idle_penalty"],
        )
        if ok
        else None
    )
    return dict(res, fitness=f, feasible=f is not None)


def _default_scorer(workers: int) -> Callable[..., Dict[str, Any]]:
    def score(s: Dict[str, Any], panel: Dict[str, Any]) -> Dict[str, Any]:
        from cda_rsi.evaluator.score import score as evaluator_score

        return evaluator_score(s, "validation", workers, panel=panel)

    return score


# --- stage 1: the search --------------------------------------------------------------------


def load_evals(out: str) -> List[Dict[str, Any]]:
    path = os.path.join(out, EVALS)
    if not os.path.exists(path):
        return []
    with open(path) as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _append(out: str, row: Mapping[str, Any]) -> None:
    with open(os.path.join(out, EVALS), "a") as fh:
        fh.write(json.dumps(row, default=float) + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def _mean_of(results: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """One tuning set's result as it is; several averaged (edge, no-harm, trades, score), with
    each set's result kept under `sets`. Any set not ok makes the point not ok."""
    if len(results) == 1:
        return dict(results[0])
    out = dict(results[0])
    if any(r.get("status") != "ok" for r in results):
        out["status"] = next(r.get("status") for r in results if r.get("status") != "ok")
    else:
        for k in ("score", "edge", "no_harm", "trades"):
            vals = [r.get(k) for r in results]
            out[k] = None if any(v is None for v in vals) else float(np.mean(vals))
        out["episodes"] = sum(int(r.get("episodes") or 0) for r in results)
    out["sets"] = [dict(r) for r in results]
    return out


def best(evals: Sequence[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    ok = [e for e in evals if e["result"]["feasible"]]
    if not ok:
        return None
    return dict(max(ok, key=lambda e: (e["result"]["fitness"], -e["n"])))


def search(
    out: str, cfg: Mapping[str, Any], model: Dict, scorer, panel: Dict, margin: float
) -> List[Dict[str, Any]]:
    import cma

    tunings = [tune_panel(panel, salt) for salt in tune_salts(cfg)]
    done = {(e["gen"], e["i"]): e for e in load_evals(out)}
    budget = int(cfg["budget"])

    def get(gen: int, i: int, x: Sequence[float]) -> Dict[str, Any]:
        key = (gen, i)
        point = decode(x)
        if key in done:
            if done[key]["point"] != point:
                raise SystemExit(f"{out}/{EVALS} g{gen} #{i} holds another point: not a replay")
            return done[key]
        res = objective(
            _mean_of([slim(scorer(spec(f"g{gen}m{i}", KIND, point, model), t)) for t in tunings]),
            cfg,
            margin,
        )
        row = {"n": len(done), "gen": gen, "i": i, "x": [float(v) for v in x], "point": point}
        row["result"] = res
        _append(out, row)
        done[key] = row
        print(
            f"[g{gen} #{i}] fitness={res['fitness']} edge={res['edge']} "
            f"no_harm={res['no_harm']} trades={res['trades']} {point}",
            flush=True,
        )
        return row

    es = cma.CMAEvolutionStrategy(
        list(np.clip(encode(START), 0.0, 1.0)),
        float(cfg["sigma0"]),
        {
            "seed": int(cfg["seed"]) + 1,  # cma treats 0 as "draw a seed"
            "bounds": [0.0, 1.0],
            "popsize": int(cfg["popsize"]),
            "verbose": -9,
        },
    )
    gen = 0
    worst: Optional[float] = None
    while len(done) < budget:
        xs = es.ask()
        losses: List[Optional[float]] = []
        for i, x in enumerate(xs):
            if len(done) >= budget and (gen, i) not in done:
                break
            f = get(gen, i, x)["result"]["fitness"]
            if f is not None:
                worst = -f if worst is None else max(worst, -f)
            losses.append(None if f is None else -f)
        if len(losses) < len(xs):
            break
        fill = (worst if worst is not None else 0.0) + 1.0
        es.tell(xs, [fill if v is None else v for v in losses])
        gen += 1
    return sorted(done.values(), key=lambda e: e["n"])


# --- stages 2 and 3: holdout and replication ------------------------------------------------


def _scored(path: str, fn: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
    """A slim gate record cached at `path` (a restart does not score it again)."""
    rec = common.read_json(path)
    if rec is None:
        rec = fn()
        common.write_json(rec, path)
    return rec


def gate_check(
    folder: str, cand: Dict, model: Dict, scorer, panel: Dict, alpha: Optional[float]
) -> Dict[str, Any]:
    """Candidate, passive and random on `panel`'s validation cells, through the sanity gate."""
    from cda_rsi import sanity_gate

    def one(name: str, s: Dict[str, Any]):
        return _scored(
            os.path.join(folder, f"{name}.json"), lambda: sanity_gate._slim(scorer(s, panel))
        )

    base = {n: one(n, s) for n, s in sanity_gate.BASELINES.items()}
    rec = one("candidate", spec("candidate", KIND, cand, model))
    kw = {} if alpha is None else {"alpha": alpha}
    return {"candidate": rec, "baselines": base, "decision": sanity_gate.decide(rec, base, **kw)}


def holdout(out: str, cfg: Mapping[str, Any], top: Dict, model: Dict, scorer, panel: Dict):
    from cda_rsi import sanity_gate

    folder = os.path.join(out, "holdout")
    margin = float(panel["protocol"].get("no_harm_margin") or sanity_gate.NO_HARM_MARGIN)
    point = top["point"]
    g = gate_check(folder, point, model, scorer, panel, None)
    cand = g["candidate"]
    edge = sanity_gate.role_score(cand, "edge")
    nh = g["decision"]["no_harm"] or {}
    no_harm = nh.get("diff")
    rule = (
        edge is not None
        and no_harm is not None
        and edge >= float(cfg["min_edge"])
        and no_harm >= -margin
    )
    refs = dict(REFERENCES)
    refs["best_gate_open"] = {
        "kind": KIND,
        "params": dict(point, min_prints=0.0, warmup=0, persist=1),
    }
    rows = {}
    for name, s in refs.items():
        r = _scored(
            os.path.join(folder, f"ref_{name}.json"),
            lambda s=s, name=name: sanity_gate._slim(
                scorer(spec(name, s["kind"], s["params"], model), panel)
            ),
        )
        rows[name] = {
            "params": s["params"],
            "edge": sanity_gate.role_score(r, "edge"),
            "no_harm": sanity_gate.role_score(r, "no_harm"),
        }
    passed = bool(g["decision"]["passed"]) and bool(rule)
    return {
        "point": point,
        "search_fitness": top["result"]["fitness"],
        "edge": edge,
        "no_harm": no_harm,
        "gate": g["decision"],
        "candidate_rule": bool(rule),
        "passed": passed,
        "references": rows,
    }


def replicate(out: str, cfg: Mapping[str, Any], point: Dict, model: Dict, scorer, panel: Dict):
    from cda_rsi import ledger

    data = ledger.load()
    version = int(panel.get("version") or 0)
    arm = os.path.basename(os.path.abspath(out))
    k = ledger.tried(data, version) + (
        0 if any(a["arm"] == arm for a in ledger.arms_on(data, version)) else 1
    )
    alpha = ledger.FAMILY_ALPHA / max(1, k)
    state_path = os.path.join(out, "replicate", "salts.json")
    salts = common.read_json(state_path)
    if salts is None:
        used = ledger.used_salts(data, version)
        first = (max(used) + 1) if used else 1
        salts = list(range(first, first + int(cfg["replicates"])))
        common.write_json(salts, state_path)
    rows = []
    for salt in salts:
        salted = ledger.salted_panel(panel, salt)
        g = gate_check(
            os.path.join(out, "replicate", f"salt_{salt}"), point, model, scorer, salted, alpha
        )
        d = g["decision"]
        t = d["tests"]
        rows.append(
            {
                "arm": arm,
                "panel_version": version,
                "salt": int(salt),
                "base_seed": salted["protocol"]["base_seed"],
                "arms_tried": k,
                "alpha": alpha,
                "passed": bool(d["passed"]),
                "edge_vs_passive": t["passive"]["diff"],
                "p_vs_passive": t["passive"]["p"],
                "edge_vs_random": t["random"]["diff"],
                "p_vs_random": t["random"]["p"],
                "no_harm": (d["no_harm"] or {}).get("diff"),
                "no_harm_held": bool((d["no_harm"] or {"held": True})["held"]),
                "candidate_ok": bool(d["candidate_ok"]),
                "digest": d["digest"],
                "candidate": {"name": arm, "kind": KIND, "params": dict(point)},
            }
        )
    return {
        "alpha": alpha,
        "arms_tried": k,
        "salts": salts,
        "rows": rows,
        "replicated": all(r["passed"] for r in rows),
    }


# --- run ------------------------------------------------------------------------------------


def run(out: str, workers: int = 4, scorer=None, panel: Optional[Dict] = None) -> Dict:
    """All three stages; returns (and writes) `summary.json`."""
    from cda_rsi import sanity_gate
    from cda_rsi.evaluator import freeze
    from cda_rsi.evaluator import panel as panel_mod

    plan = check_plan(out)
    cfg = settings(plan["settings"])
    freeze.verify()
    panel = panel or panel_mod.load_panel()
    margin = float(panel["protocol"].get("no_harm_margin") or sanity_gate.NO_HARM_MARGIN)
    with open(model_path(cfg)) as fh:
        model = json.load(fh)
    scorer = scorer or _default_scorer(workers)

    evals = search(out, cfg, model, scorer, panel, margin)
    top = best(evals)
    summary: Dict[str, Any] = {
        "plan_sha256": plan["sha256"],
        "evaluations": len(evals),
        "best": top,
        "holdout": None,
        "replication": None,
    }
    if top is not None:
        summary["holdout"] = holdout(out, cfg, top, model, scorer, panel)
        if summary["holdout"]["passed"]:
            summary["replication"] = replicate(out, cfg, top["point"], model, scorer, panel)
    common.write_json(summary, os.path.join(out, "summary.json"))
    return summary


# --- report ---------------------------------------------------------------------------------


def _pct(v: Optional[float]) -> str:
    return "-" if v is None else f"{v:+.4%}"


def report(out: str) -> str:
    plan = common.read_json(os.path.join(out, PLAN)) or {}
    summary = common.read_json(os.path.join(out, "summary.json"))
    evals = load_evals(out)
    lines = [
        f"# Gate search {os.path.basename(os.path.abspath(out))}",
        "",
        f"Plan sha256 `{str(plan.get('sha256'))[:12]}`, evaluator digest "
        f"`{str(plan.get('evaluator_digest'))[:8]}`, model sha256 "
        f"`{str(plan.get('model_sha256'))[:12]}`. {len(evals)} evaluations on the tuning "
        "episodes (fitness = edge - penalty x no-harm shortfall, less the idle penalty).",
        "",
        "## Search, best point per generation",
        "",
        "| gen | fitness | edge | no-harm | trades/ep | point |",
        "|---|---|---|---|---|---|",
    ]
    gens: Dict[int, List[Dict[str, Any]]] = {}
    for e in evals:
        gens.setdefault(e["gen"], []).append(e)
    for g in sorted(gens):
        b = best(gens[g])
        if b is None:
            lines.append(f"| {g} | - | - | - | - | none feasible |")
            continue
        r = b["result"]
        tr = "-" if r.get("trades") is None else f"{r['trades']:.1f}"
        lines.append(
            f"| {g} | {_pct(r['fitness'])} | {_pct(r['edge'])} | {_pct(r['no_harm'])} | {tr} | "
            f"`{json.dumps(b['point'])}` |"
        )
    if summary is None:
        lines += ["", "The run has not finished (no summary.json)."]
        return "\n".join(lines) + "\n"
    h = summary.get("holdout")
    lines += ["", "## Holdout: the official validation episodes, scored once", ""]
    if h is None:
        lines.append("No feasible point: nothing to hold out.")
    else:
        t = h["gate"]["tests"]
        lines += [
            f"Best point `{json.dumps(h['point'])}` (search fitness {_pct(h['search_fitness'])}).",
            "",
            "| seat | edge | no-harm |",
            "|---|---|---|",
            f"| **best point** | {_pct(h['edge'])} | {_pct(h['no_harm'])} |",
        ]
        for name, r in h["references"].items():
            lines.append(f"| {name} | {_pct(r['edge'])} | {_pct(r['no_harm'])} |")
        lines += [
            "",
            f"Sanity gate: {'pass' if h['gate']['passed'] else 'fail'} (vs passive "
            f"{_pct(t['passive']['diff'])}, p {t['passive']['p']:.3g}; vs random "
            f"{_pct(t['random']['diff'])}, p {t['random']['p']:.3g}). Candidate rule "
            f"(edge >= {plan['settings']['min_edge']:.2%}, no-harm >= -margin): "
            f"{'pass' if h['candidate_rule'] else 'fail'}. "
            f"**Holdout {'PASSED' if h['passed'] else 'FAILED'}.**",
        ]
    rep = summary.get("replication")
    lines += ["", "## Fresh-seed replication", ""]
    if rep is None:
        lines.append("Not run (it runs only after a holdout pass).")
    else:
        lines += [
            f"alpha {rep['alpha']:.4g} ({rep['arms_tried']} arms counted).",
            "",
            "| salt | passed | edge vs passive | p | edge vs random | p | no-harm |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in rep["rows"]:
            lines.append(
                f"| {r['salt']} | {'yes' if r['passed'] else 'no'} | "
                f"{_pct(r['edge_vs_passive'])} | {r['p_vs_passive']:.3g} | "
                f"{_pct(r['edge_vs_random'])} | {r['p_vs_random']:.3g} | {_pct(r['no_harm'])} |"
            )
        lines += ["", f"**{'Replicated' if rep['replicated'] else 'Not replicated'}.**"]
    return "\n".join(lines) + "\n"


# --- command line ---------------------------------------------------------------------------


def _parse_set(items: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for item in items:
        k, _, v = item.partition("=")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    p = argparse.ArgumentParser(prog="python -m cda_rsi.gate_search", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan", help="write plan.json (the pre-registration)")
    a.add_argument("--out", required=True)
    a.add_argument("--set", action="append", default=[], help="KEY=VALUE (JSON value)")
    r = sub.add_parser("run", help="search, holdout, replication (resumable)")
    r.add_argument("--out", required=True)
    r.add_argument("--workers", type=int, default=4)
    w = sub.add_parser("report", help="write report.md from what is on disk")
    w.add_argument("--out", required=True)
    args = p.parse_args(argv)
    if args.cmd == "plan":
        rec = write_plan(args.out, _parse_set(args.set))
        print(f"wrote {os.path.join(args.out, PLAN)} sha256 {rec['sha256']}")
    elif args.cmd == "run":
        s = run(args.out, args.workers)
        h = s.get("holdout") or {}
        print(f"done: {s['evaluations']} evaluations, holdout passed={h.get('passed')}")
    else:
        text = report(args.out)
        with open(os.path.join(args.out, "report.md"), "w") as fh:
            fh.write(text)
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
