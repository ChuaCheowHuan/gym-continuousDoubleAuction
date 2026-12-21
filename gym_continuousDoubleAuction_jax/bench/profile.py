"""Where does a step spend its time? (Phase 4 speed pass)

Takes a batch of environments some steps into an episode and times, on its own, each piece of
`step_core` as the batch runs it: the whole step, the liquidation pass, the private observation of
every agent, the arrival-order loop, and the frame. Each is jitted and `vmap`ped over the batch, so
what is timed is what the batched step pays.

    python gym_continuousDoubleAuction_jax/bench/profile.py --envs 4096
"""

import argparse
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))


def _stub_gymnasium_if_missing():
    try:
        import gymnasium  # noqa: F401
    except ImportError:
        for name in ("gymnasium", "gymnasium.envs", "gymnasium.envs.registration"):
            sys.modules[name] = types.ModuleType(name)
        sys.modules["gymnasium.envs.registration"].register = lambda *a, **k: None


def timed(fn, *args, repeats=5):
    import jax

    jax.block_until_ready(fn(*args))
    best = None
    for _ in range(repeats):
        t0 = time.perf_counter()
        jax.block_until_ready(fn(*args))
        dt = time.perf_counter() - t0
        best = dt if best is None else min(best, dt)
    return best


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--envs", type=int, default=4096)
    ap.add_argument("--agents", type=int, default=4)
    ap.add_argument("--warm", type=int, default=20)
    ap.add_argument("--capacity", type=int, default=None)
    args = ap.parse_args()
    _stub_gymnasium_if_missing()
    import jax
    import jax.numpy as jnp

    from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
        continuousDoubleAuctionEnv,
    )
    from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
    from gym_continuousDoubleAuction_jax.envs.exchg import liquidation_helper as lh
    from gym_continuousDoubleAuction_jax.envs.exchg import state_helper as sh

    kw = {} if args.capacity is None else {"book_capacity": args.capacity}
    env = continuousDoubleAuctionEnv({"num_of_agents": args.agents}, **kw)
    cfg, n = env.cfg, args.envs
    keys = jax.random.split(jax.random.PRNGKey(0), n)
    states, _, _ = jax.jit(env.reset_batch)(keys)
    warm = jax.jit(jax.vmap(lambda s, k: env.rollout(s, k, args.warm)[0]))
    states = warm(states, jax.random.split(jax.random.PRNGKey(1), n))
    jax.block_until_ready(states)
    acts = jax.vmap(env.sample_action)(jax.random.split(jax.random.PRNGKey(2), n))
    ks = jax.random.split(jax.random.PRNGKey(3), n)
    rows = {}
    rows["whole step"] = timed(jax.jit(jax.vmap(env.step_auto)), states, acts, ks)
    rows["liquidation pass"] = timed(
        jax.jit(
            jax.vmap(
                lambda s: lh.liquidate(cfg.liquidation, s.book, s.accs, s.liq, ~s.done, s.tape)
            )
        ),
        states,
    )
    public = jax.vmap(lambda s: sh.stack(cfg.state, s.obs.frames, s.obs.prev_mid))(states)
    rows["observation of every agent"] = timed(
        jax.jit(
            jax.vmap(
                lambda s, p: jax.vmap(lambda i: xh._observe(cfg, s, p, i, 1)[0])(
                    jnp.arange(cfg.n_agents)
                )
            )
        ),
        states,
        public,
    )
    rows["step without auto-reset"] = timed(jax.jit(jax.vmap(env.step)), states, acts, ks)
    rows["a reset"] = timed(jax.jit(env.reset_batch), ks)
    rows["the next frame"] = timed(
        jax.jit(
            jax.vmap(
                lambda s: sh.prep_next_state(
                    cfg.state, s.obs, s.book, s.last_price, xh._steptrades(cfg, s.tape)
                )[1]
            )
        ),
        states,
    )
    rows["decode + snapshot"] = timed(
        jax.jit(jax.vmap(lambda s: sh.snapshot(cfg.state, s.book))), states
    )
    # what a step costs with one piece replaced by a stub of the same shape: the difference is that
    # piece's share. Each variant is a fresh `jit`, built while the stub is in place.
    from unittest import mock

    from gym_continuousDoubleAuction_jax.envs.agent import trader as jt
    from gym_continuousDoubleAuction_jax.envs.exchg import info_helper as ih
    from gym_continuousDoubleAuction_jax.envs.orderbook import orderbook as ob

    real_place, real_info, real_private = jt.place_order, ih.set_info, sh.private_state

    def no_place(book, accs, *a, **k):
        return book, accs, ob._no_fills(book), ob.Resting(jnp.int32(0), jnp.int32(0))

    def no_info(
        accs, liq, reward, terms, drawdown, mark2, pass_agents, nclip, book, last, tick=1.0
    ):
        return real_info(
            accs, liq, reward, terms, drawdown, 0, pass_agents, nclip, book, last, tick
        )

    def no_private(cfg_, acfg, book, accs, me, last, elapsed, allow, steps_left=0):
        return jnp.zeros(cfg_.snapshot_dim * 0 + 41, jnp.float32)

    variants = {
        "without the orders (place_order stubbed)": mock.patch.object(jt, "place_order", no_place),
        "without the private block (stubbed)": mock.patch.object(sh, "private_state", no_private),
    }
    for name, patch in variants.items():
        with patch:
            fresh = continuousDoubleAuctionEnv({"num_of_agents": args.agents}, **kw)
            rows[name] = timed(jax.jit(jax.vmap(fresh.step)), states, acts, ks)
    del real_place, real_private
    total = rows["whole step"]
    print(f"{n} environments, {args.agents} agents, capacity {cfg.book_capacity}")
    for k, v in rows.items():
        print(f"  {k:<30} {v * 1e3:9.2f} ms  {v / total * 100:5.1f}% of the step")


if __name__ == "__main__":
    main()
