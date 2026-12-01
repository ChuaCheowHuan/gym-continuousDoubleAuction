"""Population-based training over the L2 menu (Jaderberg et al. 2017; plan §7 P3).

A population of lineages, each an arm (a learning method) and a point in its search space,
starts spread evenly over the arms given. Every generation each lineage trains `steps_per_gen`
more env steps and is scored by the frozen evaluator (validation split, mean over its trainable
modules). Then the bottom `truncation` share of lineages each copy a lineage from the top share:

- **exploit**: the child takes the parent's arm, settings and weights. The weights come through
  gym-CDA's `init_weights_from` in a new run directory, because a resume keeps the checkpoint's
  own settings; the optimiser starts fresh;
- **explore**: the copied settings are perturbed (`menu.perturb`), or with probability
  `resample` drawn afresh.

A lineage may also carry an architecture (`arch`, from the P3b search, `learner.archsearch`);
none means gym-CDA's default MLP. An architecture is structural, so exploit copies it with the
weights and explore never changes it: architectures compete between lineages, never within one.

A lineage changes learning method only by exploiting a better one, which is the plan's "switch
a lineage to another algorithm when it does better". The share of the population on each arm,
generation by generation, is what the report shows. Lineages that were not replaced resume
their own run with its optimiser state.

Selection is on the evaluator's validation score, never on training return (CLAUDE.md rule 2).
A lineage whose modules break an invariant scores as unfit and is replaced first.
"""

from __future__ import annotations

import copy
import os
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from cda_rsi import noise_floor
from cda_rsi.learner import budget as budget_mod
from cda_rsi.learner import arch as arch_mod
from cda_rsi.learner import common, menu

STATE = "pbt_state.json"

DEFAULTS: Dict[str, Any] = {
    "population": 8,
    "generations": 6,
    "steps_per_gen": 10240,  # 5 standard-tier iterations of PPO
    "truncation": 0.25,
    "resample": 0.1,
    "perturb_factor": 1.2,
    "chunk_iters": 5,
    "base_seed": 20261203,
}


def settings(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    out = dict(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown pbt setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    return out


def initial(
    arms: Sequence[str],
    cfg: Dict[str, Any],
    seeds: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """Lineages assigned round-robin over `arms`; the first on each arm takes its defaults.

    `seeds` (`{"arm", "params", "arch"}`, the architecture search's survivors) replace the last
    lineages, never one of the arms' default lineages.
    """
    rng = common.rng(int(cfg["base_seed"]), "pbt", "init")
    lineages = []
    for i in range(int(cfg["population"])):
        arm = arms[i % len(arms)]
        params = {} if i < len(arms) else menu.sample(arm, rng)
        lineages.append(
            {
                "id": i,
                "arm": arm,
                "params": params,
                "run": 0,
                "run_start_gen": 0,
                "init_from": None,
                "arch": None,
                "history": [],
            }
        )
    seeds = list(seeds or [])
    room = len(lineages) - len(arms)
    if len(seeds) > room:
        raise ValueError(f"{len(seeds)} seeds, but only {room} lineages are not an arm's default")
    for L, s in zip(lineages[len(lineages) - len(seeds) :], seeds):
        L.update(arm=s["arm"], params=dict(s["params"]), arch=s["arch"], seeded=True)
    return {"generation": 0, "arms": list(arms), "settings": cfg, "lineages": lineages, "log": []}


def run_dir(out: str, lineage: Dict[str, Any]) -> str:
    return os.path.join(out, f"lineage{lineage['id']}", f"run{lineage['run']}")


def generation_fitness(entry: Dict[str, Any]) -> Optional[float]:
    """A lineage's fitness for one generation; None when its run trained on nothing.

    APPO's and IMPALA's Learners lag their samplers, so a short generation can be scored on its
    initial weights. Ranking it as unfit keeps exploit from copying an untrained member.
    """
    if entry.get("trained_steps", 1) == 0:
        return None
    return entry["fitness"]


def exploit_explore(
    lineages: List[Dict[str, Any]],
    fitness: Dict[int, Optional[float]],
    checkpoints: Dict[int, str],
    gen: int,
    cfg: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Replace the bottom share with perturbed copies of the top share. Returns the events.

    Unfit (None) lineages rank below every scored one. Ties keep id order, so a seed repeats.
    """
    rng = common.rng(int(cfg["base_seed"]), "pbt", gen)
    n = len(lineages)
    k = max(1, int(round(n * float(cfg["truncation"]))))
    if 2 * k > n:
        return []
    order = sorted(
        lineages,
        key=lambda L: (fitness.get(L["id"]) is not None, fitness.get(L["id"]) or 0.0, -L["id"]),
    )
    bottom, top = order[:k], order[-k:]
    events = []
    for child in bottom:
        parent = top[int(rng.integers(len(top)))]
        arm = parent["arm"]
        if rng.random() < float(cfg["resample"]):
            params = menu.sample(arm, rng)
        else:
            params = menu.perturb(arm, parent["params"], rng, float(cfg["perturb_factor"]))
        events.append(
            {
                "generation": gen,
                "child": child["id"],
                "parent": parent["id"],
                "from_arm": child["arm"],
                "to_arm": arm,
                "from_arch": arch_mod.label(child.get("arch") or arch_mod.DEFAULT),
                "to_arch": arch_mod.label(parent.get("arch") or arch_mod.DEFAULT),
                "child_fitness": fitness.get(child["id"]),
                "parent_fitness": fitness.get(parent["id"]),
            }
        )
        child.update(
            arm=arm,
            params=params,
            arch=copy.deepcopy(parent.get("arch")),
            run=child["run"] + 1,
            run_start_gen=gen + 1,
            init_from=common.module_dirs(checkpoints[parent["id"]]),
        )
    return events


def arm_shares(state: Dict[str, Any], field: str = "arm") -> List[Dict[str, float]]:
    """Per generation, the share of lineages on each arm (from each lineage's history), or with
    `field="arch"` on each encoder type."""
    gens = max((len(L["history"]) for L in state["lineages"]), default=0)
    out = []
    for g in range(gens):
        counts: Dict[str, int] = {}
        for L in state["lineages"]:
            if g < len(L["history"]):
                h = L["history"][g]
                a = (h.get("arch") or arch_mod.DEFAULT)["type"] if field == "arch" else h[field]
                counts[a] = counts.get(a, 0) + 1
        total = sum(counts.values()) or 1
        out.append({a: c / total for a, c in sorted(counts.items())})
    return out


def run(
    arms: Sequence[str],
    out: str,
    tier: str,
    trained: int,
    workers: int,
    cfg: Dict[str, Any],
    extra: Optional[Dict[str, Any]] = None,
    seeds: Optional[Sequence[Dict[str, Any]]] = None,
    pretrained: Optional[str] = None,
) -> Dict[str, Any]:
    """The PBT loop; resumable from `pbt_state.json` (a lineage's finished generation is kept).

    `seeds` (the architecture search's survivors) replace that many random lineages at the
    start; `pretrained` is a pretrained-encoder directory for a JEPA lineage.
    """
    menu.check(arms)
    path = os.path.join(out, STATE)
    state = common.read_json(path) or initial(list(arms), cfg, seeds)
    steps = int(cfg["steps_per_gen"])
    for gen in range(int(state["generation"]), int(cfg["generations"])):
        fitness: Dict[int, Optional[float]] = {}
        checkpoints: Dict[int, str] = {}
        for L in state["lineages"]:
            done = [h for h in L["history"] if h["generation"] == gen]
            if done:
                fitness[L["id"]] = generation_fitness(done[0])
                checkpoints[L["id"]] = done[0]["checkpoint"]
                continue
            rdir = run_dir(out, L)
            os.makedirs(rdir, exist_ok=True)
            extra_run = dict(extra or {})
            if L["init_from"]:
                extra_run["init_weights_from"] = L["init_from"]
            overrides = menu.merge(
                arch_mod.materialize(L["arm"], L["params"], L.get("arch"), extra_run, pretrained),
                budget_mod.CHECKPOINT_EVERY_ITERATION,
            )
            config = noise_floor.write_config(overrides, os.path.join(rdir, "train_overrides.json"))
            seed = int(common.key(f"{cfg['base_seed']}/{L['id']}/{L['run']}") % 100000)
            train_dir = os.path.join(rdir, "train")
            rows = budget_mod.train_to_budget(
                train_dir,
                seed,
                config,
                budget_mod.Budget(env_steps=steps * (gen + 1 - int(L["run_start_gen"]))),
                noise_floor.TIERS[tier],
                trained,
                int(cfg["chunk_iters"]),
                os.path.join(rdir, "train.log"),
            )
            ckpt = budget_mod.checkpoint_path(train_dir, rows[-1]["iteration"])
            scored = common.score_checkpoint(ckpt, f"pbt/L{L['id']}/g{gen}", workers)
            fit = common.fitness(scored)
            L["history"].append(
                {
                    "generation": gen,
                    "arm": L["arm"],
                    "params": dict(L["params"]),
                    "arch": L.get("arch"),
                    "run": L["run"],
                    "checkpoint": ckpt,
                    "env_steps": rows[-1]["env_steps"],
                    "wall_s": rows[-1]["wall_s"],
                    "fitness": fit,
                    "trained_steps": rows[-1].get("trained_steps", 0),
                    "modules": [{k: r[k] for k in ("module", "score", "status")} for r in scored],
                }
            )
            fitness[L["id"]], checkpoints[L["id"]] = generation_fitness(L["history"][-1]), ckpt
            common.write_json(state, path)
        if gen + 1 < int(cfg["generations"]):
            state["log"] += exploit_explore(state["lineages"], fitness, checkpoints, gen, cfg)
        state["generation"] = gen + 1
        common.write_json(state, path)
        print(f"pbt gen {gen}: shares {arm_shares(state)[-1]}", flush=True)
    return state


def summary(state: Dict[str, Any]) -> Dict[str, Any]:
    last = [L["history"][-1] for L in state["lineages"] if L["history"]]
    scored = [h for h in last if h["fitness"] is not None]
    best = max(scored, key=lambda h: h["fitness"]) if scored else None
    return {
        "generations": state["generation"],
        "arm_shares": arm_shares(state),
        "arch_shares": arm_shares(state, "arch"),
        "switches": [e for e in state["log"] if e["from_arm"] != e["to_arm"]],
        "arch_switches": [
            e for e in state["log"] if e.get("from_arch", "") != e.get("to_arch", "")
        ],
        "best": best,
        "final_fitness": {
            arm: float(np.mean([h["fitness"] for h in scored if h["arm"] == arm]))
            for arm in sorted({h["arm"] for h in scored})
        },
    }
