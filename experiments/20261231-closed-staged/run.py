"""Run and score the experiment in `plan.md`. Every value of the plan is in `config.json` beside this file.

    python experiments/20261231-closed-staged/run.py train            # every seed, one process each
    python experiments/20261231-closed-staged/run.py train --seed 0   # one seed
    python experiments/20261231-closed-staged/run.py score            # the numbers and the verdict

`train` runs the early check by itself. A finished or stopped seed is skipped and a crash is restarted
once from the last save. Output goes to `runs/<id>/`, which is not in git. `--config smoke.json` is a
tiny CPU run of the same program.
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

#: Exit code of a seed that was stopped on purpose, which is not restarted (a crash is).
STOPPED = 3
#: A seat that plays the script which quotes both sides (`rollout.RANDOM` is -1).
SCRIPT = -2
#: Action categories: market and limit orders of each side (`envs/exchg/action_helper.py`).
BUYS, SALES, LIMIT_BUY, LIMIT_SALE = (1, 2), (5, 6), 2, 6


class Stop(Exception):
    """A seed must stop and is not to be restarted."""


def now():
    return time.strftime("%Y-%m-%d %H:%M:%S %z")


def read_json(path):
    return json.loads(Path(path).read_text())


def write_json(path, data):
    Path(path).write_text(json.dumps(data, indent=1))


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
    # PPO counts the entropy schedule in steps; config.json, like the plan, in iterations
    steps = rc.train_batch_size * cfg["entropy_decay_iters"]
    rc.ppo_overrides = cfg["ppo"] | {"entropy_decay_steps": steps}
    return rc


def start_networks(cfg, out, seed):
    """(env, model config, the learner's parameters before any training), rebuilt from the seed."""
    from gym_continuousDoubleAuction_jax.train import train as tr

    env, mcfg, _, _, _, _, state, _ = tr.build(run_config(cfg, out, seed, num_envs=1))
    return env, mcfg, state.modules[0].params


def saves(cfg, out, seed):
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    return dict(ck.list_checkpoints(run_config(cfg, out, seed).checkpoint_dir))


def load_save(cfg, out, seed, iteration):
    """The learner's parameters at the save of `iteration`."""
    from gym_continuousDoubleAuction_jax.train import train as tr

    at = saves(cfg, out, seed)
    if iteration not in at:
        raise SystemExit(f"s{seed} has no save of iteration {iteration}")
    rc = run_config(cfg, out, seed, num_envs=1, is_restore=True, restore_path=at[iteration])
    env, mcfg, _, _, league, store, state, _ = tr.build(rc)
    state, got = tr.restore(rc, env, mcfg, league, store, state)
    if got != iteration:
        raise SystemExit(f"s{seed}: the save of iteration {iteration} says {got}")
    return state.modules[0].params


def load_champion(path, template):
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck

    return ck.load_state(str(path), template)


# --- playing ------------------------------------------------------------------------------------


class Player:
    """Whole episodes with every seat fixed, as `league_eval.Evaluator` plays them (the same keys give
    the same episodes), keeping what the scores need: the NAV change at the midpoint and at the final
    book's value, orders, trades, positions and prices."""

    def __init__(self, env, mcfg, script_size):
        from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
            continuousDoubleAuctionEnv,
        )

        import jax

        mark = dict(env.config, terminal_valuation="mark")
        self.env = continuousDoubleAuctionEnv(mark)
        self.book_env = continuousDoubleAuctionEnv(dict(mark, terminal_valuation="liquidation"))
        self.mcfg, self.script_size = mcfg, script_size
        self._run = jax.jit(self._episodes)

    def _episodes(self, stack, rows, key):
        import jax
        import jax.numpy as jnp

        from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob
        from gym_continuousDoubleAuction_jax.train import rollout

        env, a = self.env, self.env.cfg.action
        n_envs, n_seats = rows.shape
        scripted = rows == SCRIPT
        seats = jnp.where(scripted, rollout.RANDOM, rows)  # a script draws its price as random does
        k_reset, k_run = jax.random.split(key)
        states, obs, _ = env.reset_batch(jax.random.split(k_reset, n_envs))
        nav0, opening = states.accs.nav[:, :n_seats], states.last_price

        def keep(done, old, new):
            return jnp.where(done.reshape(done.shape + (1,) * (old.ndim - 1)), old, new)

        def body(carry, k):
            states, obs, done, nav, book_nav, count = carry
            k_act, k_step = jax.random.split(k)
            acts = rollout.act(self.mcfg, stack, obs, seats, k_act, a.size_low, a.size_high)[0]
            buy = jax.random.bernoulli(jax.random.fold_in(k_act, 1), shape=rows.shape)
            quote = jnp.where(buy, LIMIT_BUY, LIMIT_SALE).astype(acts["category"].dtype)
            acts = dict(acts)
            acts["category"] = jnp.where(scripted, quote, acts["category"])
            acts["size"] = jnp.where(scripted, self.script_size, acts["size"])
            sent = env.action_from(rollout.env_actions(a, self.mcfg.heads, acts, seats))
            keys = jax.random.split(k_step, n_envs)
            new, out = jax.vmap(env.step)(states, sent, keys)
            # the two valuations differ only in what the last step of the horizon pays
            ending = ~done & (states.t_step + 1 >= states.horizon)
            at_book = jax.lax.cond(
                ending.any(),
                lambda: jax.vmap(self.book_env.step)(states, sent, keys)[1].end_nav,
                lambda: out.end_nav,
            )
            live = out.reported & ~done[:, None]
            cat = acts["category"]
            step = jnp.stack(
                [
                    live,
                    live & jnp.isin(cat, jnp.asarray(BUYS)),
                    live & jnp.isin(cat, jnp.asarray(SALES)),
                    jnp.where(live, out.info.num_trades_step[:, :n_seats], 0),
                ],
                axis=-1,
            )
            states = jax.tree_util.tree_map(lambda o, f: keep(done, o, f), states, new)
            nav = jnp.where(done[:, None], nav, out.end_nav)
            book_nav = jnp.where(done[:, None], book_nav, at_book)
            obs = keep(done, obs, out.obs)
            done = done | out.all_terminated | out.all_truncated
            return (states, obs, done, nav, book_nav, count + step), None

        count = jnp.zeros((n_envs, n_seats, 4), jnp.int64)
        init = (states, obs, jnp.zeros(n_envs, bool), nav0, nav0, count)
        horizon = int(env.cfg.state.time_left_horizon)
        states, _, _, nav, book_nav, count = jax.lax.scan(
            body, init, jax.random.split(k_run, horizon)
        )[0]
        bid, ask = jax.vmap(ob.best)(states.book)
        two_sided = (states.book.qty > 0).any(-1).all(-1)
        mid = jnp.where(two_sided, (bid + ask) / 2 * env.cfg.tick, states.last_price)
        position = states.accs.net_position[:, :n_seats]
        return nav0, nav, book_nav, count, position, mid / opening

    def play(self, params, rows, key):
        """`rows[e, s]`: who plays seat `s` of episode `e`, an index into `params`, `RANDOM` or `SCRIPT`."""
        import jax
        import jax.numpy as jnp

        stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *params)
        got = self._run(stack, jnp.asarray(rows, jnp.int32), key)
        nav0, nav, book_nav, count, position, price = map(np.asarray, got)
        nav0 = nav0.astype(np.float64)
        return {
            "mid": (nav - nav0) / nav0,
            "book": (book_nav - nav0) / nav0,
            "count": count,  # live steps, new buys, new sales, trades
            "position": position,
            "price": price,  # final over opening
        }


def swapped(a, b, episodes):
    """The seating of a match: the two seats swap every episode."""
    return [[a, b] if e % 2 == 0 else [b, a] for e in range(episodes)]


def interval(x, t95):
    """The mean over episodes and its 95% interval."""
    x = np.asarray(x, np.float64)
    half = t95 * x.std(ddof=1) / math.sqrt(len(x))
    return {"mean": float(x.mean()), "low": float(x.mean() - half), "high": float(x.mean() + half)}


def summary(episodes, at, learner, t95):
    """One match (the episodes `at`), seen from the seat that `learner` plays in each."""
    rows, got = episodes["rows"][at], {k: v[at] for k, v in episodes.items() if k != "rows"}
    e = np.arange(len(rows))
    mine = np.argmax(rows == learner, axis=1)
    steps, buys, sales, trades = got["count"][e, mine].sum(axis=0).tolist()
    out = {}
    for name in ("mid", "book"):
        own, other = got[name][e, mine], got[name][e, 1 - mine]
        out[name] = {"own": interval(own, t95), "difference": interval(own - other, t95)}
    return out | {
        "sell_share": sales / max(buys + sales, 1),
        "trades_a_step": trades / max(steps, 1),
        "final_over_opening": float(np.median(got["price"])),
        "final_position": float(got["position"][e, mine].mean()),
    }


def early_check(cfg, out, seed, params):
    """Play the learner against the random trader. Raises `Stop` when it hardly trades or trades one way."""
    import jax

    from gym_continuousDoubleAuction_jax.train import rollout

    ec = cfg["early_check"]
    env, mcfg, _ = start_networks(cfg, out, seed)
    rows = np.asarray(swapped(0, rollout.RANDOM, ec["episodes"]))
    key = jax.random.fold_in(jax.random.PRNGKey(ec["seed"]), seed)
    episodes = Player(env, mcfg, cfg["score"]["script_size"]).play([params], rows, key)
    got = summary(episodes | {"rows": rows}, np.ones(len(rows), bool), 0, cfg["score"]["t_95"])
    got["iteration"] = ec["iteration"]
    got["ok"] = bool(
        ec["min_sell_share"] <= got["sell_share"] <= ec["max_sell_share"]
        and got["trades_a_step"] >= ec["min_trades"]
    )
    write_json(out / f"s{seed}" / "early_check.json", got)
    if not got["ok"]:
        raise Stop(
            f"early check: sales {got['sell_share']:.0%} of new orders, "
            f"{got['trades_a_step']:.3f} trades a step"
        )


# --- training -----------------------------------------------------------------------------------


def hooked_train(cfg, out, seed):
    """`train.train` with the plan's extras: the early check, a copy of every champion, the time limit."""
    from gym_continuousDoubleAuction_jax import config_loader
    from gym_continuousDoubleAuction_jax.train import checkpoint as ck
    from gym_continuousDoubleAuction_jax.train import train as tr
    from gym_continuousDoubleAuction_jax.train.callbk import league as jl

    rc = run_config(cfg, out, seed)
    done = saves(cfg, out, seed)
    if done:
        rc = run_config(cfg, out, seed, is_restore=True)
    run_dir, check_at = Path(rc.run_dir), cfg["early_check"]["iteration"]
    champions = run_dir / "champions"
    champions.mkdir(parents=True, exist_ok=True)
    # a crash between the save and the end of the check must not skip it
    if max(done, default=0) >= check_at and not (run_dir / "early_check.json").exists():
        early_check(cfg, out, seed, load_save(cfg, out, seed, check_at))

    times = run_dir / "times.jsonl"
    before = [json.loads(x) for x in times.read_text().splitlines()] if times.exists() else []
    ends = {}
    for _, at, attempt in before:
        ends[attempt] = max(ends.get(attempt, at), at)
    spent, attempt = sum(end - begin for begin, end in ends.items()), time.time()
    first = []

    write, save, add, constants = (
        tr.append_progress,
        ck.save_checkpoint,
        jl.ChampionStore.add,
        config_loader.constants,
    )

    def timed(result, path):
        write(result, path)
        it, at = result["training_iteration"], time.time()
        with open(times, "a") as fh:
            fh.write(json.dumps([it, at, attempt]) + "\n")
        if not first:
            first.extend((it, at))  # the rate leaves out the first iteration's compile
        elif it - first[0] >= cfg["time_check_after"]:  # a rate over a few iterations misleads
            rate = (at - first[1]) / (it - first[0])
            hours = (spent + at - attempt + rate * (rc.num_iters - it)) / 3600
            if hours > cfg["time_limit_hours"]:
                raise Stop(f"time limit: on course for {hours:.2f} hours at iteration {it}")

    def checked(root, keep, iteration, state, *args, **kwargs):
        path = save(root, keep, iteration, state, *args, **kwargs)
        if iteration == check_at:
            early_check(cfg, out, seed, state["modules"][0].params)
        return path

    def kept(store, champion_id, params):
        slot = add(store, champion_id, params)
        (champions / champion_id).mkdir(exist_ok=True)
        ck.save_state(str(champions / champion_id), params)
        return slot

    tr.append_progress, ck.save_checkpoint, jl.ChampionStore.add = timed, checked, kept
    config_loader.constants = lambda group: constants(group) | cfg["constants"].get(group, {})
    try:
        return tr.train(rc)
    finally:
        tr.append_progress, ck.save_checkpoint, jl.ChampionStore.add = write, save, add
        config_loader.constants = constants


def train_one(cfg, out, seed):
    """One seed, in this process. A stopped one leaves `stop.json` and exits with `STOPPED`."""
    from gym_continuousDoubleAuction_jax.train.callbk import capacity, nav_audit

    if cfg["early_check"]["iteration"] % cfg["run"]["chkpt_freq"]:
        raise SystemExit("the early check's iteration must be a save (chkpt_freq)")
    try:
        hooked_train(cfg, out, seed)
        return
    except (Stop, nav_audit.NavConservationError, capacity.CapacityError) as exc:
        reason = f"{type(exc).__name__}: {exc}"
    except Exception as exc:
        if "RESOURCE_EXHAUSTED" not in str(exc):
            raise
        reason = f"out of memory: {exc}"
    write_json(out / f"s{seed}" / "stop.json", {"reason": reason, "time": now()})
    print("stopped:", reason, flush=True)
    sys.exit(STOPPED)


def git(*args):
    return subprocess.run(
        ["git", "-C", str(ROOT), *args], capture_output=True, text=True, check=False
    ).stdout.strip()


def train_all(cfg, config_path, out, commit, seeds):
    # asked in another process, so that this one holds no GPU memory while the seeds train
    ask = [sys.executable, "-c", "import jax; print(jax.devices())"]
    device = subprocess.run(ask, capture_output=True, text=True, check=True).stdout.strip()
    if commit is None:
        commit = git("rev-parse", "HEAD") or "unknown"
        commit += "-dirty" if git("status", "--porcelain") else ""
    out.mkdir(parents=True, exist_ok=True)
    path = out / "manifest.json"
    man = read_json(path) if path.exists() else {"runs": {}}
    man.setdefault("starts", []).append(
        {
            "commit": commit,
            "command": [sys.executable, *sys.argv],
            "device": device,
            "start": now(),
            "seeds": seeds,
        }
    )
    man["config"] = cfg
    for seed in seeds:
        name = f"s{seed}"
        rec = man["runs"].setdefault(name, {"attempts": []})
        codes = [a.get("exit") for a in rec["attempts"]]
        if 0 in codes or STOPPED in codes:
            continue
        crashes = sum(c is not None for c in codes)
        while crashes < 2:  # one restart after a crash, from the last save
            rec["attempts"].append({"start": now(), "commit": commit})
            write_json(path, man)
            cmd = [sys.executable, str(Path(__file__).resolve()), "one", "--seed", str(seed)]
            cmd += ["--config", str(config_path), "--out", str(out)]
            with open(out / f"{name}.log", "a") as log:
                code = subprocess.run(cmd, stdout=log, stderr=log, check=False).returncode
            rec["attempts"][-1].update(end=now(), exit=code)
            if code == STOPPED:
                rec["stopped"] = read_json(out / name / "stop.json")["reason"]
            write_json(path, man)
            print(now(), name, "exit", code, rec.get("stopped", ""), flush=True)
            if code in (0, STOPPED):
                break
            crashes += 1
        else:
            sys.exit(f"{name} failed twice; see {out / (name + '.log')}")


# --- scoring ------------------------------------------------------------------------------------


def history(cfg, out, seed, max_step):
    """From `progress.jsonl`: every champion match and crowning, and at every save the share of games
    against a champion and the learner's trades a step. A restart replays iterations: the last wins."""
    lines = (out / f"s{seed}" / "progress.jsonl").read_text().splitlines()
    by_iteration = {r["training_iteration"]: r for r in map(json.loads, lines)}
    freq, last = cfg["run"]["chkpt_freq"], cfg["run"]["num_iters"]
    matches, at_saves = [], []
    for it, record in sorted(by_iteration.items()):
        league = record["league"] or {}
        if league.get("promoted") or league.get("refused_head_to_head"):
            matches.append(
                {
                    "iteration": it,
                    "crowned": league["champions"][-1] if league["promoted"] else None,
                    "match": league.get("gate"),
                    "threshold": league["threshold"],
                    "learner_return": record["module_stats"]["policy_0"]["return"],
                }
            )
        if it % freq == 0 or it == last:
            stats = record["module_stats"]
            own = stats.get("policy_0")
            random = stats.get("policy_1", {}).get("episodes", 0)
            # the learner plays every game, so the others were against a champion, also one
            # replaced since, which the statistics no longer name
            at_saves.append(
                {
                    "iteration": it,
                    "champion_share": 1 - random / own["episodes"] if own else None,
                    "trades_a_step": own["trades"] / max_step if own else None,
                }
            )
    return matches, at_saves


def score_seed(cfg, out, seed):
    """The checks of one finished seed, and its episodes."""
    import jax

    from gym_continuousDoubleAuction_jax.train import rollout

    sc, last, t95 = cfg["score"], cfg["run"]["num_iters"], cfg["score"]["t_95"]
    n, rnd = sc["episodes"], rollout.RANDOM
    env, mcfg, untrained = start_networks(cfg, out, seed)
    player = Player(env, mcfg, sc["script_size"])
    matches, at_saves = history(cfg, out, seed, cfg["run"]["max_step"])
    champions = [m["crowned"] for m in matches if m["crowned"]]
    params = [load_save(cfg, out, seed, last), untrained]
    params += [load_champion(out / f"s{seed}" / "champions" / c, untrained) for c in champions]

    # the final test: one batch, each match a block of `n` episodes
    blocks = {"vs_random": (0, swapped(0, rnd, n)), "vs_untrained": (0, swapped(0, 1, n))}
    for k, champion in enumerate(champions):
        blocks[f"vs_{champion}"] = (0, swapped(0, k + 2, n))
    blocks["script_vs_random"] = (SCRIPT, swapped(SCRIPT, rnd, n))

    def play(blocks, params, key):
        rows = np.concatenate([np.asarray(r) for _, r in blocks.values()])
        episodes = player.play(params, rows, key) | {"rows": rows}
        got, start = {}, 0
        for name, (learner, block) in blocks.items():
            at = np.zeros(len(rows), bool)
            at[start : start + len(block)] = True
            start += len(block)
            got[name] = summary(episodes, at, learner, t95)
        return got, episodes

    key = jax.random.fold_in(jax.random.PRNGKey(sc["final_seed"]), seed)
    final, episodes = play(blocks, params, key)
    raw = {f"s{seed}_final_{k}": v for k, v in episodes.items()}

    curve = {}
    for it in sc["saves"]:
        key = jax.random.fold_in(jax.random.fold_in(jax.random.PRNGKey(sc["save_seed"]), seed), it)
        pair = {"vs_random": blocks["vs_random"], "vs_untrained": blocks["vs_untrained"]}
        curve[str(it)], episodes = play(pair, [load_save(cfg, out, seed, it), untrained], key)
        raw |= {f"s{seed}_{it}_{k}": v for k, v in episodes.items()}

    # the first two blocks are the two checks' episodes
    price = raw[f"s{seed}_final_price"][: 2 * n]
    outside = float(((price < sc["price_low"]) | (price > sc["price_high"])).mean())
    checks = {"beats_random": "vs_random", "beats_old_self": "vs_untrained"}
    good = {
        v: all(final[m][v]["difference"]["low"] > 0 for m in checks.values())
        for v in ("mid", "book")
    }
    result = {
        "good": good["mid"],
        "final_over_opening": float(np.median(price)),
        "share_of_prices_outside": outside,
        "may_be_price_pushing": outside > sc["price_share"],
        "good_at_book": good["book"],
        "gain_may_be_on_paper_only": good["mid"] and not good["book"],
        "checks": {name: final[m]["mid"]["difference"] for name, m in checks.items()},
        "final": final,
        "saves": curve,
        "champion_matches": matches,
        "training_at_saves": at_saves,
    }
    return result, raw


def verdict(seeds, sc):
    good = sum(bool(s["good"]) for s in seeds.values())
    if good >= sc["good_for_pass"]:
        return "PASS"
    return "INCONCLUSIVE" if good >= sc["good_for_inconclusive"] else "FAIL"


def score(cfg, out):
    seeds, raw, start = {}, {}, time.time()
    for seed in cfg["seeds"]:
        stop = out / f"s{seed}" / "stop.json"
        if stop.exists():
            check = out / f"s{seed}" / "early_check.json"
            price = read_json(check)["final_over_opening"] if check.exists() else None
            seeds[f"s{seed}"] = {
                "good": False,
                "stopped": read_json(stop)["reason"],
                "final_over_opening": price,  # of the early check, if it was reached
            }
            continue
        if cfg["run"]["num_iters"] not in saves(cfg, out, seed):
            sys.exit(f"s{seed} has neither finished nor been stopped; run train first")
        seeds[f"s{seed}"], episodes = score_seed(cfg, out, seed)
        raw |= episodes
    result = {
        "verdict": verdict(seeds, cfg["score"]),
        "final_over_opening": {k: s["final_over_opening"] for k, s in seeds.items()},
        "seeds": seeds,
        "seconds": round(time.time() - start, 1),
    }
    write_json(out / "score.json", result)
    np.savez_compressed(out / "score_episodes.npz", **raw)
    brief = {k: result[k] for k in ("verdict", "final_over_opening", "seconds")}
    brief["seeds"] = {
        k: {x: s[x] for x in ("good", "checks", "stopped") if x in s} for k, s in seeds.items()
    }
    print(json.dumps(brief, indent=1))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=("train", "one", "score"))
    ap.add_argument("--config", type=Path, default=HERE / "config.json")
    ap.add_argument("--out", type=Path, help="the output folder (default: runs/<id>)")
    ap.add_argument("--commit", help="the commit it runs from (default: ask git)")
    ap.add_argument("--seed", type=int, help="one seed of the plan (default: all)")
    args = ap.parse_args(argv)
    if not args.config.exists():
        args.config = HERE / args.config
    cfg = read_json(args.config)
    if args.seed is not None and args.seed not in cfg["seeds"]:
        ap.error(f"seed {args.seed} is not in the plan: {cfg['seeds']}")
    out = (args.out or ROOT / "runs" / cfg["id"]).resolve()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if args.what == "train":
        seeds = cfg["seeds"] if args.seed is None else [args.seed]
        train_all(cfg, args.config.resolve(), out, args.commit, seeds)
    elif args.what == "one":
        train_one(cfg, out, args.seed)
    else:
        score(cfg, out)


if __name__ == "__main__":
    main()
