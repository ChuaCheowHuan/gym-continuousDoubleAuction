"""An arm's run directory: its gym-CDA config file, the files it names, and the train command.

`prepare` writes `<out>/<arm>/train_overrides.json` (a gym-CDA `--config` file holding only
overrides, as `noise_floor` writes) and, for the parts that need them:

- `panel_bots` and `regime_mix`: `<out>/<arm>/curriculum_state.json`, the `rsi_curriculum`
  state with the panel's validation opponents as scripted members, the panel's validation
  markets as its regimes, or both; `bots_no_info` gives the opponents only to the regimes
  without a fundamental;
- `warm_start`: `init_weights_from` pointing every trainable module at a cloned module
  directory (`warmstart.clone` writes it; `prepare` refuses a missing one);
- `anchor` (and `anchor_strong`, `anchor_edge`): the `rsi_anchor` extension, its reference the
  same cloned module;
- `flatten` (with `flatten_strong`, at `arms.FLATTEN_STRONG`), `activity`, `flow`, `quiet`, `mispricing_aux`, `book_aux` and `cbp_metrics`: the extension enabled with its
  settings.

`train` then runs gym-CDA's trainer once per seed, as `noise_floor train` does, with the iteration
count that reaches the arm's env-step budget and a checkpoint every `CHECKPOINT_EVERY` steps,
so `sanity_gate curve` reads a learning curve. Runs are long: they belong on Huan's PC.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Optional, Sequence

from cda_rsi.l0 import arms
from cda_rsi.l0 import speed as speed_mod

OVERRIDES_FILE = "train_overrides.json"
STATE_FILE = "curriculum_state.json"
META_FILE = "arm.json"


def curriculum_state(
    path: str,
    bots: bool = True,
    mix: bool = False,
    step_charge: bool = False,
    llm_bots: bool = False,
    bots_no_info: bool = False,
) -> Dict[str, Any]:
    """The `rsi_curriculum` state: with `bots`, the panel's validation opponents in the
    opponent seats (and the league); with `mix`, the panel's validation markets as the
    episode's regimes (`arms.regime_mix`, with `step_charge` passed on); with `llm_bots`, the
    vetted Claude-written bots in their `train_share` of the opponent seats (LLM agents M2);
    with `bots_no_info` (needs `mix`, not `bots`), the panel's validation opponents only in
    the markets without a fundamental, each such regime carrying `bots`'s opponent mix while
    the state's mix (the league) plays the dial markets. None: the league in the arm's own
    market."""
    from cda_rsi.curriculum import state as state_mod
    from cda_rsi.evaluator import panel as panel_mod

    if bots_no_info and (bots or not mix):
        raise ValueError("bots_no_info seats the bots in regime_mix's markets only: mix, not bots")
    parts = (
        ("panel_bots", bots),
        ("llm_bots", llm_bots),
        ("regime_mix", mix),
        ("bots_no_info", bots_no_info),
    )
    st = state_mod.initial("+".join(n for n, on in parts if on))
    bots_mix = None
    if bots or bots_no_info:
        opps = panel_mod.opponent_specs(panel_mod.load_panel(), "validation")
        st["population"] = [state_mod.scripted_member(o) for o in opps if o["kind"] != "module"]
        share = (1.0 - arms.BOTS_LEAGUE_WEIGHT) / max(1, len(st["population"]))
        bots_mix = [{"member": state_mod.LEAGUE, "weight": arms.BOTS_LEAGUE_WEIGHT}] + [
            {"member": m["name"], "weight": share} for m in st["population"]
        ]
    if bots:
        st["opponent_mix"] = bots_mix
    if llm_bots:
        from cda_rsi.llm_agents import curriculum as llm_curriculum

        llm_curriculum.add_members(st, llm_curriculum.vetted_bots())
    if mix:
        st["regimes"] = arms.regime_mix(step_charge=step_charge)
        if bots_no_info:
            for reg in st["regimes"]:
                if not (reg["env"].get("exogenous") or {}).get("enabled"):
                    reg["opponent_mix"] = [dict(e) for e in bots_mix]
    state_mod.write(st, path)
    return st


def bots_state(path: str) -> Dict[str, Any]:
    """The curriculum state that seats the panel's validation opponents (and the league)."""
    return curriculum_state(path, bots=True)


def _enable(over: Dict[str, Any], name: str, settings: Dict[str, Any]) -> None:
    enabled = list(over.get("extensions_enabled", []))
    if name not in enabled:
        enabled.append(name)
    over["extensions_enabled"] = enabled
    over.setdefault("extension_settings", {})[name] = settings


def build_overrides(
    arm_name: str,
    run_dir: str,
    trained: int = arms.TRAINED,
    warm_module: Optional[str] = None,
    speed: Optional[Dict[str, Any]] = None,
    extra_parts: Sequence[str] = (),
) -> Dict[str, Any]:
    over = arms.overrides(arm_name, extra_parts)
    names = arms.parts(arm_name, extra_parts)
    if "step_charge" in names and "regime_mix" not in names:
        raise ValueError(
            f"arm {arm_name!r}: step_charge charges the markets regime_mix adds; add regime_mix"
        )
    if "bots_no_info" in names and ("regime_mix" not in names or "panel_bots" in names):
        raise ValueError(
            f"arm {arm_name!r}: bots_no_info seats the panel's bots in the no-information "
            "markets regime_mix adds (panel_bots seats them everywhere); add regime_mix, "
            "drop panel_bots"
        )
    if "panel_bots" in names or "regime_mix" in names or "llm_bots" in names:
        state_path = os.path.abspath(os.path.join(run_dir, STATE_FILE))
        curriculum_state(
            state_path,
            bots="panel_bots" in names,
            mix="regime_mix" in names,
            step_charge="step_charge" in names,
            llm_bots="llm_bots" in names,
            bots_no_info="bots_no_info" in names,
        )
        _enable(over, "rsi_curriculum", {"state_file": state_path, "trained_seats": int(trained)})
    if "warm_start" in names:
        if not warm_module or not os.path.isdir(warm_module):
            raise ValueError(
                f"arm {arm_name!r} starts from a cloned module: run `python -m cda_rsi.l0 "
                f"warmstart` first and pass --warm-module (got {warm_module!r})"
            )
        from gym_continuousDoubleAuction.train.policy.policy_handler import trainable_policy_ids

        path = os.path.abspath(warm_module)
        over["init_weights_from"] = {pid: path for pid in trainable_policy_ids(int(trained))}
    anchored = [n for n in ("anchor", "anchor_strong", "anchor_edge") if n in names]
    if anchored:
        if "warm_start" not in names or len(anchored) > 1:
            raise ValueError(
                f"arm {arm_name!r}: one of anchor / anchor_strong / anchor_edge keeps the policy "
                "near the clone warm_start loads; it needs warm_start, and only one of them"
            )
        if anchored[0] == "anchor_edge" and "regime_mix" not in names:
            raise ValueError(
                f"arm {arm_name!r}: anchor_edge tells the markets apart by the rsi_curriculum "
                "wrapper regime_mix adds; add regime_mix"
            )
        from cda_rsi.l0 import anchor

        coeff = arms.ANCHOR_STRONG_COEFF if anchored[0] == "anchor_strong" else arms.ANCHOR_COEFF
        _enable(
            over,
            anchor.NAME,
            {
                "module": os.path.abspath(warm_module),
                "coeff": coeff,
                "edge_only": anchored[0] == "anchor_edge",
            },
        )
    if "flatten" in names:
        if "regime_mix" not in names:
            raise ValueError(
                f"arm {arm_name!r}: flatten charges the no-information markets regime_mix adds; "
                "add regime_mix"
            )
        from cda_rsi.l0 import flatten

        settings = dict(flatten.DEFAULTS)
        if "flatten_strong" in names:
            settings.update(arms.FLATTEN_STRONG)
        _enable(over, flatten.NAME, settings)
    elif "flatten_strong" in names:
        raise ValueError(f"arm {arm_name!r}: flatten_strong sets flatten's charge; add flatten")
    if "mispricing_aux" in names:
        from cda_rsi.l0 import mispricing

        _enable(over, mispricing.NAME, dict(mispricing.DEFAULTS))
    if "activity" in names:
        from cda_rsi.l0 import activity

        _enable(over, activity.NAME, dict(activity.DEFAULTS))
    if "flow" in names:
        from cda_rsi.l0 import flow

        _enable(over, flow.NAME, dict(flow.DEFAULTS))
    if "quiet" in names:
        from cda_rsi.l0 import quiet

        _enable(over, quiet.NAME, dict(quiet.DEFAULTS))
    if "book_aux" in names:
        from cda_rsi.l0 import selfsup

        _enable(over, selfsup.NAME, dict(selfsup.DEFAULTS))
    if "cbp_metrics" in names:
        from gym_continuousDoubleAuction.train import extensions

        if "cbp" not in extensions.available():
            raise ValueError("cbp_metrics needs cda-cbp installed (the `cbp` extension)")
        _enable(over, "cbp", {"metrics_only": True})
    if speed:
        over = arms.merge(over, speed)
    return over


def prepare(
    arm_name: str,
    out: str,
    steps: int = arms.STEPS,
    trained: int = arms.TRAINED,
    warm_module: Optional[str] = None,
    speed: Optional[Dict[str, Any]] = None,
    extra_parts: Sequence[str] = (),
) -> Dict[str, Any]:
    """Write the arm's run directory; return its metadata (also `<run>/arm.json`)."""
    run_dir = os.path.join(out, arm_name)
    os.makedirs(run_dir, exist_ok=True)
    over = build_overrides(arm_name, run_dir, trained, warm_module, speed, extra_parts)
    over["chkpt_freq"] = arms.checkpoint_freq()
    path = os.path.join(run_dir, OVERRIDES_FILE)
    with open(path, "w") as fh:
        json.dump({"_note": f"cda_rsi.l0 arm {arm_name}", "overrides": over}, fh, indent=2)
    meta = {
        "arm": arm_name,
        "parts": arms.parts(arm_name, extra_parts),
        "note": arms.arm(arm_name)["note"],
        "steps": int(steps),
        "iters": arms.iterations(steps),
        "agents": arms.AGENTS,
        "trained_agents": int(trained),
        "max_step": arms.MAX_STEP,
        "config": os.path.abspath(path),
        "overrides": over,
        "speed": bool(speed),
    }
    with open(os.path.join(run_dir, META_FILE), "w") as fh:
        json.dump(meta, fh, indent=2)
    return meta


def train_args(meta: Dict[str, Any], seed: int, log_dir: str) -> List[str]:
    """gym-CDA trainer arguments (after `-m gym_continuousDoubleAuction.train.train`)."""
    return [
        "--agents",
        str(meta["agents"]),
        "--trained-agents",
        str(meta["trained_agents"]),
        "--max-step",
        str(meta["max_step"]),
        "--iters",
        str(meta["iters"]),
        "--seed",
        str(seed),
        "--log-base-dir",
        log_dir,
        "--run-id",
        f"seed{seed}",
        "--no-episode-data",
        "--config",
        meta["config"],
    ]


def train_command(meta: Dict[str, Any], seed: int, log_dir: str) -> List[str]:
    return [sys.executable, "-m", "gym_continuousDoubleAuction.train.train"] + train_args(
        meta, seed, log_dir
    )


def train(meta: Dict[str, Any], seeds: Sequence[int], out: str, parallel: int = 3) -> List[int]:
    """One gym-CDA run per seed under `<out>/<arm>/seed<k>`; returns the exit codes."""
    run_dir = os.path.join(out, meta["arm"])
    env = dict(os.environ, OMP_NUM_THREADS="1")
    env.setdefault("CDA_LOG_LEVEL", "WARNING")

    def one(seed):
        cmd = train_command(meta, seed, os.path.join(run_dir, f"seed{seed}"))
        started = time.time()
        with open(os.path.join(run_dir, f"seed{seed}.log"), "w") as log:
            code = subprocess.run(cmd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode
        print(f"{meta['arm']} seed {seed}: exit {code} in {time.time() - started:.0f}s", flush=True)
        return code

    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        codes = list(pool.map(one, seeds))
    with open(os.path.join(run_dir, "train_meta.json"), "w") as fh:
        json.dump({**meta, "seeds": list(seeds), "exit_codes": codes}, fh, indent=2)
    return codes


def speed_preset(cores: Optional[int] = None) -> Dict[str, Any]:
    return speed_mod.preset(cores)
