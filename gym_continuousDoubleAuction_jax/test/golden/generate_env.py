"""Generate the env and step fixtures from gym-CDA, the reference (issue #548).

    python gym_continuousDoubleAuction_jax/test/golden/generate_env.py

Real gym-CDA envs run the seeded scenarios of the env-level test files. For each, the fixture
stores what the JAX side needs as input (the books and accounts the env reached, packed, and the
numbers the env drew) and gym-CDA's answers. Each builder below names the test file it serves.
Regenerate only on purpose, with the reason in the commit message.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # run by path, as the drift test does

from generate_common import HERE, module, packed_state, round_units, write  # noqa: E402  (puts the reference on sys.path)

import numpy as np  # noqa: E402

from frozen import digest, pack, render_cases, unpack  # noqa: E402

from gym_continuousDoubleAuction.envs.continuousDoubleAuction_env import continuousDoubleAuctionEnv  # noqa: E402


def _seed_spaces(env, seed):
    """Seed every agent's action space, so the random actions a scenario samples repeat."""
    for i, space in enumerate(env.action_spaces.values()):
        space.seed(seed * 100 + i)


def _env(agents=4, seed=3, **extra):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents, **extra})
    env.reset(seed=seed)
    return env


def _last2(env):
    return int(float(env.LOB.tape[-1]["price"]) * 2) if env.LOB.tape else 0


# --- test_action_helper.py ------------------------------------------------------------------------


def action_cases():
    t = module("test_action_helper.py")
    env = _env()
    out = {
        "config": {
            "min_size": env.min_size,
            "mkt_max_size": env.mkt_max_size,
            "limit_size_multiple": env.limit_size_multiple,
            "category_n": env._act["category_n"],
            "k_rows": env.k_rows,
            "mask_enabled": env.action_mask_enabled,
            "mkt_order_max": env.mkt_order_max,
            "limit_order_max": env.limit_order_max,
        }
    }
    decode = []
    for ref, a in t.decode_inputs():
        env.reference_price = lambda ref=ref: float(ref)
        want = env._set_action_mkt_depth("agent_0", a)
        if want["side"] is None:
            decode.append(None)
        else:
            price = -1.0 if want["type"] == "market" else int(want["price"])
            decode.append([want["side"], want["type"], int(want["size"]), int(want["slot"]), price])
    out["decode"] = decode

    env = _env()
    env.reference_price = lambda: 56.0
    outs = t.step_actions(env.agents)
    acts = env.set_actions(outs)
    out["set_actions"] = {
        "agents": list(env.agents),
        "acting": [int(a["ID"].split("_")[1]) for a in acts],
        "passes": sorted(env.pass_agents),
    }

    for seed in t.MASK_SEEDS:
        env = _env(agents=5)
        _seed_spaces(env, seed)
        states = []
        for step in range(t.MASK_STEPS):
            env.step({a: env.action_spaces[a].sample() for a in env.agents})
            if step % 2:
                continue
            state = packed_state(env.LOB, env.traders)
            state.update(ref=int(env.reference_price()), last2=_last2(env), allow=[], masks=[])
            for me, tr in enumerate(env.traders[:5]):
                n_bid = sum(1 for o in env.LOB.bids.order_map.values() if int(o.trade_id) == me)
                n_ask = sum(1 for o in env.LOB.asks.order_map.values() if int(o.trade_id) == me)
                state["allow"].append(bool(tr.allow_multiple_orders_per_level))
                state["masks"].append([int(x) for x in env.action_mask_for(tr, n_bid, n_ask)])
            states.append(state)
        out[f"mask/{seed}"] = states

    from decimal import Decimal

    env = _env(agents=3)
    tr = env.traders[0]
    ref = int(env.reference_price())
    sweep = {"state": packed_state(env.LOB, env.traders), "ref": ref, "masks": []}
    for cash in range(0, ref + 15):
        tr.acc.cash = Decimal(cash)
        tr.acc.nav = Decimal(cash)
        sweep["masks"].append([int(x) for x in env.action_mask_for(tr, 0, 0)])
    out["cash_sweep"] = sweep
    return out


# --- test_state_helper.py -------------------------------------------------------------------------


def _trades(entries):
    return [
        [float(e["price"]), float(e["quantity"]), (e.get("init_party") or {}).get("side") == "bid"]
        for e in entries
    ]


class _Recorder:
    """Wrap `prep_next_state` and `reset_traders_agg_LOB` to record their inputs and outputs."""

    def __init__(self, env):
        self.env, self.steps, self.reset = env, [], None
        env_prep, env_reset = env.prep_next_state, env.reset_traders_agg_LOB

        def post(public=None):
            out = {
                "frames": pack(np.stack(env.obs_history)),
                "raw": pack(env.agg_LOB_raw),
                "mid": float(env.mid_price()),
                "ref": float(env.reference_price()),
                "prev_mid": float(env._prev_frame_mid),
            }
            out["public"] = pack(env._stack(env._prev_frame_mid) if public is None else public)
            return out

        def pre(start):
            tape = list(env.LOB.tape)[start:]
            return {
                "state": packed_state(env.LOB),
                "last": float(env.last_price),
                "trades": _trades(tape),
            }

        def prep():
            before = pre(env._tape_cursor)
            public = env_prep()
            self.steps.append({"pre": before, "post": post(public)})
            return public

        def reset():
            before = pre(0)
            result = env_reset()
            self.reset = {"pre": before, "post": post()}
            return result

        env.prep_next_state, env.reset_traders_agg_LOB = prep, reset


def _recorded(seed, agents=5, steps=0, **extra):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents, **extra})
    rec = _Recorder(env)
    env.reset(seed=seed)
    _seed_spaces(env, seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    return env, rec


def _crowd(env, rng, orders, bid_prices, ask_prices, owners):
    for _ in range(orders):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = bid_prices(rng) if side == "bid" else ask_prices(rng)
        env.LOB.process_order(
            {
                "type": "limit",
                "side": side,
                "price": price,
                "quantity": int(rng.integers(1, 9)),
                "trade_id": int(rng.integers(0, owners)),
            },
            False,
            False,
        )


def state_cases():
    t = module("test_state_helper.py")
    env, rec = _recorded(0)
    out = {
        "layout": {
            "rows_hist_extra": [env.k_rows, env.n_hist, env.extra_dim],
            "dims": [env.snapshot_dim, env.book_dim, env.limit_max_size, env.min_tick],
            "log_mid_centre": float(env.log_mid_centre),
        },
        "reset": rec.reset,
    }
    for seed in t.RUN_SEEDS:
        _env_, rec = _recorded(seed, steps=t.RUN_STEPS)
        out[f"run/{seed}"] = {"reset": rec.reset, "steps": rec.steps}
    _env_, rec = _recorded(1, steps=40, trade_history=3)
    out["tape_run"] = {"reset": rec.reset, "steps": rec.steps}

    env, _ = _recorded(4, agents=6)
    _crowd(
        env,
        np.random.default_rng(9),
        150,
        lambda r: int(r.integers(60, 90)),
        lambda r: int(r.integers(110, 140)),
        6,
    )
    env.set_agg_LOB()
    out["snapshot"] = {"state": packed_state(env.LOB), "raw": pack(env.agg_LOB_raw)}

    env, _ = _recorded(3)  # its action spaces seeded by `_recorded`
    private = []
    for step in range(40):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
        env.agent_traders[step % 5].acc.num_unmatched_step = step % 3  # the refusal flag
        if step % 2:
            continue
        state = packed_state(env.LOB, env.traders)
        trs = env.agent_traders
        state.update(
            last=float(env.last_price),
            elapsed=step + 1,
            allow=[bool(tr.allow_multiple_orders_per_level) for tr in trs],
            want=pack(np.stack([env.set_private_state(tr, elapsed_steps=step + 1) for tr in trs])),
        )
        private.append(state)
    out["private"] = private

    env, _ = _recorded(4, agents=6)
    ref = 100
    _crowd(
        env,
        np.random.default_rng(5),
        120,
        lambda r: ref - int(r.integers(0, 12)),
        lambda r: ref + int(r.integers(0, 12)),
        3,
    )
    env.reference_price = lambda: float(ref)
    own = []
    for me in range(3):
        bid, ask, nb, na = env.own_book(env.agent_traders[me])
        own.append({"bid": pack(bid), "ask": pack(ask), "counts": [int(nb), int(na)]})
    out["own_book"] = {"state": packed_state(env.LOB), "ref": ref, "want": own}

    for n in (0, 3):
        env, _ = _recorded(0, trade_history=n)
        out[f"bounds/{n}"] = {"low": pack(env.obs_low), "high": pack(env.obs_high)}

    env, rec = _recorded(2, steps=10)
    out["clip"] = {
        "public": pack(np.asarray(unpack(rec.steps[-1]["post"]["public"]), np.float32)),
        "private": pack(env.set_private_state(env.agent_traders[0], elapsed_steps=5)),
    }

    env, _ = _recorded(4, agents=6)
    _crowd(
        env,
        np.random.default_rng(8),
        120,
        lambda r: 100 - int(r.integers(1, 30)),
        lambda r: 100 + int(r.integers(1, 30)),
        3,
    )
    env.set_agg_LOB()  # gym-CDA reads its prices off the last snapshot
    horizon = int(env.time_left_horizon)
    elapsed = [1, horizon, 3 * horizon]
    crowded = packed_state(env.LOB, env.traders)
    crowded.update(last=float(env.last_price), elapsed=elapsed, allow=[], want=[])
    for me in range(3):
        tr = env.agent_traders[me]
        crowded["allow"].append(bool(tr.allow_multiple_orders_per_level))
        crowded["want"].append([pack(env.set_private_state(tr, elapsed_steps=e)) for e in elapsed])
    out["crowded"] = crowded
    return out


# --- test_exogenous.py ----------------------------------------------------------------------------


class Rec:
    """A numpy generator that logs what it is asked for (`test_exogenous._draws` parses the log)."""

    def __init__(self, rng, log):
        self.rng, self.log = rng, log

    def standard_normal(self):
        v = float(self.rng.standard_normal())
        self.log.append(("n", v))
        return v

    def random(self):
        v = float(self.rng.random())
        self.log.append(("u", v))
        return v

    def integers(self, low, high=None):
        v = int(self.rng.integers(low, high))
        self.log.append(("i", int(low), int(high), v))
        return v


def _gym_orders(lob):
    return sorted(
        (s, int(o.price), int(o.quantity), int(o.trade_id))
        for s, tree in ((0, lob.bids), (1, lob.asks))
        for o in tree.order_map.values()
    )


def _gym_world(t, env):
    """`test_exogenous.world_answer` of a gym-CDA env, digested."""
    fields = {
        f: [
            int(getattr(tr.acc, f)) if f == "net_position" else round_units(getattr(tr.acc, f))
            for tr in env.traders
        ]
        for f in t.WORLD_MONEY
    }
    fields.update({f: [int(getattr(tr.acc, f)) for tr in env.traders] for f in t.WORLD_COUNTS})
    return digest(t.world_answer(_gym_orders(env.LOB), env.LOB.time, fields))


def _exo_run(t, exo, seed, steps):
    env = continuousDoubleAuctionEnv(
        {"num_of_agents": 4, "exogenous": exo, "init_cash": 20000, "max_step": 40}
    )
    m = env.exogenous
    has_replay = bool(exo["replay"].get("path"))
    run = {
        "horizon_max": int(env.settings.max_step_max),
        "tick": float(env.min_tick),
        "first_id": int(m.traders[0].ID),
        "multiple": bool(m.traders[0].allow_multiple_orders_per_level),
        "steps": [],
    }
    log, size_log = [], []
    reset_orig, before_orig = m.reset, m.before_actions

    def reset(env_):
        pre = packed_state(env_.LOB, env_.traders)
        last = float(env_.last_price)
        reset_orig(env_)
        u_row = 0.0
        if has_replay and exo["replay"]["start"] == "random":
            last_row = max(0, len(m.frames) - int(env_.episode_horizon) - 1)
            u_row = (m.row0 + 0.5) / (last_row + 1)
        run["reset"] = {
            "pre": pre,
            "last": last,
            "u_row": u_row,
            "horizon": int(env_.episode_horizon),
            "world": _gym_world(t, env_),
            "last_after": float(env_.last_price),
            "anchor": float(m.anchor),
            "row0": int(m.row0),
            "path": [float(x) for x in m.path],
        }
        m.rng, m.size_rng = Rec(m.rng, log), Rec(m.size_rng, size_log)

    def before(env_):
        step = {
            "pre": packed_state(env_.LOB, env_.traders),
            "last2": _last2(env_),
            "t": int(env_.t_step),
        }
        log.clear(), size_log.clear()
        want = before_orig(env_)
        step.update(
            log=[list(e) for e in log],
            size_log=[list(e) for e in size_log],
            world=_gym_world(t, env_),
            value=float(m.value),
            orders=[[int(o["ID"].split("_")[1]), o["side"], int(o["size"])] for o in want],
            last2_after=_last2(env_),
        )
        run["steps"].append(step)
        return want

    m.reset, m.before_actions = reset, before
    env.reset(seed=seed)
    for space in env.action_spaces.values():
        space.seed(seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
        run["steps"][-1]["tape"] = len(env.LOB.tape)
    return run


def exo_cases():
    import tempfile
    from pathlib import Path

    from gym_continuousDoubleAuction.envs.exchg import exogenous as gx

    t = module("test_exogenous.py")
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = t._csv(Path(tmp) / "book.csv")
        for key, (kind, seed, steps) in t.EXO_RUNS.items():
            out[key] = _exo_run(t, t.exo_config(kind, path), seed, steps)
        frames = gx.load_frames(path, 4)
        out["validation"] = {
            "frames": [
                pack(a) for a in (frames.bid_px, frames.bid_sz, frames.ask_px, frames.ask_sz)
            ],
        }
    refused = []
    for over in t.BAD:
        try:
            gx.validate(
                gx.merged(t.ex.config_loader.env_default("exogenous"), {"enabled": True, **over})
            )
            refused.append(False)
        except ValueError:
            refused.append(True)
    out["validation"]["refused"] = refused

    def market():
        env = continuousDoubleAuctionEnv(
            {"num_of_agents": 4, "exogenous": t._exo(**t.HOLDERS), "init_cash": 20000}
        )
        env.reset(seed=3)
        return env, env.exogenous

    env, m = market()
    m.anchor, m.path = 2.0, [2.0]
    m.rng = Rec(type("R", (), {"standard_normal": lambda s: -50.0, "random": lambda s: 0.99})(), [])
    m._advance(env)
    out["floor"] = {"tick": float(env.min_tick), "value": float(m.path[-1])}

    env, m = market()
    maker = m.traders[0]
    cases = []
    for anchor in t.MAKER_ANCHORS:
        for tr in env.traders:
            tr.cancel_all_orders(env.LOB)
        m.mm_anchor[maker.ID] = anchor
        pre = packed_state(env.LOB, env.traders)
        m._make(env, maker)
        cases.append({"pre": pre, "world": _gym_world(t, env)})
        for tr in env.traders:
            tr.cancel_all_orders(env.LOB)
    out["makers"] = {"tick": float(env.min_tick), "maker": int(maker.ID), "cases": cases}
    return out


# --- test_exchg_helper.py --------------------------------------------------------------------------


def _episode(t, env_cfg, seed, steps, shocks):
    """One gym-CDA episode with seeded random actions: per step the inputs the JAX exchange takes
    and what the env answered (`test_exchg_helper._run` reads it)."""
    from decimal import Decimal

    env = continuousDoubleAuctionEnv(env_cfg)
    n_a = int(env_cfg["num_of_agents"])
    m = env.exogenous
    log, size_log, shuffled = [], [], []
    if m is not None:
        reset_orig = m.reset

        def reset(env_):
            reset_orig(env_)
            m.rng, m.size_rng = Rec(m.rng, log), Rec(m.size_rng, size_log)

        m.reset = reset
    orig_shuffle = env.rand_exec_seq

    def shuffle(actions, seed_=None):
        out = orig_shuffle(actions, seed_)
        shuffled[:] = [a["ID"] for a in out]
        return out

    env.rand_exec_seq = shuffle
    obs, _ = env.reset(seed=seed)
    for i, space in enumerate(env.action_spaces.values()):
        space.seed(seed * 100 + i)
    u_row = 0.0
    if (
        m is not None
        and m.frames is not None
        and env_cfg["exogenous"]["replay"]["start"] == "random"
    ):
        last = max(0, len(m.frames) - int(env.episode_horizon) - 1)
        u_row = (m.row0 + 0.5) / (last + 1)
    price = m.anchor if (m is not None and m.frames is None) else float(env.last_price)

    def world():
        ledger = {f: [round_units(getattr(tr.acc, f)) for tr in env.traders] for f in t.LEDGER}
        counts = {f: [int(getattr(tr.acc, f)) for tr in env.traders] for f in t.COUNTS}
        done = [int(a.split("_")[1]) for a in env.done_set]
        answer = t.world_answer(
            _gym_orders(env.LOB), env.LOB.time, ledger, counts, done, env.t_step
        )
        return {"world": digest(answer), "last_price": float(env.last_price)}

    run = {
        "reset": {
            "price": float(price),
            "horizon": int(env.episode_horizon),
            "u_row": u_row,
            "obs": pack(np.stack([obs[f"agent_{i}"] for i in range(n_a)])),
            **world(),
        },
        "steps": [],
    }
    n_slots = n_a + (0 if m is None else len(m.traders))
    n_makers = 0 if m is None else int(env_cfg["exogenous"]["market_makers"]["count"])
    for s in range(steps):
        if env.t_step >= env.episode_horizon or not env.agents:
            break
        for agent, amount in (shocks or {}).get(s, ()):  # cash lost outside the market
            env.traders[agent].acc.cash -= Decimal(amount)
        acts = {a: env.action_spaces[a].sample() for a in env.agents}
        cat, size = np.zeros(n_a, np.int32), np.zeros(n_a, np.float32)
        px, off, slot = np.zeros(n_a, np.int32), np.zeros(n_a, np.int32), np.zeros(n_a, np.int32)
        for a, v in acts.items():
            i = int(a.split("_")[1])
            cat[i], size[i] = int(v["category"]), float(np.asarray(v["size"]).reshape(-1)[0])
            px[i], off[i], slot[i] = int(v["price"]), int(v["price_offset"]), int(v["order_slot"])
        log.clear(), size_log.clear()
        n_tape = sum(int(tr.acc.num_trades) for tr in env.traders)
        obs, rew, term, trunc, info = env.step(acts)
        slots = []
        for aid in shuffled:
            k = int(aid.split("_")[1])
            slots.append(k if k < n_a else k - n_makers)
        order = slots + [i for i in range(n_slots) if i not in slots]
        live = [i for i in range(n_a) if f"agent_{i}" in obs]
        infos = [info[f"agent_{i}"] for i in live]
        step = {
            "act": [pack(np.stack([cat, px, off, slot])), pack(size)],
            "order": order,
            "log": None if m is None else [list(e) for e in log],
            "size_log": None if m is None else [list(e) for e in size_log],
            **world(),
            "live": live,
            # per live agent: [reward, NAV, cash], [terminated, passed], the info's integers, the terms
            "floats": pack(
                np.array(
                    [
                        [float(rew[f"agent_{i}"]), float(inf["NAV"]), float(inf["cash"])]
                        for i, inf in zip(live, infos)
                    ],
                    np.float64,
                ).reshape(-1, 3)
            ),
            "flags": pack(
                np.array(
                    [
                        [bool(term[f"agent_{i}"]), bool(inf["is_pass_action"])]
                        for i, inf in zip(live, infos)
                    ],
                    bool,
                ).reshape(-1, 2)
            ),
            "ints": pack(
                np.array([[int(inf[f]) for f in t.INFO_INTS] for inf in infos], np.int64).reshape(
                    -1, len(t.INFO_INTS)
                )
            ),
            "terms": pack(
                np.array(
                    [[inf["reward_terms"][n] for n in t.TERMS] for inf in infos], np.float64
                ).reshape(-1, len(t.TERMS))
            ),
            "all": [bool(term["__all__"]), bool(trunc["__all__"])],
            "agents": [int(a.split("_")[1]) for a in env.agents],
            "fills": sum(int(tr.acc.num_trades) for tr in env.traders) - n_tape,
            "fundamental": None if m is None else float(env.exogenous.value),
        }
        if s % t.OBS_EVERY == 0 and live:
            step["obs"] = pack(np.stack([obs[f"agent_{i}"] for i in live]))
        run["steps"].append(step)
    return run


def exchg_episodes():
    """The episodes of `test_exchg_helper.episodes` and `test_levels_mode.LEVEL_EPISODES`."""
    import tempfile
    from pathlib import Path

    t = module("test_exchg_helper.py")
    with tempfile.TemporaryDirectory() as tmp:
        path = t._csv(Path(tmp) / "book.csv")
        cases = {**t.episodes(path), **module("test_levels_mode.py").LEVEL_EPISODES}
        return {
            key: _episode(t, env_cfg, seed, steps, shocks)
            for key, (env_cfg, seed, steps, shocks, _exo) in cases.items()
        }


# --- test_env.py and test_levels_mode.py: the interface ---------------------------------------------


def interface_cases():
    from gym_continuousDoubleAuction.envs import layout_version as gym_layout

    e, lv = module("test_env.py"), module("test_levels_mode.py")
    gym = continuousDoubleAuctionEnv(e.CONFIG)
    space = gym.action_spaces["agent_0"]
    obs, info = continuousDoubleAuctionEnv(e.CONFIG).reset(seed=0)
    out = {
        "stamps": {
            "default": gym_layout.layout_stamp(),
            "trade_history=3": gym_layout.layout_stamp(trade_history=3),
            "levels": gym_layout.layout_stamp(book_mode="levels"),
        },
        "spaces": {
            "obs_dim": int(gym.observation_space.shape[0]),
            "heads": {
                k: int(space[k].n) for k in ("category", "order_slot", "price", "price_offset")
            },
            "agents": list(gym.possible_agents),
            "size": [float(space["size"].low[0]), float(space["size"].high[0])],
        },
        "reset": {
            "width": int(obs["agent_0"].shape[0]),
            "horizon": int(info["agent_0"]["episode_horizon"]),
        },
    }
    rnd = continuousDoubleAuctionEnv(e.RANDOM_HORIZON)
    drawn = set()
    for k in range(40):
        rnd.reset(seed=k)
        drawn.add(int(rnd.episode_horizon))
    out["random_horizons"] = sorted(drawn)
    gym = continuousDoubleAuctionEnv(e.CONFIG)
    gym.reset(seed=0)
    _seed_spaces(gym, 0)
    steps = 0
    while True:
        _, _, term, trunc, _ = gym.step({a: gym.action_spaces[a].sample() for a in gym.agents})
        steps += 1
        if term["__all__"] or trunc["__all__"]:
            break
    out["episode_steps"] = steps
    theirs, _ = continuousDoubleAuctionEnv(dict(e.TRADE_BLOCK, is_render=False)).reset(seed=0)
    book = 4 * 48
    out["trade_block"] = {
        "width": int(theirs["agent_0"].shape[0]),
        "block_zero": not theirs["agent_0"][book : book + 6].any(),
    }
    space = continuousDoubleAuctionEnv(lv.SPACE).observation_space
    out["levels_space"] = {
        "dim": int(space.shape[0]),
        "low": pack(space.low),
        "high": pack(space.high),
    }
    return out


# --- test_reward_and_done.py -----------------------------------------------------------------------


def _stepped(agents=5, seed=0, steps=15):
    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    env.reset(seed=seed)
    _seed_spaces(env, seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    return env


def reward_cases():
    from decimal import Decimal

    from gym_continuousDoubleAuction.envs.exchg.reward_helper import RewardModel
    from gym_continuousDoubleAuction_jax.envs.account import money
    from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh

    t = module("test_reward_and_done.py")
    UNIT = money.UNIT
    out = {"coefficients": [getattr(RewardModel(), k) for k in rh.RewardConfig._fields]}
    for seed in t.REWARD_SEEDS:
        env = _stepped(seed=seed)
        rng = np.random.default_rng(seed)
        branches = dict(loss=0, gain=0, deeper=0, recovered=0, override=0)
        trials = []
        for trial in range(t.TRIALS):
            coefs = t.trial_coefficients(rng)
            model = RewardModel(**coefs)
            dd_prev = []
            for tr in env.agent_traders:
                acc = tr.acc
                start = Decimal(acc.init_nav)
                acc.prev_nav = (
                    start + Decimal(int(rng.integers(-300, 300))) * Decimal("0.01") * start / 100
                )
                acc.nav = (
                    acc.prev_nav
                    + Decimal(int(rng.integers(-400, 400))) / Decimal(1000) * start / 10
                )
                acc.max_nav = (
                    max(acc.nav, acc.prev_nav) + Decimal(int(rng.integers(0, 3))) * start / 50
                )
                if trial % 3 == 0:  # a NAV above the recorded peak: the drawdown floors at zero
                    acc.max_nav = acc.nav - start / 100
                acc.drawdown = float(int(rng.integers(0, 5)) * 123457) / UNIT * 1e3
                acc.order_step_placed = int(rng.integers(0, 4))
                acc.num_trades_step = int(rng.integers(0, 4))
                acc.num_passive_fills_step = int(rng.integers(0, 4))
                acc.num_unmatched_step = int(rng.integers(0, 3))
                dd_prev.append(round(acc.drawdown * UNIT))
            case = {"coefs": coefs, "state": packed_state(None, env.traders), "dd": dd_prev}
            nav_d = prev_d = None
            if trial % 5 == 4:  # a terminal or liquidation valuation overrides both
                branches["override"] += 1
                nav_d = [
                    Decimal(tr.acc.nav) - Decimal(int(rng.integers(0, 40)))
                    for tr in env.agent_traders
                ]
                prev_d = [
                    Decimal(tr.acc.prev_nav) - Decimal(int(rng.integers(0, 90)))
                    for tr in env.agent_traders
                ]
            case["nav"] = None if nav_d is None else [money.to_units(x) for x in nav_d]
            case["prev"] = None if prev_d is None else [money.to_units(x) for x in prev_d]
            rewards, terms, drawdown = [], [], []
            for i, tr in enumerate(env.agent_traders):
                nav_i = None if nav_d is None else nav_d[i]
                prev_i = None if prev_d is None else prev_d[i]
                prev_dd, res = float(tr.acc.drawdown), {}
                model.set_reward(res, tr, nav_i, prev_i)
                rewards.append(float(res[f"agent_{tr.ID}"]))
                terms.append([float(tr.acc.reward_terms[name]) for name in rh.TERMS])
                drawdown.append(round(float(tr.acc.drawdown) * UNIT))
                change = float(tr.acc.drawdown) - prev_dd
                nav_change = float(
                    (nav_i if nav_i is not None else tr.acc.nav)
                    - (prev_i if prev_i is not None else tr.acc.prev_nav)
                )
                branches["loss" if nav_change < 0 else "gain"] += 1
                branches["deeper" if change > 0 else "recovered"] += change != 0 or 0
            case.update(reward=rewards, terms=pack(np.array(terms, np.float64)), drawdown=drawdown)
            trials.append(case)
        out[f"reward/{seed}"] = {"trials": trials, "branches": branches}

    out["loss_base"] = packed_state(None, _stepped().traders)

    for seed in t.BANKRUPT_SEEDS:
        env = _stepped(seed=seed, steps=10)
        rng = np.random.default_rng(seed)
        for _ in range(80):
            side = "bid" if rng.random() < 0.5 else "ask"
            price = (
                100 - int(rng.integers(1, 20)) if side == "bid" else 100 + int(rng.integers(1, 20))
            )
            owner = int(rng.integers(0, len(env.agent_traders)))
            tr = env.agent_traders[owner]
            order = {
                "type": "limit",
                "side": side,
                "price": price,
                "quantity": int(rng.integers(1, 5)),
                "trade_id": owner,
            }
            env.LOB.process_order(order, False, False)
            # gym-CDA's trader escrows what it rests; mirror it so the cancel has something to return
            tr.acc.cash_on_hold += Decimal(price) * order["quantity"]
            tr.acc.cash -= Decimal(price) * order["quantity"]
        bankrupt = [0, 2] if seed != 1 else [1]
        for i in bankrupt:
            env.agent_traders[i].acc.nav = Decimal(int(rng.integers(-50, 0)))
        env.agent_traders[bankrupt[0]].acc.nav = Decimal(0)  # NAV of exactly zero is bankrupt
        env.done_set.add("agent_3")  # one trader already out in an earlier step
        env.agent_traders[3].acc.nav = Decimal(-5)  # still bankrupt, but not terminated again
        case = {
            "state": packed_state(env.LOB, env.traders),
            "done0": [f"agent_{tr.ID}" in env.done_set for tr in env.agent_traders]
            + [False] * (len(env.traders) - len(env.agent_traders)),
            "bankrupt": bankrupt,
        }
        dones = {}
        for tr in env.agent_traders:
            dones = env.set_done(dones, tr)
        case.update(
            book_after=[list(o) for o in _gym_orders(env.LOB)],
            cash=[money.to_units(tr.acc.cash) for tr in env.traders],
            hold=[money.to_units(tr.acc.cash_on_hold) for tr in env.traders],
            newly=sorted(int(k.split("_")[1]) for k, v in dones.items() if v),
            done=sorted(int(a.split("_")[1]) for a in env.done_set),
        )
        out[f"bankrupt/{seed}"] = case

    env = _stepped(agents=4, steps=3)
    n = len(env.agent_traders)
    status = env.episode_status
    cases = []
    for t_step, horizon, n_out in t.ALL_DONE_CASES:
        status.done_set = {f"agent_{i}" for i in range(n_out)}
        term, trunc, agents = status.set_all_done(
            {}, [f"agent_{i}" for i in range(n)], n, t_step, horizon
        )
        cases.append(
            {
                "all_terminated": bool(term["__all__"]),
                "all_truncated": bool(trunc["__all__"]),
                "terminated": [bool(term[f"agent_{i}"]) for i in range(n)],
                "agents": [int(a.split("_")[1]) for a in agents],
            }
        )
    out["all_done"] = {
        "n": n,
        "cases": cases,
        "is_live": [bool(env.is_live(tr)) for tr in env.agent_traders],
    }
    return out


# --- test_terminal_value.py -----------------------------------------------------------------------


def _valued_world(seed, agents=5, depth=80, scale=1):
    from decimal import Decimal

    env = continuousDoubleAuctionEnv({"num_of_agents": agents})
    env.reset(seed=seed)
    _seed_spaces(env, seed)
    for _ in range(8):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    rng = np.random.default_rng(seed)
    for _ in range(depth):
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(1, 15)) if side == "bid" else 100 + int(rng.integers(1, 15))
        env.LOB.process_order(
            {"type": "limit", "side": side, "price": price, "quantity": int(rng.integers(1, 5)) * scale,
             "trade_id": int(rng.integers(0, agents))}, False, False)  # fmt: skip
    for tr in env.agent_traders:
        q = int(rng.integers(-40, 41)) * (1 if rng.random() < 0.8 else 0)
        a = tr.acc
        a.net_position = q
        entry = int(rng.integers(80, 120))
        a.cost_basis = Decimal(abs(q) * entry)
        mark = int(rng.integers(80, 120))
        a.position_val = (
            Decimal(abs(q) * mark) if q >= 0 else Decimal(2 * abs(q) * entry - abs(q) * mark)
        )
        a.nav = Decimal(int(rng.integers(5000, 15000)))
    return env


def terminal_cases():
    from gym_continuousDoubleAuction.envs.exchg import terminal_value as gym_tv

    t = module("test_terminal_value.py")

    def navs(env, haircut, fee, sharing):
        want = gym_tv.terminal_navs(env.LOB, env.agent_traders, haircut, fee, sharing)
        return [round_units(want[tr.ID]) for tr in env.agent_traders]

    out = {}
    for seed in t.NAV_SEEDS:
        env = _valued_world(seed)
        case = {"state": packed_state(env.LOB, env.traders)}
        for sharing in t.tv.SHARINGS:
            for haircut in t.HAIRCUTS:
                for fee in t.FEES:
                    case[f"{sharing}/{haircut}/{fee}"] = navs(env, haircut, fee, sharing)
        out[f"navs/{seed}"] = case
    for seed in t.WALK_SEEDS:
        for scale, depth in t.WALKS:
            env = _valued_world(seed, depth=depth, scale=scale)
            if depth == 0:
                for tree in (env.LOB.bids, env.LOB.asks):
                    for oid in list(tree.order_map):
                        tree.remove_order_by_id(oid)
            case = {"state": packed_state(env.LOB, env.traders), "agents": len(env.agent_traders)}
            for sharing in t.tv.SHARINGS:
                case[sharing] = navs(env, 0.5, 3, sharing)
            out[f"walk/{seed}/{scale}/{depth}"] = case
    env = next(
        e
        for e in map(_valued_world, range(10))
        if {tr.acc.net_position > 0 for tr in e.agent_traders if tr.acc.net_position}
        == {True, False}
    )
    case = {"state": packed_state(None, env.traders), "agents": len(env.agent_traders)}
    for value in t.SETTLEMENT_VALUES:
        case[str(value)] = [
            round_units(gym_tv.settlement_nav(tr, value)) for tr in env.agent_traders
        ]
    out["settlement"] = case
    return out


# --- test_info_helper.py ---------------------------------------------------------------------------


def info_cases():
    from gym_continuousDoubleAuction.envs.exchg.info_helper import InfoBuilder
    from gym_continuousDoubleAuction_jax.envs.exchg import reward_helper as rh

    t = module("test_info_helper.py")
    out = {}
    for seed, one_sided in t.INFO_CASES:
        env = continuousDoubleAuctionEnv({"num_of_agents": 5})
        env.reset(seed=seed)
        for space in env.action_spaces.values():
            space.seed(seed)
        for _ in range(25):
            env.step({a: env.action_spaces[a].sample() for a in env.agents})
        if one_sided:
            for oid in list(env.LOB.asks.order_map):
                env.LOB.cancel_order("ask", oid)
        rng = np.random.default_rng(seed)
        for tr in env.agent_traders:
            a = tr.acc
            a.num_obs_clipped_step = int(rng.integers(0, 5))
            a.num_liquidations_step = int(rng.integers(0, 2))
            a.liquidated_book_qty_step = int(rng.integers(0, 9))
            a.liquidated_adl_qty_step = int(rng.integers(0, 9))
            a.adl_qty_step = int(rng.integers(0, 9))
            a.liquidation_steps_left = int(rng.integers(0, 4))
            a.order_step_placed = int(rng.integers(0, 4))
            a.num_rejected_step = int(rng.integers(0, 3))
            a.num_passive_fills_step = int(rng.integers(0, 3))
            a.drawdown = float(rng.integers(0, 5000)) / 10
        env.set_market_snapshot()
        mark = env.mark_price()
        passes = {f"agent_{tr.ID}" for tr in env.agent_traders if tr.ID % 2 == 0}
        case = {
            "state": packed_state(env.LOB, env.traders),
            "liq": {k: [int(getattr(tr.acc, f)) for tr in env.traders] for k, f in t.LIQ.items()},
            "reward": [float(tr.acc.reward) for tr in env.agent_traders],
            "terms": pack(
                np.array(
                    [[tr.acc.reward_terms[k] for k in rh.TERMS] for tr in env.agent_traders],
                    np.float64,
                )
            ),
            "drawdown": [round_units(tr.acc.drawdown) for tr in env.traders],
            "mark2": int(mark * 2),
            "passes": [f"agent_{tr.ID}" in passes for tr in env.traders],
            "clipped": [int(tr.acc.num_obs_clipped_step) for tr in env.traders],
            "last_price": float(env.last_price),
        }
        infos = {}
        for tr in env.agent_traders:
            InfoBuilder().set_info(
                infos, tr, mark=mark, pass_agents=passes, last_price=env.last_price,
                best_bid=env.best_bid, best_ask=env.best_ask, spread=env.spread, model_actions=None,
            )  # fmt: skip

        def plain(v):
            if v is None or isinstance(v, (bool, str)):
                return v
            if isinstance(v, dict):
                return {k: plain(x) for k, x in v.items()}
            return float(v)

        keys = (*t.MAPPING, "NAV", "is_pass_action", "reward_terms", *t.MARKET)
        case["infos"] = [
            {k: plain(infos[f"agent_{tr.ID}"][k]) for k in keys} for tr in env.agent_traders
        ]
        out[f"{seed}/{one_sided}"] = case
    return out


# --- test_liquidation_helper.py --------------------------------------------------------------------


def _liq_make(seed, mode, margin=0.3, horizon=3, fee=0, cash=3000, agents=6, steps=25, cut=True):
    from decimal import Decimal

    env = continuousDoubleAuctionEnv(
        {
            "num_of_agents": agents,
            "liquidation": mode,
            "maintenance_margin": margin,
            "liquidation_horizon": horizon,
            "taker_fee_bps": fee,
            "maker_fee_bps": 0,
            "init_cash": cash,
        }
    )
    env.reset(seed=seed)
    rng = np.random.default_rng(seed)
    for space in env.action_spaces.values():
        space.seed(seed)
    for _ in range(steps):
        env.step({a: env.action_spaces[a].sample() for a in env.agents})
    for _ in range(60):  # depth from every trader, with the escrow its order would hold
        side = "bid" if rng.random() < 0.5 else "ask"
        price = 100 - int(rng.integers(0, 15)) if side == "bid" else 100 + int(rng.integers(0, 15))
        who = int(rng.integers(0, agents))
        qty = int(rng.integers(1, 6))
        order = {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": who}
        trades, rest = env.LOB.process_order(order, False, False)
        if trades:  # it crossed: the book changed more than this test wants to model
            continue
        acc = env.traders[who].acc
        acc.cash -= Decimal(price * qty)
        acc.cash_on_hold += Decimal(price * qty)
    if cut:
        for tr in env.agent_traders:
            if rng.random() < 0.7:
                tr.acc.cash -= Decimal(int(rng.integers(0, 4000)))
    env.mark_to_mkt()
    return env


def _liq_inputs(env):
    return {
        "state": packed_state(env.LOB, env.traders),
        "steps_left": [int(tr.acc.liquidation_steps_left) for tr in env.traders],
        "done": [f"agent_{tr.ID}" in env.done_set for tr in env.traders],
        "last2": _last2(env),
    }


def _liq_result(t, env):
    ledger = {
        f: [
            int(getattr(tr.acc, f))
            if f in ("num_trades", "num_trades_step", "fill_qty_step", "net_position")
            else round_units(getattr(tr.acc, f))
            for tr in env.traders
        ]
        for f in t.LEDGER
    }
    liq = {name: [int(getattr(tr.acc, f)) for tr in env.traders] for name, f in t.LIQ_FIELDS}
    answer = t.liq_answer(_gym_orders(env.LOB), env.LOB.time, ledger, _last2(env), liq)
    return {
        "answer": digest(answer),
        "vwap": [round_units(tr.acc.entry_vwap) for tr in env.traders],
    }


def _liq_once(t, env):
    """gym-CDA's state, then one `liquidate()`; the result None where gym-CDA refuses."""
    case = _liq_inputs(env)
    try:
        env.liquidate()
        case["result"] = _liq_result(t, env)
    except RuntimeError:
        case["result"] = None
    return case


def liquidation_cases():
    from decimal import Decimal

    from gym_continuousDoubleAuction.envs.exchg.liquidation_helper import LiquidationEngine

    t = module("test_liquidation_helper.py")
    original = LiquidationEngine.__dict__["_pro_rata"]  # the staticmethod itself, to put back

    def exact(traders, quantity, available):
        shares = t.exact_pro_rata(
            [(tr.ID, abs(tr.acc.net_position)) for tr in traders], quantity, available
        )
        return [(tr, shares[tr.ID]) for tr in traders]

    out = {}
    LiquidationEngine._pro_rata = staticmethod(exact)
    try:
        for mode, margin, horizon, fee in t.ENGINE_CASES:
            for seed in t.ENGINE_SEEDS:
                env = _liq_make(seed, mode, margin, horizon, fee)
                case = _liq_inputs(env)
                case["rounds"] = []
                for _ in range(horizon + 2 if mode == "gradual_adl" else 1):
                    env.liquidate()
                    case["rounds"].append(_liq_result(t, env))
                out[f"engine/{mode}/{margin}/{horizon}/{fee}/{seed}"] = case

        def fresh(source="mid", **extra):
            env = continuousDoubleAuctionEnv(
                {"num_of_agents": 5, "mark_price_source": source, "init_cash": 3000, **extra}
            )
            env.reset(seed=1)
            return env

        def post(env, side, price, who=0, qty=3):
            env.LOB.process_order(
                {"type": "limit", "side": side, "price": price, "quantity": qty, "trade_id": who},
                False,
                False,
            )

        for source in ("mid", "last"):
            for state in t.MARK_STATES:
                env = fresh(source)
                if state in ("bid only", "two sided"):
                    post(env, "bid", 97)
                if state in ("ask only", "two sided"):
                    post(env, "ask", 104)
                if state.startswith("tape"):
                    post(env, "bid", 99, 1)
                    post(env, "ask", 101, 2)
                    env.LOB.process_order(
                        {"type": "market", "side": "bid", "quantity": 1, "trade_id": 3},
                        False,
                        False,
                    )
                    if state == "tape, one side":
                        for oid in list(env.LOB.asks.order_map):
                            env.LOB.cancel_order("ask", oid)
                want = env.mark_price()
                out[f"mark/{source}/{state}"] = {
                    "state": packed_state(env.LOB),
                    "last2": _last2(env),
                    "want2": 0 if want is None else int(want * 2),
                }

        rng = np.random.default_rng(11)
        checked = dict(breach=0, no_breach=0, touch=0, no_touch=0, short=0, long=0)
        trials = []
        for _ in range(100):
            fee = int(rng.choice([0, 7, 25]))
            margin = float(rng.choice([0.1, 0.3, 0.9]))
            env = fresh(liquidation="market_adl", maintenance_margin=margin, taker_fee_bps=fee)
            for side, price in (
                ("bid", 90 + int(rng.integers(0, 8))),
                ("ask", 102 + int(rng.integers(0, 8))),
            ):
                if rng.random() < 0.6:  # sometimes a side is empty: no touch
                    post(env, side, price)
            engine = env.liquidation_engine
            mark = env.mark_price()
            if mark is None:
                continue
            for tr in env.agent_traders:
                tr.acc.net_position = int(rng.integers(-30, 31))
                tr.acc.nav = Decimal(int(rng.integers(-500, 6000)))
            case = {
                "margin": margin,
                "state": packed_state(env.LOB, env.traders),
                "mark2": int(mark * 2),
                "breach": [],
                "price": [],
            }
            for tr in env.agent_traders:
                breach = bool(engine.in_breach(tr, mark))
                case["breach"].append(breach)
                checked["breach" if breach else "no_breach"] += 1
                if tr.acc.net_position == 0:
                    case["price"].append(None)
                    continue
                case["price"].append(int(engine._bankruptcy_price(tr, mark)))
                checked["short" if tr.acc.net_position < 0 else "long"] += 1
                if tr.acc.nav <= 0:
                    has = (
                        env.LOB.get_best_ask()
                        if tr.acc.net_position < 0
                        else env.LOB.get_best_bid()
                    ) is not None
                    checked["touch" if has else "no_touch"] += 1
            trials.append(case)
        out["trigger"] = {"trials": trials, "checked": checked}

        env = fresh()
        decimals = []
        for case in t.pro_rata_cases():
            if case is None:
                decimals.append(None)
                continue
            positions, quantity = case
            for tr, q in zip(env.agent_traders, positions):
                tr.acc.net_position = q
            opposite = [tr for tr in env.agent_traders if tr.acc.net_position > 0]
            available = sum(abs(tr.acc.net_position) for tr in opposite)
            decimals.append(
                {str(tr.ID): int(v) for tr, v in original.__func__(opposite, quantity, available)}
            )
        out["pro_rata"] = decimals
        out["fresh"] = packed_state(None, fresh().traders)

        zero_cases = []
        for seed in range(6):
            env = _liq_make(seed, "off", cut=False)
            targets = [
                tr
                for tr in env.agent_traders
                if any(o.trade_id == tr.ID for o in env.LOB.bids.order_map.values())
            ]
            if len(targets) < 2:
                continue
            zero, above = targets[:2]
            zero.acc.cash -= Decimal(zero.acc.nav)  # NAV exactly 0
            above.acc.cash -= Decimal(above.acc.nav) - Decimal(1)  # NAV exactly 1
            env.mark_to_mkt()
            case = _liq_once(t, env)
            case.update(seed=seed, zero=int(zero.ID), above=int(above.ID))
            zero_cases.append(case)
        out["zero_equity"] = zero_cases

        for edit in ("broke", "flat"):
            cases = []
            for seed in range(14):
                env = _liq_make(seed, "gradual_adl", 0.9, 4)
                round0 = _liq_once(t, env)
                if round0["result"] is None:
                    continue
                case = {"seed": seed, "round0": round0, "edited": None}
                under = [tr for tr in env.agent_traders if tr.acc.liquidation_steps_left > 0]
                if under:
                    victim = under[0]
                    if edit == "broke":
                        victim.acc.cash -= Decimal(victim.acc.nav) + 5
                    else:
                        victim.acc.net_position = 0
                        victim.acc.position_val = victim.acc.cost_basis = victim.acc.entry_vwap = (
                            Decimal(0)
                        )
                    env.mark_to_mkt()
                    for tr in env.traders:
                        for f in (
                            "num_liquidations_step",
                            "liquidated_book_qty_step",
                            "liquidated_adl_qty_step",
                            "adl_qty_step",
                        ):
                            setattr(tr.acc, f, 0)
                    case["edited"] = _liq_once(t, env)
                cases.append(case)
            out[f"gradual/{edit}"] = cases

        dead = []
        for seed in range(40):
            env = _liq_make(seed, "market_adl", 0.9)
            mark = env.mark_price()
            breached = [
                tr for tr in env.agent_traders if env.liquidation_engine.in_breach(tr, mark)
            ]
            if not breached:
                continue
            sign = 1 if breached[0].acc.net_position < 0 else -1  # the holders its ADL would use
            holders = [tr for tr in env.agent_traders if tr.acc.net_position * sign > 0]
            if len(holders) < 2:
                continue
            gone = max(holders, key=lambda tr: abs(tr.acc.net_position))
            env.done_set.add(f"agent_{gone.ID}")
            case = _liq_once(t, env)
            case.update(seed=seed, out=int(gone.ID))
            dead.append(case)
        out["dead_holder"] = dead
    finally:
        LiquidationEngine._pro_rata = original
    return out


FIXTURES = {
    "interface_cases.json": (interface_cases, render_cases),
    "liquidation_cases.json": (liquidation_cases, render_cases),
    "info_cases.json": (info_cases, render_cases),
    "terminal_cases.json": (terminal_cases, render_cases),
    "reward_cases.json": (reward_cases, render_cases),
    "exchg_episodes.json": (exchg_episodes, render_cases),
    "action_cases.json": (action_cases, render_cases),
    "state_cases.json": (state_cases, render_cases),
    "exo_cases.json": (exo_cases, render_cases),
}


if __name__ == "__main__":
    write(HERE, FIXTURES)
