"""The environment: the counterpart of gym-CDA's `envs/continuousDoubleAuction_env.py`.

gym-CDA's env is an object that mutates itself and speaks RLlib's `MultiAgentEnv` protocol, one
Python call per step. This one is a pair of pure functions over an `EnvState`, so many environments
run side by side under `vmap` and a rollout is a `lax.scan`:

* `reset(key)` and `step(state, action, key)` are `exchg_helper.reset` and `step` with the
  environment's settings bound;
* `step_auto` ends an episode the way a vectorised trainer wants: when the step ends the episode
  (every agent out, or the horizon), the returned state is the first state of a fresh episode, and
  the step's own last observation is kept in `terminal_obs`;
* `sample_action` draws from the action space gym-CDA's `act_space` builds (a uniform draw per
  head), what `CDA_rand` feeds the agents;
* `reset_batch` and `step_batch` are the vmapped forms.

The horizon of an episode is drawn at reset (`episode_length_mode: "random"`), as in gym-CDA.
RLlib's agent-ID dictionaries become arrays over agents: row `i` is `agent_i`, and `reported` says
whether that agent is still in the episode (gym-CDA stops emitting a terminated agent).
"""

from typing import NamedTuple, Optional

import jax
import jax.numpy as jnp

from . import layout_version
from .exchg import exchg_helper as xh
from .research import action as ra

_F = jnp.float64
_I = jnp.int32


class AutoOut(NamedTuple):
    """What `step_auto` returns besides the state."""

    obs: jax.Array  # float32 [n_agents, D]: the next observation (a fresh episode's, if `done`)
    terminal_obs: jax.Array  # float32 [n_agents, D]: the step's own observation
    reward: jax.Array  # float64 [n_agents]
    reported: jax.Array  # bool [n_agents]: the agent was live, so its row is a transition
    terminated: jax.Array  # bool [n_agents]: terminated on this step
    done: jax.Array  # bool: the episode is over (all terminated, or the horizon)
    all_terminated: jax.Array  # bool
    all_truncated: jax.Array  # bool
    info: object  # `info_helper.Info`, rows over all traders
    fundamental: jax.Array  # float64: the hidden fundamental (0 with no background traders)
    nav_residual: Optional[jax.Array] = (
        None  # int64: sum(NAV) + fees - starting cash over every trader (money units) of the step's own state; 0 when money is conserved
    )


def nav_residual(accs):
    """What the ledger has created (+) or destroyed (-): the traders' NAVs plus the fees they paid the
    exchange, less the cash they started with. Exact in integer money units; 0 while money is
    conserved (gym-CDA's `sum(NAV) + fees_collected == starting cash`)."""
    return accs.nav.sum() + accs.fees_paid.sum() - accs.init_nav.sum()


class continuousDoubleAuctionEnv:
    """A configured exchange. `config` is a gym-CDA env config dict (`num_of_agents`, `init_cash`,
    `max_step`, ...); every key it leaves out is read from `config/env_defaults.json`."""

    def __init__(self, config=None, book_capacity=None, frames=None):
        self.config = dict(config or {})
        self.cfg = xh.from_config(self.config, book_capacity=book_capacity)
        self.frames = frames
        self.num_of_agents = self.cfg.n_agents
        self.obs_dim = xh.obs_dim(self.cfg)
        self.agent_ids = [f"agent_{i}" for i in range(self.cfg.n_agents)]
        research_action = self.cfg.research.action
        #: "gym" (the exchange's five heads) or "research" (the three-head action overlay)
        self.action_kind = "gym" if research_action is None else "research"
        self.action_heads = (
            layout_version.action_head_sizes(self.cfg.action)
            if research_action is None
            else ra.head_sizes(research_action)
        )

    # --- the spaces -------------------------------------------------------------------------

    def sample_action(self, key) -> xh.AnyAction:
        """One action per agent, uniform over every head of the action space: the category, the
        price level, the price offset and the order slot over their ranges, the size over
        `[size_low, size_high]` (with the three-head action overlay: the target and the two offsets)."""
        a, n = self.cfg.action, self.cfg.n_agents
        if self.cfg.research.action is not None:
            return ra.sample(self.cfg.research.action, key, n)
        k = jax.random.split(key, 5)
        return xh.Action(
            category=jax.random.randint(k[0], (n,), 0, a.category_n),
            size=jax.random.uniform(k[1], (n,), jnp.float32, a.size_low, a.size_high),
            price=jax.random.randint(k[2], (n,), 0, a.k_rows),
            price_offset=jax.random.randint(k[3], (n,), 0, a.price_offset_n),
            order_slot=jax.random.randint(k[4], (n,), 0, a.max_own_orders + 1),
        )

    def noop_action(self) -> xh.AnyAction:
        """Every agent passes (with the three-head action overlay: heads for a flat position and no quotes)."""
        n = self.cfg.n_agents
        if self.cfg.research.action is not None:
            return ra.flat(self.cfg.research.action, n)
        z = jnp.zeros(n, _I)
        return xh.Action(z, jnp.zeros(n, jnp.float32), z, z + self.cfg.action.neutral_offset, z)

    def action_from(self, heads: dict):
        """The env's action from a policy's head dict (`train.model.action_dist`): the five-head `Action`, or the three-head one."""
        if self.cfg.research.action is not None:
            return ra.Action(heads["target"], heads["bid_offset"], heads["ask_offset"])
        return xh.Action(
            heads["category"],
            heads["size"],
            heads["price"],
            heads["price_offset"],
            heads["order_slot"],
        )

    # --- an episode -------------------------------------------------------------------------

    def reset(self, key):
        """Start an episode. Returns (state, observations [n_agents, D], info), `info` holding
        the drawn `episode_horizon`, the `fundamental` (0 with no background traders) and, under a
        `market_variety`, the drawn `market` (an `exchg_helper.Market`, gym-CDA's reset info `market`)."""
        state, obs = xh.reset(self.cfg, key, self.frames)
        info = {
            "episode_horizon": state.horizon,
            "fundamental": self._fundamental(state),
        }
        if state.market is not None:
            info["market"] = state.market
        return state, obs, info

    def _fundamental(self, state):
        if not self.cfg.exogenous.enabled:
            return jnp.asarray(0.0, _F)
        from .exchg import exogenous as ex

        return ex.value(state.exo)

    def step(self, state, action: xh.Action, key):
        """One step, no auto-reset. Returns (state, `exchg_helper.StepOut`)."""
        return xh.step(self.cfg, state, action, key, self.frames)

    def step_auto(self, state, action: xh.Action, key):
        """One step; if it ends the episode, the returned state is a fresh episode's. Returns
        (state, `AutoOut`)."""
        k_step, k_reset = jax.random.split(key)
        new, out = xh.step(self.cfg, state, action, k_step, self.frames)
        done = out.all_terminated | out.all_truncated
        fresh, fresh_obs = xh.reset(self.cfg, k_reset, self.frames)
        pick = lambda a, b: jnp.where(done, a, b)  # noqa: E731
        state = jax.tree_util.tree_map(pick, fresh, new)
        obs = pick(fresh_obs, out.obs)
        return state, AutoOut(
            obs, out.obs, out.reward, out.reported, out.terminated, done, out.all_terminated,
            out.all_truncated, out.info, out.fundamental, nav_residual(new.accs),
        )  # fmt: skip

    # --- many environments ------------------------------------------------------------------

    def reset_batch(self, keys):
        """`reset` over a batch of keys."""
        return jax.vmap(self.reset)(keys)

    def step_batch(self, states, actions, keys):
        """`step_auto` over a batch of states, actions and keys, with the same result for each
        environment, but the fresh episodes are built only on a step at which some environment
        ended (a `vmap` of `step_auto` builds them on every step to throw them away)."""
        split = jax.vmap(jax.random.split)(keys)
        k_step, k_reset = split[:, 0], split[:, 1]
        new, out = jax.vmap(lambda s, a, k: xh.step(self.cfg, s, a, k, self.frames))(
            states, actions, k_step
        )
        done = out.all_terminated | out.all_truncated
        fresh, fresh_obs = jax.lax.cond(
            done.any(),
            lambda k: jax.vmap(lambda kk: xh.reset(self.cfg, kk, self.frames))(k),
            lambda k: (new, out.obs),
            k_reset,
        )

        def pick(a, b):
            return jnp.where(done.reshape(done.shape + (1,) * (a.ndim - 1)), a, b)

        states = jax.tree_util.tree_map(pick, fresh, new)
        return states, AutoOut(
            pick(fresh_obs, out.obs), out.obs, out.reward, out.reported, out.terminated, done,
            out.all_terminated, out.all_truncated, out.info, out.fundamental,
            jax.vmap(nav_residual)(new.accs),
        )  # fmt: skip

    def rollout_batch(self, states, key, n_steps):
        """`rollout` for a batch of environments, as one `lax.scan` over `step_batch`. Returns
        (final states, rewards [n_steps, envs, n_agents], done [n_steps, envs])."""
        n = jax.tree_util.tree_leaves(states)[0].shape[0]

        def body(states, k):
            k_act, k_step = jax.random.split(k)
            acts = jax.vmap(self.sample_action)(jax.random.split(k_act, n))
            states, out = self.step_batch(states, acts, jax.random.split(k_step, n))
            return states, (out.reward, out.done)

        states, (rewards, done) = jax.lax.scan(body, states, jax.random.split(key, n_steps))
        return states, rewards, done

    def rollout(self, state, key, n_steps):
        """`n_steps` of `step_auto` under uniformly random actions, as one `lax.scan`. Returns
        (final state, the reward of every step [n_steps, n_agents], `done` of every step)."""

        def body(carry, k):
            state = carry
            k_act, k_step = jax.random.split(k)
            state, out = self.step_auto(state, self.sample_action(k_act), k_step)
            return state, (out.reward, out.done)

        state, (rewards, done) = jax.lax.scan(body, state, jax.random.split(key, n_steps))
        return state, rewards, done
