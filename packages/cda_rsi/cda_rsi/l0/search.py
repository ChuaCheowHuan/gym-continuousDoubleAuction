"""The L2 search: population-based training over D9's recipe, judged by the L0 gate (docs/l2_search.md).

Huan approved the plan on 2026-12-09 (project guide, "Proposal (9 Dec)"): RL only, starting from
D9; a 50-lot position limit in training and in the fitness; a gate-shaped fitness; two-stage
scoring; a small diverse archive; the plan written down before the first run. If the RL-only
searches find nothing within their budget, the next step is the same search started from D5.

What a member is: D9's parts (dial market, regime mix, step charge, end-of-episode charge, the
panel's bots in the no-information markets) with its own point in `SPACE`, plus the
`rsi_poslimit` cap. Member 0 is D9 exactly (with the cap); member 1 is D9 with the privileged
critic; the rest are drawn from `SPACE`.

Each generation:

1. **train** every member `steps_per_gen` more env steps (`parallel` at once), each a
   resumable budgeted run (`learner.budget.train_to_budget`: chunks under the watchdog);
2. **screen**: every member's trainable modules play `screen_episodes` of each validation
   cell's episodes (a quarter of the panel at the default 2 of 8) through the frozen evaluator's
   own episode code, with the cap overlay. Selection only, never evidence;
3. **full score**: the `full_top` best by screen are scored on the whole validation split
   (`evaluator.score`, with the cap overlay);
4. **select**: fitness is the full score's where there is one, else the screen's. The bottom
   `truncation` share copy a top member's weights (gym-CDA `init_weights_from`) and perturb its
   knobs. One member is kept out of replacement each generation (the archive): of the members
   outside the top, the one whose trading (trades per episode) is furthest from the best
   member's, so the population never collapses to one behaviour, such as near-passive.

Fitness (per module, then the mean over a run's modules):

    edge - penalty x max(0, -margin - no_harm)

with `edge` and `no_harm` the evaluator's `edge_score` and `no_harm_score` (mean return over the
edge and no-harm cells, passive scores 0), `margin` the panel's `no_harm_margin` (0.01%) and
`penalty` 10. Example: edge +0.06%, no-harm -0.03% gives 0.06 - 10 x 0.02 = -0.14%.

A member is a **candidate** for replication when two full scores in a row of its lineage have
edge >= `min_edge` (0.03%) and no-harm >= -margin. In-search scores are never evidence: a
candidate is replayed from scratch on fresh seeds and judged at the arms ledger's alpha.

Everything resumes: `search_state.json` is written after each member's training and each score,
and a training run continues from its last checkpoint. Run it under `cda_rsi.runner` (a queue
step that reruns `search run` after a stall, a crash or a reboot).

    python -m cda_rsi.l0.search plan   --out OUT [--set key=value ...]
    python -m cda_rsi.l0.search run    --out OUT [--workers 4]
    python -m cda_rsi.l0.search report --out OUT

`plan` writes `OUT/plan.json`, the pre-registered settings, space and rules; `run` refuses to start
or resume if the plan on disk does not match what the code would run (goalposts do not move).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence

import numpy as np

from cda_rsi.learner import common

STATE = "search_state.json"
PLAN = "plan.json"
VERSION = 1

#: The knobs, each `{"log"|"uniform": [lo, hi]}` or `{"choice": [...]}` (as `learner.menu`).
SPACE: Dict[str, Dict[str, Any]] = {
    "method": {"choice": ["ppo", "ppo_cbp", "ppo_discorl"]},
    "privileged": {"choice": [False, True]},
    "lr": {"log": [1e-5, 2e-4]},
    "entropy_coeff": {"log": [1e-3, 3e-2]},
    "flatten_coeff": {"log": [0.01, 0.3]},
    "flatten_window": {"choice": [32, 64, 128, 256]},
    "bots_share": {"uniform": [0.4, 1.0]},
    "no_info_weight": {"uniform": [0.2, 0.6]},
}

#: D9's own point: gym-CDA's PPO lr and entropy, `rsi_flatten`'s defaults, the bots at 0.8 of
#: the opponent seats in the no-information markets, 3 of the 7 training markets without
#: information.
D9_POINT: Dict[str, Any] = {
    "method": "ppo",
    "privileged": False,
    "lr": 5e-5,
    "entropy_coeff": 0.01,
    "flatten_coeff": 0.02,
    "flatten_window": 64,
    "bots_share": 0.8,
    "no_info_weight": 3 / 7,
}

#: D5's own point (Huan's fallback, 2026-12-10): the `gentle` fine-tuning step and entropy, the
#: default end charge, no bots (D5 trained against the league only), the anchor's 0.2.
D5_POINT: Dict[str, Any] = {
    "method": "ppo",
    "privileged": False,
    "lr": 2e-5,
    "entropy_coeff": 0.003,
    "flatten_coeff": 0.02,
    "flatten_window": 64,
    "bots_share": 0.0,
    "no_info_weight": 3 / 7,
    "anchor_coeff": 0.2,
}

#: The extra knobs of a search from D5: the anchor's weight (`rsi_anchor`'s coeff, the KL to the
#: clone in the dial markets) and the bots' share down to none (D5's own).
D5_SPACE: Dict[str, Dict[str, Any]] = {
    "anchor_coeff": {"log": [0.02, 2.0]},
    "bots_share": {"uniform": [0.0, 1.0]},
}

#: The arms a search can start from, and their start points.
BASES = {"D9": D9_POINT, "D5": D5_POINT}

DEFAULTS: Dict[str, Any] = {
    "population": 6,
    "generations": 10,
    # 50 iterations of 2,048 env steps: 10 generations make the 1M steps of one arm.
    "steps_per_gen": 102_400,
    "chunk_iters": 25,
    "parallel": 3,
    "truncation": 1 / 3,
    "resample": 0.1,
    "perturb_factor": 1.2,
    "screen_episodes": 2,
    "full_top": 2,
    "archive": 1,
    "max_position": 50,
    "penalty": 10.0,
    # A module trading fewer than `min_trades` times per episode loses `idle_penalty` (0 = off).
    "min_trades": 0.0,
    "idle_penalty": 0.0,
    "min_edge": 0.0003,
    "base_seed": 20261209,
    "speed": True,
    "cores": None,
    # Continue a finished search: its folder (relative to OUT, or absolute) and the sha256 of
    # its search_state.json, pinned in the plan so the start cannot change after it is written.
    "start_from": None,
    "start_sha256": None,
    # The arm members are built on: D9 (from scratch) or D5 (the predictor clone, anchored in the
    # dial markets; needs `warm_module`, relative to OUT or absolute, pinned by `warm_digest`, or at the first start when that is None).
    "base_arm": "D9",
    "warm_module": None,
    "warm_digest": None,
    # From D5: from this generation on every member trains with the anchor off (a new run from
    # its own weights), and only anchor-free generations can make a candidate (None: never off).
    "anchor_off_gen": None,
    # The other search of a pre-registered comparison (a D5 search and its from-scratch twin).
    "paired_with": None,
}


# ----------------------------------------------------------------------------- the space


def _draw(dim: Mapping[str, Any], rng: np.random.Generator) -> Any:
    if "log" in dim:
        lo, hi = dim["log"]
        return float(math.exp(rng.uniform(math.log(lo), math.log(hi))))
    if "uniform" in dim:
        lo, hi = dim["uniform"]
        return float(rng.uniform(lo, hi))
    values = list(dim["choice"])
    return values[int(rng.integers(len(values)))]


def space(
    methods: Optional[Sequence[str]] = None, base_arm: str = "D9"
) -> Dict[str, Dict[str, Any]]:
    """`SPACE` with `method` cut to `methods` (the installed ones, by default); from D5, with
    `D5_SPACE`'s knobs too."""
    if base_arm not in BASES:
        raise ValueError(f"base_arm {base_arm!r}: one of {sorted(BASES)}")
    out = copy.deepcopy(SPACE)
    if base_arm == "D5":
        out.update(copy.deepcopy(D5_SPACE))
    out["method"]["choice"] = list(methods if methods is not None else available_methods())
    return out


def available_methods() -> List[str]:
    from cda_rsi.learner import menu

    return [m for m in SPACE["method"]["choice"] if menu.available(m)]


def sample(sp: Mapping[str, Any], rng: np.random.Generator) -> Dict[str, Any]:
    return {k: _draw(sp[k], rng) for k in sorted(sp)}


def perturb(
    sp: Mapping[str, Any], params: Mapping[str, Any], rng: np.random.Generator, factor: float
) -> Dict[str, Any]:
    """Each continuous knob times `factor` or 1/`factor` (kept in range), each choice moved to
    a neighbouring value with probability one half."""
    out = dict(params)
    for k in sorted(sp):
        dim = sp[k]
        if k not in out:
            out[k] = _draw(dim, rng)
        elif "choice" in dim:
            values = list(dim["choice"])
            i = values.index(out[k]) if out[k] in values else 0
            if rng.random() < 0.5:
                i = int(np.clip(i + (1 if rng.random() < 0.5 else -1), 0, len(values) - 1))
            out[k] = values[i]
        else:
            lo, hi = dim.get("log") or dim["uniform"]
            f = factor if rng.random() < 0.5 else 1.0 / factor
            out[k] = float(np.clip(float(out[k]) * f, lo, hi))
    return out


# ----------------------------------------------------------------------------- a member's run


def _enable(over: Dict[str, Any], name: str, settings: Dict[str, Any]) -> None:
    enabled = list(over.get("extensions_enabled", []))
    if name not in enabled:
        enabled.append(name)
    over["extensions_enabled"] = enabled
    over.setdefault("extension_settings", {})[name] = settings


def curriculum_weights(st: Dict[str, Any], no_info_weight: float, bots_share: float) -> None:
    """Set the regime weights (the no-information markets share `no_info_weight`, each market of
    a kind alike) and those markets' opponent mix (the bots share `bots_share`, the league the
    rest), in place."""
    from cda_rsi.curriculum import state as state_mod

    regs = st["regimes"]
    info = [r for r in regs if (r["env"].get("exogenous") or {}).get("enabled")]
    none = [r for r in regs if r not in info]
    if not info or not none:
        raise ValueError("the search needs markets with and without a fundamental")
    for r in info:
        r["weight"] = (1.0 - float(no_info_weight)) / len(info)
    bots = [m["name"] for m in st.get("population", [])]
    for r in none:
        r["weight"] = float(no_info_weight) / len(none)
        if bots:
            mix = [{"member": state_mod.LEAGUE, "weight": 1.0 - float(bots_share)}]
            mix += [{"member": b, "weight": float(bots_share) / len(bots)} for b in bots]
            r["opponent_mix"] = [e for e in mix if e["weight"] > 0]


def resolve(out: str, path: Optional[str]) -> Optional[str]:
    if not path:
        return None
    return path if os.path.isabs(path) else os.path.normpath(os.path.join(out, path))


def anchored(cfg: Mapping[str, Any], gen: int) -> bool:
    """Whether a run starting at generation `gen` trains with the anchor to the clone."""
    if (cfg.get("base_arm") or "D9") != "D5":
        return False
    off = cfg.get("anchor_off_gen")
    return off is None or int(gen) < int(off)


def anchor_off_verified(out: str, member: int, run: int) -> bool:
    """The strict check that a run trained with no anchor: its gym-CDA config does not enable
    `rsi_anchor`, and none of its progress rows carries an `rsi_anchor` metric."""
    from cda_rsi.l0 import anchor

    rdir = os.path.join(out, f"member{member}", f"run{run}")
    cfg = common.read_json(os.path.join(rdir, "train_overrides.json"))
    if not cfg:
        return False
    over = cfg.get("overrides", cfg)
    if anchor.NAME in over.get("extensions_enabled", []) or anchor.NAME in over.get(
        "extension_settings", {}
    ):
        return False
    rows = 0
    for d, _, files in os.walk(os.path.join(rdir, "train")):
        for f in files:
            if f == "progress.jsonl":
                with open(os.path.join(d, f)) as fh:
                    for line in fh:
                        rows += 1
                        if anchor.NAME in line:
                            return False
    return rows > 0


def dir_digest(root: str) -> str:
    """sha256 over the sorted lines `<relative posix path> <sha256 of the bytes>` of every file
    under `root`: pins a cloned module's folder in a plan."""
    lines = []
    for d, _, files in os.walk(root):
        for f in files:
            full = os.path.join(d, f)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            with open(full, "rb") as fh:
                lines.append(f"{rel} {hashlib.sha256(fh.read()).hexdigest()}")
    return hashlib.sha256("\n".join(sorted(lines)).encode()).hexdigest()


def member_overrides(
    params: Mapping[str, Any],
    run_dir: str,
    cfg: Mapping[str, Any],
    init_from: Optional[Mapping[str, str]] = None,
    warm_module: Optional[str] = None,
    anchor_on: bool = True,
) -> Dict[str, Any]:
    """gym-CDA overrides for a member at `params`: D9's, the knobs, the cap, its start."""
    from cda_rsi.curriculum import state as state_mod
    from cda_rsi.l0 import arms, poslimit, privileged
    from cda_rsi.l0 import config as l0config
    from cda_rsi.l0 import flatten, speed
    from cda_rsi.learner import menu

    sp = None
    if cfg.get("speed"):
        sp = speed.preset(cfg.get("cores"), int(cfg["parallel"]))
    base = cfg.get("base_arm") or "D9"
    if base == "D5":
        # D5 plus the panel's bots in the no-information markets, so `bots_share` means what it
        # does from D9 (D5's own point is a share of 0: the league only).
        over = l0config.build_overrides(
            "D5", run_dir, arms.TRAINED, warm_module, speed=sp, extra_parts=["bots_no_info"]
        )
        from cda_rsi.l0 import anchor

        if anchor_on:
            over["extension_settings"][anchor.NAME]["coeff"] = float(params["anchor_coeff"])
        else:
            over["extensions_enabled"].remove(anchor.NAME)
            del over["extension_settings"][anchor.NAME]
    else:
        over = l0config.build_overrides(base, run_dir, arms.TRAINED, speed=sp)
    state_path = over["extension_settings"]["rsi_curriculum"]["state_file"]
    st = common.read_json(state_path)
    curriculum_weights(st, params["no_info_weight"], params["bots_share"])
    state_mod.write(st, state_path)
    over["extension_settings"][flatten.NAME] = {
        "coeff": float(params["flatten_coeff"]),
        "window": int(params["flatten_window"]),
    }
    over["lr"] = float(params["lr"])
    over["entropy_coeff"] = float(params["entropy_coeff"])
    method = menu.ARMS[params["method"]]["overrides"]
    for name in method.get("extensions_enabled", []):
        _enable(over, name, copy.deepcopy(method.get("extension_settings", {}).get(name, {})))
    for key, value in method.items():
        if key not in ("extensions_enabled", "extension_settings"):
            over[key] = copy.deepcopy(value)
    _enable(
        over,
        poslimit.NAME,
        {"max_position": int(cfg["max_position"]), "trained_seats": int(arms.TRAINED)},
    )
    if params["privileged"]:
        _enable(over, privileged.NAME, {})
    if init_from:
        over["init_weights_from"] = dict(init_from)
    over["chkpt_freq"] = int(cfg["chunk_iters"])
    over["chkpt_keep"] = 0
    return over


def _train_member(out: str, L: Dict[str, Any], gen: int, cfg: Mapping[str, Any]) -> str:
    """Train lineage `L` to the end of generation `gen`; return the checkpoint."""
    from cda_rsi import noise_floor
    from cda_rsi.l0 import arms
    from cda_rsi.learner import budget as budget_mod

    rdir = os.path.join(out, f"member{L['id']}", f"run{L['run']}")
    os.makedirs(rdir, exist_ok=True)
    over = member_overrides(
        L["params"],
        rdir,
        cfg,
        L.get("init_from"),
        resolve(out, cfg.get("warm_module")),
        anchor_on=anchored(cfg, int(L["run_start_gen"])),
    )
    config = noise_floor.write_config(over, os.path.join(rdir, "train_overrides.json"))
    seed = int(common.key(f"{cfg['base_seed']}/{L['id']}/{L['run']}") % 100000)
    train_dir = os.path.join(rdir, "train")
    steps = int(cfg["steps_per_gen"]) * (gen + 1 - int(L["run_start_gen"]))
    tier = {"agents": arms.AGENTS, "max_step": arms.MAX_STEP, "iters": int(cfg["chunk_iters"])}
    rows = budget_mod.train_to_budget(
        train_dir,
        seed,
        config,
        budget_mod.Budget(env_steps=steps),
        tier,
        arms.TRAINED,
        int(cfg["chunk_iters"]),
        os.path.join(rdir, "train.log"),
    )
    ckpt = noise_floor.final_checkpoint(train_dir)
    if ckpt is None:
        raise RuntimeError(f"{train_dir}: no checkpoint after training")
    L["_rows"] = rows[-1]
    return ckpt


# ----------------------------------------------------------------------------- scoring


def candidate_spec(checkpoint: str, module: str, max_position: int, label: str) -> Dict[str, Any]:
    from cda_rsi.l0 import poslimit

    return {
        "name": f"{label}:{module}",
        "kind": "module",
        "checkpoint": os.path.abspath(checkpoint),
        "module_id": module,
        "overlay": poslimit.phi(max_position),
    }


def fitness(
    edge: Optional[float],
    no_harm: Optional[float],
    margin: float,
    penalty: float,
    trades: Optional[float] = None,
    min_trades: float = 0.0,
    idle_penalty: float = 0.0,
):
    """edge - penalty x no-harm shortfall, less `idle_penalty` for a module that trades fewer
    than `min_trades` times per episode (so going flat is not the cheapest way out of the
    no-harm penalty; S2's lesson)."""
    if edge is None or no_harm is None:
        return None
    f = float(edge) - float(penalty) * max(0.0, -float(margin) - float(no_harm))
    if float(min_trades) > 0 and (trades is None or float(trades) < float(min_trades)):
        f -= float(idle_penalty)
    return f


def _summarise(records: List[Dict[str, Any]], roles: Mapping[str, str]) -> Dict[str, Any]:
    """Edge and no-harm (mean over each role's cells of the cell's mean return), trades per
    episode, and whether any invariant was hit, from the evaluator's episode records."""
    cells: Dict[tuple, List[float]] = {}
    trades, hit = [], False
    for rec in records:
        lab = rec["labels"]
        seat = rec["seats"][lab["candidate_seat"]]
        cells.setdefault((lab["opponent"], lab["regime"]), []).append(seat["nav_return"])
        trades.append(seat["trades"])
        hit |= any(rec["invariants"]["hits"].values())
    by_role: Dict[str, List[float]] = {"edge": [], "no_harm": []}
    for (_opp, reg), rets in cells.items():
        by_role.setdefault(roles.get(reg, "edge"), []).append(float(np.mean(rets)))
    return {
        "edge": float(np.mean(by_role["edge"])) if by_role["edge"] else None,
        "no_harm": float(np.mean(by_role["no_harm"])) if by_role["no_harm"] else None,
        "trades": float(np.mean(trades)) if trades else None,
        "episodes": len(records),
        "status": "rejected" if hit else "ok",
    }


def screen_module(spec: Dict[str, Any], episodes: int, workers: int) -> Dict[str, Any]:
    """The first `episodes` of every validation cell, through the evaluator's own episodes."""
    from cda_rsi.evaluator import panel as panel_mod
    from cda_rsi.evaluator import score as score_mod

    panel = panel_mod.load_panel()
    tasks = [
        t
        for t in score_mod.tasks_for(spec, panel, "validation")
        if t["labels"]["episode"] < int(episodes)
    ]
    records = panel_mod.run_tasks(tasks, workers)
    roles = {r["name"]: r.get("role", "edge") for r in panel_mod.regimes(panel, "validation")}
    return _summarise(records, roles)


def full_module(spec: Dict[str, Any], workers: int) -> Dict[str, Any]:
    from cda_rsi.evaluator.score import score

    rec = score(spec, "validation", workers)
    trades = rec.get("activity", {}).get("trades")
    return {
        "edge": rec["edge_score"],
        "no_harm": rec["no_harm_score"],
        "trades": trades,
        "episodes": rec["episodes"],
        "status": rec["status"],
        "score": rec["score"],
    }


def score_run(
    checkpoint: str,
    label: str,
    cfg: Mapping[str, Any],
    margin: float,
    stage: str,
    workers: int,
    scorer: Optional[Callable[..., Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Score each trainable module of `checkpoint` (`stage` "screen" or "full"); the run's
    fitness is the mean of its modules' (None if any module broke an invariant)."""
    from cda_rsi import noise_floor

    mods = []
    for module in noise_floor.trainable_modules(checkpoint):
        spec = candidate_spec(checkpoint, module, int(cfg["max_position"]), label)
        if scorer is not None:
            r = scorer(spec, stage)
        elif stage == "screen":
            r = screen_module(spec, int(cfg["screen_episodes"]), workers)
        else:
            r = full_module(spec, workers)
        r = dict(r, module=module)
        r["fitness"] = (
            fitness(
                r["edge"],
                r["no_harm"],
                margin,
                cfg["penalty"],
                r.get("trades"),
                cfg["min_trades"],
                cfg["idle_penalty"],
            )
            if r["status"] == "ok"
            else None
        )
        mods.append(r)
    fits = [m["fitness"] for m in mods]
    ok = bool(mods) and all(f is not None for f in fits)

    def mean(key):
        vals = [m[key] for m in mods if m.get(key) is not None]
        return float(np.mean(vals)) if vals else None

    return {
        "stage": stage,
        "fitness": float(np.mean(fits)) if ok else None,
        "edge": mean("edge"),
        "no_harm": mean("no_harm"),
        "trades": mean("trades"),
        "modules": mods,
    }


# ----------------------------------------------------------------------------- the loop


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown search setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    return out


def initial(
    cfg: Mapping[str, Any],
    sp: Mapping[str, Any],
    out: str = ".",
    module_dirs: Callable[[str], Dict[str, str]] = common.module_dirs,
) -> Dict[str, Any]:
    """Member 0 is D9 (with the cap); member 1 D9 with the privileged critic; the rest drawn.
    With `start_from`, the members are the finished search's last generation instead."""
    if cfg.get("start_from"):
        return continued(cfg, sp, out, module_dirs)
    rng = common.rng(int(cfg["base_seed"]), "search", "init")
    members = []
    for i in range(int(cfg["population"])):
        point = BASES[cfg.get("base_arm") or "D9"]
        if i == 0:
            params = dict(point)
        elif i == 1:
            params = dict(point, privileged=True)
        else:
            params = sample(sp, rng)
        members.append(
            {
                "id": i,
                "params": params,
                "run": 0,
                "run_start_gen": 0,
                "init_from": None,
                "parent": None,
                "history": [],
            }
        )
    return _state(cfg, members)


def _state(cfg: Mapping[str, Any], members: List[Dict[str, Any]], **extra) -> Dict[str, Any]:
    return {
        "version": VERSION,
        "generation": 0,
        "settings": dict(cfg),
        "members": members,
        "log": [],
        "candidates": [],
        **extra,
    }


def sha256_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def continued(
    cfg: Mapping[str, Any],
    sp: Mapping[str, Any],
    out: str,
    module_dirs: Callable[[str], Dict[str, str]] = common.module_dirs,
) -> Dict[str, Any]:
    """The first population of a search that continues a finished one.

    Each member starts from the finished search's member of the same id at its last generation:
    its knobs and its weights (gym-CDA `init_weights_from`). A member whose method is not in this
    search's space takes the knobs and weights of the best allowed member instead (by its last
    fitness), with the knobs perturbed, as a copy in selection would."""
    src = cfg["start_from"]
    src_dir = src if os.path.isabs(src) else os.path.normpath(os.path.join(out, src))
    path = os.path.join(src_dir, STATE)
    if not os.path.exists(path):
        raise SystemExit(f"start_from: no {path}")
    got = sha256_file(path)
    if cfg.get("start_sha256") and got != cfg["start_sha256"]:
        raise SystemExit(
            f"start_from: {path} has sha256 {got[:12]}, the plan pinned "
            f"{str(cfg['start_sha256'])[:12]}: the start changed after the plan was written"
        )
    prev = common.read_json(path)
    last = int(prev["generation"]) - 1
    if last < 0:
        raise SystemExit(f"start_from: {path} has no finished generation")
    if len(prev["members"]) != int(cfg["population"]):
        raise SystemExit(
            f"start_from: {len(prev['members'])} members there, population is {cfg['population']}"
        )
    allowed = set(sp["method"]["choice"])

    def final(L):
        got = [h for h in L["history"] if h["generation"] == last]
        if not got:
            raise SystemExit(f"start_from: member {L['id']} has no generation {last}")
        return got[0]

    ends = {L["id"]: final(L) for L in prev["members"]}
    ok = [L for L in prev["members"] if ends[L["id"]]["params"]["method"] in allowed]
    if not ok:
        raise SystemExit("start_from: no member there uses a method in this search's space")
    best = max(ok, key=lambda L: (ends[L["id"]].get("fitness") or -math.inf, -L["id"]))
    rng = common.rng(int(cfg["base_seed"]), "search", "continue")
    members = []
    for L in prev["members"]:
        e = ends[L["id"]]
        source = L if e["params"]["method"] in allowed else best
        se = ends[source["id"]]
        ckpt = se["checkpoint"]
        if not os.path.isabs(ckpt):  # a search run from its own folder records relative paths
            ckpt = os.path.normpath(os.path.join(src_dir, ckpt))
        params = dict(se["params"])
        if source is not L:
            params = perturb(sp, params, rng, float(cfg["perturb_factor"]))
        members.append(
            {
                "id": L["id"],
                "params": params,
                "run": 0,
                "run_start_gen": 0,
                "init_from": module_dirs(ckpt),
                "parent": {
                    "search": src,
                    "id": source["id"],
                    "generation": last,
                    "checkpoint": ckpt,
                },
                "history": [],
            }
        )
    return _state(cfg, members, start={"from": src, "sha256": got, "generation": last})


def protected(members: List[Dict[str, Any]], fit: Dict[int, Optional[float]], top: set, k: int):
    """The archive: of the members outside `top`, the `k` whose trades per episode are furthest
    from the best member's. Members without a fitness are never kept."""
    if k <= 0 or not top:
        return set()
    best = max(top, key=lambda i: fit[i])
    trades = {L["id"]: (L["history"][-1]["score"] or {}).get("trades") for L in members}
    ref = trades.get(best)
    if ref is None:
        return set()
    others = [
        L["id"]
        for L in members
        if L["id"] not in top and fit.get(L["id"]) is not None and trades.get(L["id"]) is not None
    ]
    others.sort(key=lambda i: (-abs(trades[i] - ref), i))
    return set(others[:k])


def select(
    members: List[Dict[str, Any]],
    fit: Dict[int, Optional[float]],
    checkpoints: Dict[int, str],
    gen: int,
    cfg: Mapping[str, Any],
    sp: Mapping[str, Any],
    module_dirs: Callable[[str], Dict[str, str]] = common.module_dirs,
) -> List[Dict[str, Any]]:
    """Exploit and explore: the bottom share copy a top member and perturb its knobs."""
    rng = common.rng(int(cfg["base_seed"]), "search", gen)
    n = len(members)
    k = max(1, int(round(n * float(cfg["truncation"]))))
    if 2 * k > n:
        return []
    order = sorted(
        members, key=lambda L: (fit.get(L["id"]) is not None, fit.get(L["id"]) or 0.0, -L["id"])
    )
    top = [L for L in order[-k:] if fit.get(L["id"]) is not None]
    if not top:
        return []
    keep = protected(members, fit, {L["id"] for L in top}, int(cfg["archive"]))
    bottom = [L for L in order if L["id"] not in keep and L not in top][:k]
    events = []
    for child in bottom:
        parent = top[int(rng.integers(len(top)))]
        if rng.random() < float(cfg["resample"]):
            params = sample(sp, rng)
        else:
            params = perturb(sp, parent["params"], rng, float(cfg["perturb_factor"]))
        events.append(
            {
                "generation": gen,
                "child": child["id"],
                "parent": parent["id"],
                "child_fitness": fit.get(child["id"]),
                "parent_fitness": fit.get(parent["id"]),
                "kept": sorted(keep),
                "params": dict(params),
            }
        )
        child.update(
            params=params,
            run=child["run"] + 1,
            run_start_gen=gen + 1,
            init_from=module_dirs(checkpoints[parent["id"]]),
            parent={"id": parent["id"], "generation": gen, "checkpoint": checkpoints[parent["id"]]},
        )
    return events


def qualifies(entry: Optional[Dict[str, Any]], cfg: Mapping[str, Any], margin: float) -> bool:
    if not entry or not entry.get("full"):
        return False
    f = entry["full"]
    if f["fitness"] is None or f["edge"] is None or f["no_harm"] is None:
        return False
    return f["edge"] >= float(cfg["min_edge"]) and f["no_harm"] >= -float(margin)


def plan_record(cfg: Mapping[str, Any], sp: Mapping[str, Any]) -> Dict[str, Any]:
    """What `plan` writes and `run` checks: the settings, the space, the rules, the judge."""
    from cda_rsi.evaluator import freeze
    from cda_rsi.evaluator import panel as panel_mod

    panel = panel_mod.load_panel()
    body = {
        "version": VERSION,
        "base_arm": cfg.get("base_arm") or "D9",
        "settings": dict(cfg),
        "space": sp,
        "start_points": (
            {"continue": cfg["start_from"], "state_sha256": cfg.get("start_sha256")}
            if cfg.get("start_from")
            else {
                "member0": BASES[cfg.get("base_arm") or "D9"],
                "member1": dict(BASES[cfg.get("base_arm") or "D9"], privileged=True),
            }
        ),
        "fitness": (
            "per module: edge - penalty * max(0, -margin - no_harm), less idle_penalty when "
            "trades per episode < min_trades; run: mean of modules"
        ),
        "candidate_rule": "two full scores in a row with edge >= min_edge and no_harm >= -margin"
        + (
            ", both in generations trained with the anchor off (checked in the run's config and "
            "its metrics)"
            if (cfg.get("base_arm") or "D9") == "D5"
            else ""
        ),
        "stop_rule": (
            "RL-only ends when its budget of 35-40 PC hours (about 6 searches) is spent, or after "
            "2 searches in a row where no member beats D9 (member 0) by 0.03% edge at "
            "no-harm >= -margin; then the same search started from D5"
        )
        if not cfg.get("paired_with")
        else (
            "one run of each search of the pair, within what is left of the 35-40 PC hours; "
            "a D5 candidate (anchor off, checked) shows the clone's head start was needed only "
            "if its from-scratch twin, with the same settings and seed, makes none"
        ),
        "evaluator_digest": freeze.digest(freeze.current()),
        "panel_version": panel.get("version"),
        "no_harm_margin": panel["protocol"].get("no_harm_margin"),
    }
    body["sha256"] = hashlib.sha256(
        json.dumps(body, sort_keys=True, default=str).encode()
    ).hexdigest()
    return body


def check_plan(out: str, cfg: Mapping[str, Any], sp: Mapping[str, Any]) -> Dict[str, Any]:
    path = os.path.join(out, PLAN)
    saved = common.read_json(path)
    if saved is None:
        raise SystemExit(f"no {path}: write the plan first (`python -m cda_rsi.l0.search plan`)")
    now = plan_record(cfg, sp)
    if saved.get("sha256") != now["sha256"]:
        raise SystemExit(
            f"{path} does not match what this code would run (the plan changed after it was "
            "written). A changed plan is a new search: use a new --out."
        )
    return saved


def run(
    out: str,
    workers: int = 4,
    train: Optional[Callable[..., str]] = None,
    scorer: Optional[Callable[..., Dict[str, Any]]] = None,
    module_dirs: Callable[[str], Dict[str, str]] = common.module_dirs,
    plan_check: bool = True,
) -> Dict[str, Any]:
    """The search; resumes from `OUT/search_state.json`."""
    path = os.path.join(out, STATE)
    plan = common.read_json(os.path.join(out, PLAN)) or {}
    cfg = settings({k: v for k, v in (plan.get("settings") or {}).items() if k in DEFAULTS})
    sp = plan.get("space") or space()
    if plan_check:
        check_plan(out, cfg, sp)
        from cda_rsi.evaluator import freeze

        freeze.verify()
        if cfg.get("base_arm") == "D5":
            warm = resolve(out, cfg.get("warm_module"))
            if not warm or not os.path.isdir(warm):
                raise SystemExit(f"base_arm D5: no cloned module at {warm!r}")
            got = dir_digest(warm)
            if cfg.get("warm_digest") and got != cfg["warm_digest"]:
                raise SystemExit(
                    f"base_arm D5: {warm} has digest {got[:12]}, the plan pinned "
                    f"{str(cfg['warm_digest'])[:12]}: the clone changed after the plan was written"
                )
        missing = [m for m in sp["method"]["choice"] if m not in available_methods()]
        if missing:
            raise SystemExit(f"the plan's methods {missing} are not installed here")
    state = common.read_json(path) or initial(cfg, sp, out, module_dirs)
    if plan_check and cfg.get("base_arm") == "D5" and not cfg.get("warm_digest"):
        # a plan written away from the clone's machine pins it at the first start instead
        if state.get("warm_digest") and state["warm_digest"] != got:
            raise SystemExit(
                f"base_arm D5: {warm} has digest {got[:12]}, the first start pinned "
                f"{state['warm_digest'][:12]}: the clone changed during the search"
            )
        state["warm_digest"] = got
    margin = float(plan.get("no_harm_margin") or 1e-4)
    train = train or _train_member
    for gen in range(int(state["generation"]), int(cfg["generations"])):
        members = state["members"]

        def entry(L):
            got = [h for h in L["history"] if h["generation"] == gen]
            return got[0] if got else None

        # 0. the anchor goes off: each member still in a run begun with it starts a new run
        #    from its own weights (a run's gym-CDA config is fixed when it starts)
        if (cfg.get("base_arm") or "D9") == "D5" and cfg.get("anchor_off_gen") == gen:
            for L in members:
                if entry(L) is None and int(L["run_start_gen"]) < gen:
                    last = [h for h in L["history"] if h["generation"] == gen - 1][0]
                    L.update(
                        run=L["run"] + 1,
                        run_start_gen=gen,
                        init_from=module_dirs(last["checkpoint"]),
                        parent={
                            "id": L["id"],
                            "generation": gen - 1,
                            "checkpoint": last["checkpoint"],
                            "reason": "anchor off",
                        },
                    )
            common.write_json(state, path)
        # 1. train (resumable per member)
        todo = [L for L in members if entry(L) is None]

        def one(L):
            # A worker trains on its own copy: the main thread writes `state` while the others
            # train, and a member dict that changed size mid-write crashed S4 (10 Dec).
            mine = dict(L)
            ckpt = train(out, mine, gen, cfg)
            return L, ckpt, mine.get("_rows")

        with ThreadPoolExecutor(max_workers=max(1, int(cfg["parallel"]))) as pool:
            for L, ckpt, rows in pool.map(one, todo):
                rows = rows or {}
                L["history"].append(
                    {
                        "generation": gen,
                        "params": dict(L["params"]),
                        "run": L["run"],
                        "checkpoint": ckpt,
                        "env_steps": rows.get("env_steps"),
                        "wall_s": rows.get("wall_s"),
                        "anchor": (
                            float(L["params"]["anchor_coeff"])
                            if anchored(cfg, int(L["run_start_gen"]))
                            else 0.0
                        ),
                        "score": None,
                        "full": None,
                    }
                )
                common.write_json(state, path)
        # 2. screen
        for L in members:
            e = entry(L)
            if e["score"] is None:
                label = f"search/m{L['id']}/g{gen}"
                e["score"] = score_run(
                    e["checkpoint"], label, cfg, margin, "screen", workers, scorer
                )
                common.write_json(state, path)
        # 3. full score for the best by screen
        ranked = sorted(
            [L for L in members if entry(L)["score"]["fitness"] is not None],
            key=lambda L: (entry(L)["score"]["fitness"], -L["id"]),
            reverse=True,
        )
        for L in ranked[: int(cfg["full_top"])]:
            e = entry(L)
            if e["full"] is None:
                label = f"search/m{L['id']}/g{gen}/full"
                e["full"] = score_run(e["checkpoint"], label, cfg, margin, "full", workers, scorer)
                common.write_json(state, path)
        fit: Dict[int, Optional[float]] = {}
        checkpoints: Dict[int, str] = {}
        for L in members:
            e = entry(L)
            fit[L["id"]] = (e["full"] or e["score"])["fitness"]
            e["fitness"] = fit[L["id"]]
            checkpoints[L["id"]] = e["checkpoint"]
        # candidates: two qualifying full scores in a row in one run
        for L in members:
            e = entry(L)
            prev = [h for h in L["history"] if h["generation"] == gen - 1 and h["run"] == L["run"]]
            free = (cfg.get("base_arm") or "D9") != "D5" or (
                not e.get("anchor")
                and prev
                and not prev[0].get("anchor")
                and anchor_off_verified(out, L["id"], L["run"])
            )
            if qualifies(e, cfg, margin) and prev and qualifies(prev[0], cfg, margin) and free:
                state["candidates"].append(
                    {
                        "member": L["id"],
                        "generation": gen,
                        "checkpoint": e["checkpoint"],
                        "params": dict(L["params"]),
                        "edge": e["full"]["edge"],
                        "no_harm": e["full"]["no_harm"],
                    }
                )
        # 4. select
        if gen + 1 < int(cfg["generations"]):
            state["log"] += select(members, fit, checkpoints, gen, cfg, sp, module_dirs)
        state["generation"] = gen + 1
        common.write_json(state, path)
        best = max((f for f in fit.values() if f is not None), default=None)
        print(f"search gen {gen}: best fitness {best}", flush=True)
    return state


# ----------------------------------------------------------------------------- report


def lineage(state: Dict[str, Any], member: int, generation: int) -> List[Dict[str, Any]]:
    """The knob schedule that produced member `member`'s checkpoint at `generation`, oldest
    first: `[{"from_generation", "to_generation", "params"}]`, following each copy back to its
    parent (what a replication replays from scratch)."""
    by_id = {L["id"]: L for L in state["members"]}
    segs: List[Dict[str, Any]] = []
    mid, gen = member, generation
    while True:
        hist = [h for h in by_id[mid]["history"] if h["generation"] <= gen]
        if not hist:
            break
        run_id = hist[-1]["run"]
        same = [h for h in hist if h["run"] == run_id]
        start = same[0]["generation"]
        for h in reversed(same):
            segs.append({"generation": h["generation"], "member": mid, "params": h["params"]})
        ev = [e for e in state["log"] if e["child"] == mid and e["generation"] == start - 1]
        if not ev:
            break
        mid, gen = ev[-1]["parent"], start - 1
    segs.reverse()
    return segs


def _pct(x):
    return "-" if x is None else f"{100 * x:+.4f}%"


def report(state: Dict[str, Any]) -> str:
    lines = [
        "# L2 search report",
        "",
        f"Generations done: {state['generation']} of {state['settings']['generations']}. "
        "Fitness = edge - penalty x no-harm shortfall (per module, mean over modules). "
        "Screen = a quarter of the validation episodes; full = the whole validation split. "
        "In-search scores pick candidates; they are not evidence.",
        "",
        "| Gen | Member | Method | Priv | lr | Flatten | Bots | No-info | Screen edge | "
        "Screen no-harm | Full edge | Full no-harm | Trades/ep | Fitness |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    anchor_col = (state.get("settings") or {}).get("base_arm") == "D5"
    if anchor_col:
        lines[-2] += " Anchor |"
        lines[-1] += "---|"
        lines.insert(
            -2,
            "From D5: Anchor is the KL weight to the predictor clone the generation trained with "
            "(0 = off). Only anchor-free generations, checked in the run's config and metrics, "
            "can make a candidate."
            + (
                f" Clone digest {state['warm_digest'][:12]} (pinned at the first start)."
                if state.get("warm_digest")
                else ""
            )
            + "\n",
        )
    if state.get("start"):
        st = state["start"]
        lines[2:2] = [
            f"Continues `{st['from']}` from its generation {st['generation']} "
            f"(search_state.json sha256 {st['sha256'][:12]}). Generation numbers restart at 0.",
            "",
        ]
    for g in range(int(state["generation"])):
        for L in state["members"]:
            h = [x for x in L["history"] if x["generation"] == g]
            if not h:
                continue
            h = h[0]
            p, s, f = h["params"], h.get("score") or {}, h.get("full") or {}
            lines.append(
                f"| {g} | {L['id']} | {p['method']} | {'yes' if p['privileged'] else 'no'} | "
                f"{p['lr']:.1e} | {p['flatten_coeff']:.3f}/{p['flatten_window']} | "
                f"{p['bots_share']:.2f} | {p['no_info_weight']:.2f} | {_pct(s.get('edge'))} | "
                f"{_pct(s.get('no_harm'))} | {_pct(f.get('edge'))} | {_pct(f.get('no_harm'))} | "
                f"{'-' if s.get('trades') is None else round(s['trades'], 1)} | "
                f"{_pct(h.get('fitness'))} |"
                + (
                    (" - |" if h.get("anchor") is None else f" {h['anchor']:g} |")
                    if anchor_col
                    else ""
                )
            )
    lines += ["", "## Candidates", ""]
    if not state["candidates"]:
        lines.append("None: no lineage had two qualifying full scores in a row.")
    for c in state["candidates"]:
        lines.append(
            f"- member {c['member']} generation {c['generation']}: edge {_pct(c['edge'])}, "
            f"no-harm {_pct(c['no_harm'])}; schedule to replay: "
            f"`{json.dumps(lineage(state, c['member'], c['generation']))}`"
        )
    lines += ["", "## Copies (exploit and explore)", ""]
    for e in state["log"]:
        lines.append(
            f"- gen {e['generation']}: member {e['child']} ({_pct(e['child_fitness'])}) copied "
            f"member {e['parent']} ({_pct(e['parent_fitness'])}); kept out: {e['kept']}"
        )
    return "\n".join(lines) + "\n"


# ----------------------------------------------------------------------------- command line


def _parse_set(items: Sequence[str]) -> Dict[str, Any]:
    out = {}
    for item in items:
        k, _, v = item.partition("=")
        out[k] = json.loads(v)
    return out


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        prog="python -m cda_rsi.l0.search",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--out", required=True)
    p.add_argument("--set", nargs="*", default=[], help="setting=JSON value")
    p.add_argument("--methods", nargs="*", default=None, help="default: the installed ones")
    r = sub.add_parser("run")
    r.add_argument("--out", required=True)
    r.add_argument("--workers", type=int, default=4)
    q = sub.add_parser("report")
    q.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "plan":
        path = os.path.join(args.out, PLAN)
        if os.path.exists(path):
            raise SystemExit(f"{path} exists: a plan is written once; a new plan is a new --out")
        cfg = settings(_parse_set(args.set))
        rec = plan_record(cfg, space(args.methods, cfg["base_arm"]))
        rec["written"] = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
        sha = rec["sha256"]
        common.write_json(rec, path)
        print(f"plan {sha[:12]} written to {path}")
        return 0
    if args.cmd == "run":
        run(args.out, workers=args.workers)
        return 0
    state = common.read_json(os.path.join(args.out, STATE))
    if state is None:
        raise SystemExit(f"no {STATE} in {args.out}")
    text = report(state)
    with open(os.path.join(args.out, "report.md"), "w") as fh:
        fh.write(text)
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
