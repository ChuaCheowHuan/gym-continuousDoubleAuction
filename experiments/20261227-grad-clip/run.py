"""Run and score the experiment in `plan.md`. Every value is read from `config.json` beside this file.

    python experiments/20261227-grad-clip/run.py train    # every arm and seed, one process each
    python experiments/20261227-grad-clip/run.py score    # the numbers and the verdict of the plan

A finished run is skipped, so `train` can be started again after an interruption. Output goes to
`runs/<id>/`, which is not in git.
"""

import argparse
import json
import logging
import math
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S %z")


def run_config(cfg, out, arm, seed, **override):
    from gym_continuousDoubleAuction_jax.train import train as tr

    kw = {k: cfg[k] for k in ("num_envs", "num_episodes_per_iter", "num_iters", "max_step")}
    kw.update(override)
    return tr.RunConfig(
        seed=seed,
        log_base_dir=str(out),
        run_id=f"{arm}-s{seed}",
        ppo_overrides={"grad_clip": cfg["arms"][arm]},
        **kw,
    )


def train_one(cfg, out, arm, seed):
    """One run, in this process. The time each iteration ended goes to `times.jsonl`."""
    from gym_continuousDoubleAuction_jax import config_loader
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck
    from gym_continuousDoubleAuction_jax.train import train as tr

    rc = run_config(cfg, out, arm, seed)
    if ck.list_checkpoints(rc.checkpoint_dir):
        rc = run_config(cfg, out, arm, seed, is_restore=True)
    constants = config_loader.constants
    config_loader.constants = lambda group: constants(group) | cfg["constants"].get(group, {})
    write = tr.append_progress

    def timed(result, path):
        write(result, path)
        with open(Path(rc.run_dir) / "times.jsonl", "a") as fh:
            fh.write(json.dumps([result["training_iteration"], time.time()]) + "\n")

    tr.append_progress = timed
    tr.train(rc)


def train_all(cfg, config_path, out, commit):
    # asked in another process, so that this one holds no GPU memory while the runs train
    ask = [sys.executable, "-c", "import jax; print(jax.devices())"]
    device = subprocess.run(ask, capture_output=True, text=True, check=True).stdout.strip()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "manifest.json"
    man = json.loads(path.read_text()) if path.exists() else {"runs": {}}
    man.setdefault("starts", []).append(
        {"commit": commit, "command": sys.argv, "device": device, "start": now()}
    )
    man["config"] = cfg

    def save():
        path.write_text(json.dumps(man, indent=1))

    for seed in cfg["seeds"]:  # both arms of a seed in turn, so a stop leaves whole pairs
        for arm in cfg["arms"]:
            name = f"{arm}-s{seed}"
            rec = man["runs"].setdefault(name, {"attempts": []})
            if rec["attempts"] and rec["attempts"][-1].get("exit") == 0:
                continue
            for _ in range(2):  # one restart after a crash, from the last checkpoint
                rec["attempts"].append({"start": now()})
                save()
                cmd = [sys.executable, __file__, "one", "--arm", arm, "--seed", str(seed)]
                cmd += ["--config", str(config_path), "--out", str(out)]
                with open(out / f"{name}.log", "a") as log:
                    code = subprocess.run(cmd, stdout=log, stderr=log, check=False).returncode
                rec["attempts"][-1].update(end=now(), exit=code)
                save()
                print(now(), name, "exit", code, flush=True)
                if code == 0:
                    break
            else:
                sys.exit(f"{name} failed twice; see {out / (name + '.log')}")


def interval(x, t95):
    """Mean over seeds and its two-sided 95% interval."""
    x = np.asarray(x, np.float64)
    half = t95 * x.std(ddof=1) / math.sqrt(len(x))
    return {"mean": x.mean(), "low": x.mean() - half, "high": x.mean() + half, "seeds": x.tolist()}


def score(cfg, out):
    import jax
    import jax.numpy as jnp

    from gym_continuousDoubleAuction_jax.train import rollout
    from gym_continuousDoubleAuction_jax.train import train as tr
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval

    arms, seeds, sc = list(cfg["arms"]), cfg["seeds"], cfg["score"]
    params, code = [], {}
    for arm in arms:
        for seed in seeds:
            rc = run_config(cfg, out, arm, seed, is_restore=True, num_envs=1)
            env, mcfg, _, _, league, store, state, _ = tr.build(rc)
            state, it = tr.restore(rc, env, mcfg, league, store, state)
            if it != cfg["num_iters"]:
                sys.exit(f"{arm}-s{seed} stopped at iteration {it}, not {cfg['num_iters']}")
            for i, m in enumerate(state.modules):
                code[arm, seed, i] = len(params)
                params.append(m.params)
    modules, n = range(len(state.modules)), env.cfg.n_agents
    rows, tag = [], []
    for seed in seeds:
        for i in modules:
            pair = [code[a, seed, i] for a in arms]
            for e in range(sc["head_to_head_episodes"]):  # alternate seats, swapped every episode
                rows.append([pair[(s + e) % 2] for s in range(n)])
                tag.append(("pair", seed, i))
            for arm in arms:
                for e in range(sc["random_episodes"]):
                    row = [rollout.RANDOM] * n
                    row[e % n] = code[arm, seed, i]
                    rows.append(row)
                    tag.append((arm, seed, i))
    rows = np.asarray(rows)
    stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *params)
    start = time.time()
    nav = league_eval.Evaluator(env, mcfg).play(stack, rows, jax.random.PRNGKey(sc["seed"]))

    def episodes(*which):
        return np.asarray([t == which for t in tag])

    def lead(seed, i):  # the first arm's mean NAV change less the second's, head to head
        r, x = rows[episodes("pair", seed, i)], nav[episodes("pair", seed, i)]
        return x[r == code[arms[0], seed, i]].mean() - x[r == code[arms[1], seed, i]].mean()

    def over_random(arm, seed, i):
        r, x = rows[episodes(arm, seed, i)], nav[episodes(arm, seed, i)]
        return x[r != rollout.RANDOM].mean() - x[r == rollout.RANDOM].mean()

    t95 = sc["t_95"]
    head = interval([np.mean([lead(s, i) for i in modules]) for s in seeds], t95)
    rand = {
        a: interval([np.mean([over_random(a, s, i) for i in modules]) for s in seeds], t95)
        for a in arms
    }
    if not any(r["low"] > 0 for r in rand.values()):
        verdict = "INCONCLUSIVE (neither arm beats random traders)"
    elif head["low"] > 0:
        verdict = "PASS"
    elif head["high"] < 0:
        verdict = "FAIL"
    else:
        verdict = "INCONCLUSIVE"
    result = {
        "head_to_head": head,
        "over_random": rand,
        "verdict": verdict,
        "episodes": len(rows),
        "seconds": round(time.time() - start, 1),
    }
    (out / "score.json").write_text(json.dumps(result, indent=1))
    np.savez(out / "score_episodes.npz", rows=rows, nav=nav, tag=np.asarray(tag, dtype=str))
    print(json.dumps(result, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("train", "one", "score"))
    ap.add_argument("--config", type=Path, default=HERE / "config.json")
    ap.add_argument("--out", type=Path, help="the output folder (default: runs/<id>)")
    ap.add_argument("--commit", default="unknown", help="the commit it runs from, for the manifest")
    ap.add_argument("--arm")
    ap.add_argument("--seed", type=int)
    args = ap.parse_args()
    cfg = json.loads(args.config.read_text())
    out = args.out or ROOT / "runs" / cfg["id"]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.what == "train":
        train_all(cfg, args.config, out, args.commit)
    elif args.what == "one":
        train_one(cfg, out, args.arm, args.seed)
    else:
        score(cfg, out)


if __name__ == "__main__":
    main()
