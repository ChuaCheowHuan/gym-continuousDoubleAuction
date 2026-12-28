"""Run and score the experiment in `plan.md`. Every value is read from `config.json` beside this file.

    python experiments/20261227-serious-training/run.py train            # every seed, one process each
    python experiments/20261227-serious-training/run.py train --seed 0   # one seed
    python experiments/20261227-serious-training/run.py check --seed 0   # do the agents trade both ways
    python experiments/20261227-serious-training/run.py score            # the numbers and the verdict

A finished seed is skipped, so `train` can be started again after an interruption. Output goes to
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


def run_config(cfg, out, seed, **override):
    from gym_continuousDoubleAuction_jax.train import train as tr

    rc = tr.RunConfig(
        seed=seed,
        log_base_dir=str(out),
        run_id=f"s{seed}",
        league_overrides=cfg["league"],
        env_overrides=dict(cfg["env"]),
        **(cfg["run"] | override),
    )
    # PPO counts the entropy schedule in steps; config.json, like train_config.json, in iterations
    steps = rc.train_batch_size * cfg["entropy_decay_iters"]
    rc.ppo_overrides = cfg["ppo"] | {"entropy_decay_steps": steps}
    return rc


def train_one(cfg, out, seed):
    """One run, in this process. The time each iteration ended goes to `times.jsonl`."""
    from gym_continuousDoubleAuction_jax import config_loader
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck
    from gym_continuousDoubleAuction_jax.train import train as tr

    rc = run_config(cfg, out, seed)
    if ck.list_checkpoints(rc.checkpoint_dir):
        rc = run_config(cfg, out, seed, is_restore=True)
    constants = config_loader.constants
    config_loader.constants = lambda group: constants(group) | cfg["constants"].get(group, {})
    write = tr.append_progress

    def timed(result, path):
        write(result, path)
        with open(Path(rc.run_dir) / "times.jsonl", "a") as fh:
            fh.write(json.dumps([result["training_iteration"], time.time()]) + "\n")

    tr.append_progress = timed
    tr.train(rc)


def train_all(cfg, config_path, out, commit, seeds):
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

    for seed in seeds:
        name = f"s{seed}"
        rec = man["runs"].setdefault(name, {"attempts": []})
        if rec["attempts"] and rec["attempts"][-1].get("exit") == 0:
            continue
        for _ in range(2):  # one restart after a crash, from the last checkpoint
            rec["attempts"].append({"start": now()})
            save()
            cmd = [sys.executable, __file__, "one", "--seed", str(seed)]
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


def verdict(checks):
    if all(c["low"] > 0 for c in checks.values()):
        return "PASS"
    return "FAIL" if any(c["high"] < 0 for c in checks.values()) else "INCONCLUSIVE"


def load_params(cfg, out, seed, iterations):
    """(env, model config, {(iteration, agent): parameters}) of the saves of `iterations`."""
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck
    from gym_continuousDoubleAuction_jax.train import train as tr

    rc = run_config(cfg, out, seed, num_envs=1)
    saves = dict(ck.list_checkpoints(rc.checkpoint_dir))
    params = {}
    for want in iterations:
        if want not in saves:
            sys.exit(f"s{seed} has no save of iteration {want}")
        rc = run_config(cfg, out, seed, num_envs=1, is_restore=True, restore_path=saves[want])
        env, mcfg, _, _, league, store, state, _ = tr.build(rc)
        state, it = tr.restore(rc, env, mcfg, league, store, state)
        if it != want:
            sys.exit(f"s{seed}: the save of iteration {want} says {it}")
        for i, m in enumerate(state.modules):
            params[want, i] = m.params
    return env, mcfg, params


def seat_means(rows, nav, at, own):
    """Mean NAV change over the episodes `at`: of the seats that `own` plays, and of the others."""
    mine = rows[at] == own
    return nav[at][mine].mean(), nav[at][~mine].mean()


def check(cfg, out, seed):
    """Do the agents of an early save trade both ways? Plays them, and trains nothing."""
    import jax
    import jax.numpy as jnp

    from gym_continuousDoubleAuction_jax.train import rollout

    ck, n_steps = cfg["check"], cfg["check"]["steps"]
    env, mcfg, params = load_params(cfg, out, seed, [ck["iteration"]])
    stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *params.values())
    a, n, half = env.cfg.action, env.cfg.n_agents, ck["markets"]
    # half the markets hold only trained agents, half two of them among random traders
    full = [i % len(params) for i in range(n)]
    mixed = [i if i < len(params) else rollout.RANDOM for i in range(n)]
    rows = jnp.asarray([full] * half + [mixed] * half, jnp.int32)

    def body(carry, key):
        states, obs = carry
        k_act, k_step = jax.random.split(key)
        act = rollout.act(mcfg, stack, obs, rows, k_act, a.size_low, a.size_high)[0]
        action = env.action_from(rollout.env_actions(a, mcfg.heads, act, rows))
        states, o = jax.vmap(env.step)(states, action, jax.random.split(k_step, 2 * half))
        one_sided = (states.book.qty > 0).any(-1).all(-1) == 0
        return (states, o.obs), (act["category"], o.info.num_trades_step[:, :n], one_sided)

    k_reset, k_run = jax.random.split(jax.random.PRNGKey(ck["seed"]))
    states, obs, _ = env.reset_batch(jax.random.split(k_reset, 2 * half))
    keys = jax.random.split(k_run, n_steps)
    category, trades, one_sided = map(
        np.asarray, jax.jit(jax.lax.scan, static_argnums=0)(body, (states, obs), keys)[1]
    )
    result = {"iteration": ck["iteration"], "ok": True}
    for name, at in (("all_trained", slice(0, half)), ("with_random", slice(half, None))):
        mine = np.asarray(rows)[at] != rollout.RANDOM
        # categories 1 and 2 are a market and a limit buy, 5 and 6 the same for a sale
        kinds = category[:, at][:, mine]
        buys, sales = np.isin(kinds, (1, 2)).sum(), np.isin(kinds, (5, 6)).sum()
        got = {
            "sell_share": float(sales / max(buys + sales, 1)),
            "trades": float(trades[:, at][:, mine].mean()),
            "one_sided": float(one_sided[:, at].mean()),
        }
        low = ck["min_side_share"]
        got["ok"] = bool(
            low <= got["sell_share"] <= 1 - low
            and got["trades"] >= ck["min_trades"]
            and got["one_sided"] <= ck["max_one_sided"]
        )
        result[name] = got
        result["ok"] &= got["ok"]
    (out / f"check_s{seed}.json").write_text(json.dumps(result, indent=1))
    print(json.dumps(result, indent=1))


def score(cfg, out):
    import jax
    import jax.numpy as jnp

    from gym_continuousDoubleAuction_jax.train import rollout
    from gym_continuousDoubleAuction_jax.train.callbk import league_eval

    sc, seeds, start = cfg["score"], cfg["seeds"], time.time()
    its, last = sc["iterations"], sc["iterations"][-1]
    names = [f"{m}_{it}" for m in ("nav_change", "over_random") for it in its]
    names += [f"final_over_{it}" for it in its[:-1]]
    values, raw, evaluator = {k: [] for k in names}, {}, None
    for seed in seeds:
        env, mcfg, params = load_params(cfg, out, seed, its)
        evaluator = evaluator or league_eval.Evaluator(env, mcfg)
        code, n = {k: c for c, k in enumerate(params)}, env.cfg.n_agents
        rows, tag = [], []
        for it, i in params:
            for e in range(sc["random_episodes"]):  # one trained seat, in a new place each episode
                row = [rollout.RANDOM] * n
                row[e % n] = code[it, i]
                rows.append(row)
                tag.append(("random", it, i))
            if it != last:
                pair = [code[last, i], code[it, i]]
                for e in range(sc["head_to_head_episodes"]):  # alternate seats, swapped each time
                    rows.append([pair[(s + e) % 2] for s in range(n)])
                    tag.append(("pair", it, i))
        rows = np.asarray(rows)
        stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *params.values())
        key = jax.random.fold_in(jax.random.PRNGKey(sc["seed"]), seed)
        nav = evaluator.play(stack, rows, key)
        raw |= {f"rows_{seed}": rows, f"nav_{seed}": nav, f"tag_{seed}": np.asarray(tag, dtype=str)}

        at = {t: np.asarray([u == t for u in tag]) for t in set(tag)}
        agents = sorted({i for _, i in params})
        for it in its:
            got = [seat_means(rows, nav, at["random", it, i], code[it, i]) for i in agents]
            values[f"nav_change_{it}"].append(np.mean([a for a, _ in got]))
            values[f"over_random_{it}"].append(np.mean([a - b for a, b in got]))
            if it != last:
                got = [seat_means(rows, nav, at["pair", it, i], code[last, i]) for i in agents]
                values[f"final_over_{it}"].append(np.mean([a - b for a, b in got]))
    stats = {k: interval(v, sc["t_95"]) for k, v in values.items()}
    decide = (f"nav_change_{last}", f"over_random_{last}", f"final_over_{its[0]}")
    result = {
        "verdict": verdict({k: stats[k] for k in decide}),
        "decided_by": decide,
        "stats": stats,
        "seconds": round(time.time() - start, 1),
    }
    (out / "score.json").write_text(json.dumps(result, indent=1))
    np.savez(out / "score_episodes.npz", **raw)
    print(json.dumps(result, indent=1))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("train", "one", "check", "score"))
    ap.add_argument("--config", type=Path, default=HERE / "config.json")
    ap.add_argument("--out", type=Path, help="the output folder (default: runs/<id>)")
    ap.add_argument("--commit", default="unknown", help="the commit it runs from, for the manifest")
    ap.add_argument("--seed", type=int, help="one seed of the plan (default: all)")
    args = ap.parse_args()
    cfg = json.loads(args.config.read_text())
    if args.seed is not None and args.seed not in cfg["seeds"]:
        ap.error(f"seed {args.seed} is not in the plan: {cfg['seeds']}")
    out = args.out or ROOT / "runs" / cfg["id"]
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.what == "train":
        seeds = cfg["seeds"] if args.seed is None else [args.seed]
        train_all(cfg, args.config, out, args.commit, seeds)
    elif args.what == "one":
        train_one(cfg, out, args.seed)
    elif args.what == "check":
        check(cfg, out, cfg["seeds"][0] if args.seed is None else args.seed)
    else:
        score(cfg, out)


if __name__ == "__main__":
    main()
