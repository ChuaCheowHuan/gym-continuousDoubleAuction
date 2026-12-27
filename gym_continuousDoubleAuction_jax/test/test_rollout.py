"""Collecting experience and the update loop (Phase 5c).

The rollout is checked against the things it is made of: the stored log-probabilities, logits and
values are what the policies give on the stored observations; replaying the stored actions through
the environment with the same keys gives the stored rewards and observations; the bootstrap values
and flags at an episode's end are right; the random baseline's draw follows `RandomRLModule`; and
the value targets of collected episodes equal RLlib's `compute_value_targets` episode by episode
(its definition, written here in numpy, so no Ray is needed: issue #553). The minibatch stream gives
as many minibatches as RLlib's `MiniBatchCyclicIterator` (counts measured from Ray 2.57.2), and the
update loop is checked against
what it is meant to do (every sample covered `num_epochs` times, padding never drawn, the
coefficients' hooks).
"""

import numpy as np
import pytest

import jax
import jax.numpy as jnp


from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.exchg import exchg_helper as xh
from gym_continuousDoubleAuction_jax.train import gae, ppo, rollout, trainer, update
from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

N_ENVS, T = 6, 14
CFG = {"num_of_agents": 4, "init_cash": 3000, "max_step": 6, "maintenance_margin": 0.9}


@pytest.fixture(scope="module")
def run():
    env = continuousDoubleAuctionEnv(CFG)
    mcfg = mh.model_config(env.obs_dim)
    # three parameter sets: two trainable and one frozen; seats 0, 1 play them, seat 2 the frozen
    # module, seat 3 the random baseline
    sets = [mh.init(mcfg, jax.random.PRNGKey(i)) for i in range(3)]
    stack = jax.tree_util.tree_map(lambda *x: jnp.stack(x), *sets)
    key = jax.random.PRNGKey(7)
    states, obs, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(1), N_ENVS))
    seating = rollout.constant_seating(N_ENVS, [0, 1, 2, rollout.RANDOM])
    out = jax.jit(lambda s, o, st, k: rollout.collect(env, mcfg, stack, s, o, st, k, T))(
        states, obs, seating, key
    )
    return env, mcfg, stack, (states, obs, seating, key), out


def test_stored_policy_outputs_are_what_the_policies_give_on_the_stored_observations(run):
    env, mcfg, stack, _, (_, _, _, traj) = run
    per = [
        mh.forward(mcfg, jax.tree_util.tree_map(lambda x, m=m: x[m], stack), traj.obs)
        for m in range(3)
    ]
    logits_all = np.stack([np.asarray(p[0]) for p in per])  # [M, T, envs, seats, L]
    values_all = np.stack([np.asarray(p[1]) for p in per])
    module = np.maximum(np.asarray(traj.module), 0)
    net = np.asarray(traj.module) >= 0
    want_logits = np.take_along_axis(logits_all, module[None, ..., None], 0)[0]
    want_values = np.take_along_axis(values_all, module[None], 0)[0]
    assert net.any() and (~net).any()
    np.testing.assert_allclose(np.asarray(traj.logits)[net], want_logits[net], rtol=1e-5, atol=1e-5)
    np.testing.assert_allclose(np.asarray(traj.value)[net], want_values[net], rtol=1e-5, atol=1e-5)
    lp = ad.logp(traj.logits, traj.actions, mcfg.heads)
    np.testing.assert_allclose(
        np.asarray(traj.logp)[net], np.asarray(lp)[net], rtol=1e-5, atol=1e-5
    )
    assert (np.asarray(traj.logp)[~net] == 0).all()
    assert (np.asarray(traj.module)[:, :, 3] == rollout.RANDOM).all()


def test_replaying_the_stored_actions_through_the_env_gives_the_stored_rewards_and_flags(run):
    env, mcfg, stack, (states, obs, seating, key), (_, _, _, traj) = run
    keys = jax.random.split(key, T)
    step = jax.jit(env.step_batch)
    seen_done = 0
    for t in range(T):
        _, k_step, _ = jax.random.split(keys[t], 3)
        # what the env was sent: a Beta seat's stored draw becomes the env's fraction (issue #518)
        a = rollout.env_actions(
            env.cfg.action, mcfg.heads, {n: v[t] for n, v in traj.actions.items()}, traj.module[t]
        )
        action = xh.Action(
            *(
                jnp.asarray(a[n])
                for n in ("category", "size", "price", "price_offset", "order_slot")
            )
        )
        states, out = step(states, action, jax.random.split(k_step, N_ENVS))
        np.testing.assert_allclose(np.asarray(out.reward), np.asarray(traj.reward[t]), atol=1e-12)
        assert np.array_equal(np.asarray(out.reported), np.asarray(traj.reported[t]))
        assert np.array_equal(np.asarray(out.terminated), np.asarray(traj.terminated[t]))
        assert np.array_equal(np.asarray(out.done), np.asarray(traj.done[t]))
        np.testing.assert_array_equal(
            np.asarray(out.obs)[:, 0],
            np.asarray(traj.obs[t + 1, :, 0]) if t + 1 < T else np.asarray(out.obs)[:, 0],
        )
        # a step that ends an episode bootstraps from the terminal observation's value
        if bool(out.done.any()):
            seen_done += 1
            v_t = rollout.values_of(mcfg, stack, out.terminal_obs, seating.module)
            d = np.asarray(out.done)
            np.testing.assert_allclose(
                np.asarray(traj.next_value[t])[d], np.asarray(v_t)[d], rtol=1e-5, atol=1e-5
            )
        else:
            np.testing.assert_allclose(
                np.asarray(traj.next_value[t]),
                np.asarray(traj.value[t + 1]) if t + 1 < T else np.asarray(traj.next_value[t]),
                rtol=1e-6,
            )
    assert seen_done >= 2, "no episode ended inside the rollout"


def test_the_last_row_bootstraps_from_the_observation_the_chunk_stopped_at(run):
    env, mcfg, stack, _, (_, final_obs, final_seating, traj) = run
    want = rollout.values_of(mcfg, stack, final_obs, final_seating.module)
    live = ~np.asarray(traj.done[-1])
    np.testing.assert_allclose(
        np.asarray(traj.next_value[-1])[live], np.asarray(want)[live], rtol=1e-5, atol=1e-5
    )
    assert live.any()


def test_a_seats_batch_is_that_seats_transitions_with_the_padding_masked_and_standardised(run):
    _, _, _, _, (_, _, _, traj) = run
    cfg = ppo.from_config(T * N_ENVS, gamma=0.97, lambda_=0.9)
    gone = np.asarray(traj.reported).copy()
    gone[9:, :3, 1] = False  # an agent drops out part way through, so there is padding to mask
    cut = traj._replace(reported=jnp.asarray(gone))
    for seat in (0, 1, 2):
        batch = update.prepare(cfg, cut, seat)

        def flat(x, seat=seat):
            x = np.asarray(x)
            return x[:, :, seat].reshape((T * N_ENVS,) + x.shape[3:])

        np.testing.assert_array_equal(np.asarray(batch.obs), flat(cut.obs))
        np.testing.assert_array_equal(np.asarray(batch.logp), flat(cut.logp))
        np.testing.assert_array_equal(np.asarray(batch.logits), flat(cut.logits))
        for k in batch.actions:
            np.testing.assert_array_equal(np.asarray(batch.actions[k]), flat(cut.actions[k]))
        mask = flat(cut.reported)
        assert np.array_equal(np.asarray(batch.mask), mask)
        adv = np.asarray(batch.advantages)[mask]
        assert abs(adv.mean()) < 1e-5 and abs(adv.std() - 1.0) < 1e-3  # over the valid rows only
    assert not np.asarray(update.prepare(cfg, cut, 1).mask).all()


def test_the_flags_cut_the_recursion_where_an_episode_ends(run):
    _, _, _, _, (_, _, _, traj) = run
    done = np.asarray(traj.done)[:, :, None]
    term = np.asarray(traj.terminated)
    trunc = np.asarray(traj.truncated)
    assert np.array_equal(trunc, done & ~term)
    assert done.any() and not trunc.any()  # the env truncates nothing since #506
    assert not (term & trunc).any()


def _value_targets_reference(values, rewards, terminateds, truncateds, gamma, lambda_):
    """GAE value targets as RLlib 2.57's `compute_value_targets` defines them, in numpy, written
    here so the comparison needs no Ray (issue #553). `values` carries one more entry than the
    rewards at the end of a chunk: the bootstrap value. A terminal step does not bootstrap; a
    truncated one does, but no advantage crosses it."""
    non_terminal = 1.0 - terminateds
    propagate = non_terminal * (1.0 - truncateds)
    next_values = np.append(values[1:], 0.0)
    delta = rewards + gamma * non_terminal * next_values - values
    adv = np.zeros_like(rewards, dtype=np.float32)
    running = 0.0
    for t in reversed(range(len(delta))):
        running = delta[t] + gamma * lambda_ * propagate[t] * running
        adv[t] = running
    return (adv + values).astype(np.float32)


def test_gae_on_collected_episodes_equals_rllibs_value_targets_episode_by_episode(run):
    env, mcfg, stack, _, (_, _, _, traj) = run
    cfg = ppo.from_config(T * N_ENVS, gamma=0.97, lambda_=0.9)
    batch = update.prepare(cfg, traj, 1)
    targets = np.asarray(gae.value_targets(
        traj.value[:, :, 1], traj.next_value[:, :, 1], traj.reward[:, :, 1], traj.terminated[:, :, 1], traj.truncated[:, :, 1], 0.97, 0.9,
    )[0])  # fmt: skip
    values, nv = np.asarray(traj.value[:, :, 1]), np.asarray(traj.next_value[:, :, 1])
    rew, term = np.asarray(traj.reward[:, :, 1]), np.asarray(traj.terminated[:, :, 1])
    done, rep = np.asarray(traj.done), np.asarray(traj.reported[:, :, 1])
    episodes = 0
    for n in range(N_ENVS):
        start = 0
        for t in range(T):
            end_of_chunk = done[t, n] or term[t, n] or t == T - 1
            if not end_of_chunk:
                continue
            sl = slice(start, t + 1)
            ln = t + 1 - start
            terminated = bool(term[t, n])
            v = np.append(values[sl, n], nv[t, n])  # the extra step carries the bootstrap value
            r = np.append(rew[sl, n], 0.0)
            tm, tr = np.zeros(ln + 1), np.zeros(ln + 1)
            (tm if terminated else tr)[ln - 1] = 1.0
            want = _value_targets_reference(
                values=v, rewards=r, terminateds=tm, truncateds=tr, gamma=0.97, lambda_=0.9
            )[:ln]
            np.testing.assert_allclose(targets[sl, n], want, rtol=1e-3, atol=1e-4)
            episodes += 1
            start = t + 1
    assert episodes >= N_ENVS
    flat_t = np.asarray(batch.value_targets).reshape(T, N_ENVS)
    np.testing.assert_allclose(flat_t, targets, rtol=1e-5, atol=1e-6)
    mask = rep.reshape(-1)
    adv = np.asarray(batch.advantages)
    raw = (targets - values).reshape(-1)
    np.testing.assert_allclose(
        adv[mask],
        ((raw - raw[mask].mean()) / max(1e-4, raw[mask].std()))[mask],
        rtol=1e-4,
        atol=1e-5,
    )
    assert np.array_equal(np.asarray(batch.mask), mask)


def test_the_random_baseline_draws_as_randomrlmodule_does():
    env = continuousDoubleAuctionEnv(CFG)
    mcfg = mh.model_config(env.obs_dim)
    obs = np.zeros((40000, env.obs_dim), np.float32)
    obs[:, -9:] = [1, 1, 1, 0, 0, 1, 1, 0, 0]
    draw = jax.jit(lambda k: rollout.random_action(k, jnp.asarray(obs), mcfg, 0.0, 1.0))(
        jax.random.PRNGKey(0)
    )
    cat = np.bincount(np.asarray(draw["category"]), minlength=9) / len(obs)
    # uniform over 9, a refused category redrawn uniformly among the 5 allowed: 1/9 + (4/9)/5 each
    np.testing.assert_allclose(cat[[0, 1, 2, 5, 6]], 1 / 9 + (4 / 9) / 5, atol=0.01)
    assert cat[[3, 4, 7, 8]].sum() == 0
    for head, n in (("order_slot", 5), ("price", 10), ("price_offset", 3)):
        freq = np.bincount(np.asarray(draw[head]), minlength=n) / len(obs)
        np.testing.assert_allclose(freq, 1 / n, atol=0.01)
    size = np.asarray(draw["size"])
    assert size.min() >= 0 and size.max() <= 1 and abs(size.mean() - 0.5) < 0.01
    none_allowed = obs.copy()
    none_allowed[:, -9:] = 0
    d2 = rollout.random_action(
        jax.random.PRNGKey(1), jnp.asarray(none_allowed[:100]), mcfg, 0.0, 1.0
    )
    assert (
        np.asarray(d2["category"]).max() <= 8
    )  # a mask with nothing allowed leaves the draw as it was


def test_the_reseat_hook_changes_the_opponents_only_where_an_episode_ended(run):
    env, mcfg, stack, (states, obs, seating, key), _ = run
    drawn = rollout.constant_seating(N_ENVS, [0, 1, 2, 2])  # opponents are the frozen module
    _, _, final, traj = jax.jit(
        lambda s, o, st, k: rollout.collect(
            env,
            mcfg,
            stack,
            s,
            o,
            st,
            k,
            T,
            lambda kk, n: rollout.constant_seating(n, [0, 1, 2, 2]),
        )
    )(states, obs, seating, key)
    done = np.asarray(traj.done)
    mod = np.asarray(traj.module)[:, :, 3]
    assert (mod[0] == rollout.RANDOM).all()
    for n in range(N_ENVS):
        first = np.argmax(done[:, n]) if done[:, n].any() else T
        assert (
            mod[: first + 1, n] == rollout.RANDOM
        ).all()  # the seat is the baseline until its episode ends
        if first + 1 < T:
            assert (mod[first + 1 :, n] == 2).all()
    assert (
        np.array_equal(np.asarray(final.module), np.asarray(drawn.module)) or not done.any(0).all()
    )


#: How many minibatches RLlib 2.57.2's `MiniBatchCyclicIterator` gives for (samples, minibatch size,
#: epochs), each of the full size: measured with Ray installed, before it was dropped (issue #553).
RLLIB_MINIBATCHES = {(256, 128, 4): 8, (200, 64, 3): 10, (96, 128, 2): 2, (300, 128, 5): 12}


@pytest.mark.parametrize("n,m,epochs", [(256, 128, 4), (200, 64, 3), (96, 128, 2), (300, 128, 5)])
def test_the_minibatch_stream_has_rllibs_length_and_covers_every_sample_each_epoch(n, m, epochs):
    rng = np.random.default_rng(n)
    valid = np.ones(n, bool)
    pad = 37
    mask = np.concatenate([valid, np.zeros(pad, bool)])
    perm = rng.permutation(n + pad)  # the valid samples are scattered through the padding
    mask = mask[perm]
    where_valid = np.flatnonzero(mask)
    k = int(update.n_minibatches(jnp.asarray(n), m, epochs))
    assert k == RLLIB_MINIBATCHES[(n, m, epochs)]
    orders = update.epoch_orders(jax.random.PRNGKey(0), jnp.asarray(mask), epochs)
    stream = np.concatenate(
        [np.asarray(update.minibatch_indices(orders, n, j, m)) for j in range(k)]
    )
    assert set(stream) <= set(where_valid)  # padding is never drawn
    assert np.array_equal(stream[:n], where_valid)  # the first pass is in order
    for e in range(epochs):  # every window of `n` stream positions is a permutation of the samples
        window = stream[e * n : (e + 1) * n]
        if len(window) == n:
            assert sorted(window) == sorted(where_valid)
    counts = np.bincount(np.searchsorted(where_valid, stream), minlength=n)
    assert counts.sum() == k * m
    assert counts.min() >= epochs - 1 and counts.max() <= epochs + 1


def _indices_shuffled_per_minibatch(key, mask, j, m):
    """The stream as it was first written: the orders of three epochs are drawn again for each minibatch."""
    size = mask.shape[0]
    n = jnp.maximum(mask.sum().astype(jnp.int32), 1)
    pos = j * m + jnp.arange(m)
    epoch, within = pos // n, pos % n

    def order(e):
        noise = jax.random.uniform(jax.random.fold_in(key, e), (size,))
        first = jnp.arange(size).astype(noise.dtype)
        return jnp.argsort(jnp.where(mask, jnp.where(e == 0, first, noise), jnp.inf), stable=True)

    orders = jnp.stack([order(epoch[0] + i) for i in range(3)])
    return orders[jnp.clip(epoch - epoch[0], 0, 2), within]


# the last three have fewer valid samples than half a minibatch, which then spans over three epochs
@pytest.mark.parametrize(
    "n, m, epochs",
    [(100, 32, 3), (128, 128, 4), (130, 128, 4), (63, 128, 4), (20, 128, 4), (1, 8, 2)],
)
def test_shuffling_once_an_epoch_gives_the_same_minibatches(n, m, epochs):
    mask = jnp.asarray(np.random.default_rng(n).permutation(n + 37) < n)
    key = jax.random.PRNGKey(n)
    orders = update.epoch_orders(key, mask, epochs)
    for j in range(int(update.n_minibatches(n, m, epochs))):
        np.testing.assert_array_equal(
            update.minibatch_indices(orders, n, j, m),
            _indices_shuffled_per_minibatch(key, mask, j, m),
        )


def _primitives(jaxpr, in_loop=False):
    """(primitive's name, whether it is inside a loop) for every equation of a jaxpr, nested ones too."""
    for eqn in jaxpr.eqns:
        yield eqn.primitive.name, in_loop
        inside = in_loop or eqn.primitive.name in ("scan", "while")
        for sub in jax.tree_util.tree_leaves(
            list(eqn.params.values()), is_leaf=lambda x: hasattr(x, "eqns") or hasattr(x, "jaxpr")
        ):
            sub = getattr(sub, "jaxpr", sub)
            if hasattr(sub, "eqns"):
                yield from _primitives(sub, inside)


def test_the_batch_is_not_sorted_again_for_every_minibatch(run):
    """A sort of the whole batch in the minibatch loop took three quarters of a large iteration."""
    mcfg = run[1]
    params, batch = _batch_for_update(mcfg)
    cfg = ppo.from_config(1000, minibatch_size=32, num_epochs=3)
    tx = ppo.optimizer(cfg)
    state = update.init_module(cfg, tx, params)
    jaxpr = jax.make_jaxpr(
        lambda s, b: update.update_module(cfg, mcfg, tx, s, b, jax.random.PRNGKey(0), 0)
    )(state, batch)
    found = set(_primitives(jaxpr.jaxpr))
    assert ("sort", True) not in found
    assert ("sort", False) in found and ("mul", True) in found  # the walk sees both places


def _batch_for_update(mcfg, n=96, seed=0):
    rng = np.random.default_rng(seed)
    obs = rng.normal(size=(n, mcfg.obs_dim)).astype(np.float32)
    obs[:, -9:] = (rng.random((n, 9)) < 0.7).astype(np.float32)
    obs[:, -9] = 1.0
    params = mh.init(mcfg, jax.random.PRNGKey(0))
    logits, _ = mh.forward(mcfg, params, jnp.asarray(obs))
    act = ad.sample(jax.random.PRNGKey(1), logits, mcfg.heads)
    return params, ppo.Batch(
        jnp.asarray(obs), act, ad.logp(logits, act, mcfg.heads), logits,
        jnp.asarray(rng.normal(size=n).astype(np.float32)), jnp.asarray(rng.normal(size=n).astype(np.float32)),
        jnp.asarray(rng.random(n) < 0.8),
    )  # fmt: skip


def test_the_update_loop_takes_the_right_number_of_steps_ignores_padding_and_runs_the_hooks():
    mcfg = mh.model_config(233)
    cfg = ppo.from_config(
        256, minibatch_size=32, num_epochs=3, entropy_coeff=0.01, entropy_coeff_final=0.001
    )
    cfg = cfg._replace(entropy_decay_steps=1000)
    tx = ppo.optimizer(cfg)
    params, batch = _batch_for_update(mcfg)
    state = update.init_module(cfg, tx, params)
    run = jax.jit(lambda st, b, k: update.update_module(cfg, mcfg, tx, st, b, k, 400))
    new, metrics = run(state, batch, jax.random.PRNGKey(3))
    n_valid = int(np.asarray(batch.mask).sum())
    adam = [
        s
        for s in jax.tree_util.tree_leaves(new.opt_state, is_leaf=lambda x: hasattr(x, "mu"))
        if hasattr(s, "mu")
    ]
    assert int(adam[0].count) == update.n_minibatches(n_valid, 32, 3) == -(-3 * n_valid // 32)
    assert abs(float(new.entropy_coeff) - float(ppo.entropy_coeff_at(cfg, 400))) < 1e-9
    assert float(new.entropy_coeff) < 0.01  # the coefficient follows the steps sampled
    assert any(
        abs(float(new.kl_coeff) - c) < 1e-6 for c in (0.1, 0.2, 0.3)
    )  # x0.5, x1 or x1.5 of 0.2
    # the coefficient follows the last minibatch's KL toward the target
    for target, want in ((1e-9, 0.3), (1e3, 0.1)):
        hook = cfg._replace(kl_target=target)
        got, m = jax.jit(
            lambda st, b, k, hook=hook: update.update_module(hook, mcfg, tx, st, b, k, 0)
        )(state, batch, jax.random.PRNGKey(3))
        assert abs(float(got.kl_coeff) - want) < 1e-6, (target, float(m["mean_kl"]))
    moved = jax.tree_util.tree_map(
        lambda a, b: float(jnp.abs(a - b).max()), new.params, state.params
    )
    assert max(jax.tree_util.tree_leaves(moved)) > 0
    # what the padding holds is irrelevant
    garbage = batch._replace(
        obs=jnp.where(batch.mask[:, None], batch.obs, 1e3), advantages=jnp.where(batch.mask, batch.advantages, 1e6),
        value_targets=jnp.where(batch.mask, batch.value_targets, -1e6),
    )  # fmt: skip
    new2, _ = run(state, garbage, jax.random.PRNGKey(3))
    for a, b in zip(jax.tree_util.tree_leaves(new.params), jax.tree_util.tree_leaves(new2.params)):
        np.testing.assert_allclose(np.asarray(a), np.asarray(b), rtol=1e-5, atol=1e-6)
    assert np.isfinite([float(v) for v in metrics.values()]).all()


def test_repeated_updates_on_one_batch_lower_its_loss():
    mcfg = mh.model_config(233, fcnet_hiddens=[32, 32])
    cfg = ppo.from_config(
        256, minibatch_size=48, num_epochs=2, lr=3e-3, entropy_coeff=0.0, entropy_coeff_final=0.0
    )
    tx = ppo.optimizer(cfg)
    params = mh.init(mcfg, jax.random.PRNGKey(0))
    _, batch = _batch_for_update(mcfg, 96, seed=2)
    logits, _ = mh.forward(mcfg, params, batch.obs)
    act = ad.sample(jax.random.PRNGKey(5), logits, mcfg.heads)
    batch = batch._replace(
        actions=act, logp=ad.logp(logits, act, mcfg.heads), logits=logits, mask=jnp.ones(96, bool)
    )
    state = update.init_module(cfg, tx, params)
    run = jax.jit(lambda st, k: update.update_module(cfg, mcfg, tx, st, batch, k, 0))
    first = None
    for i in range(25):
        state, metrics = run(state, jax.random.PRNGKey(i))
        first = metrics["vf_loss"] if first is None else first
    assert float(metrics["vf_loss"]) < 0.5 * float(first)


def test_a_training_iteration_is_deterministic_counts_its_steps_and_plays_the_frozen_modules():
    env = continuousDoubleAuctionEnv(CFG)
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    cfg = ppo.from_config(N_ENVS * 8, minibatch_size=24, num_epochs=2)
    tx = ppo.optimizer(cfg)
    frozen = jax.tree_util.tree_map(lambda x: x[None], mh.init(mcfg, jax.random.PRNGKey(9)))
    seating = rollout.constant_seating(N_ENVS, [0, 1, 2, rollout.RANDOM])
    st = trainer.init(
        env, mcfg, cfg, tx, jax.random.PRNGKey(0), 2, frozen=frozen, seating=seating, n_envs=N_ENVS
    )
    it = jax.jit(lambda s: trainer.iteration(env, mcfg, cfg, tx, s, 8))
    a, ma = it(st)
    b, mb = it(st)
    assert int(a.env_steps) == N_ENVS * 8
    for x, y in zip(jax.tree_util.tree_leaves(a.modules), jax.tree_util.tree_leaves(b.modules)):
        np.testing.assert_array_equal(np.asarray(x), np.asarray(y))
    assert len(ma) == 2 and all(np.isfinite(float(v)) for m in ma for v in m.values())
    c, _ = it(a)
    assert int(c.env_steps) == 2 * N_ENVS * 8
    assert trainer.rollout_length(N_ENVS * 8, N_ENVS) == 8 and trainer.rollout_length(100, 64) == 2
    stack = trainer.stack_params(a.modules, frozen)
    assert jax.tree_util.tree_leaves(stack)[0].shape[0] == 3
    assert trainer.num_envs() == 64


def test_the_horizon_is_a_true_end_so_the_last_steps_target_is_its_reward():
    """Issue #506: collected over exactly one episode, the last step of every reported seat is
    terminated, not truncated, so its value target is its reward with nothing bootstrapped (it was
    reward + gamma * the value of an observation no one acts on)."""
    env = continuousDoubleAuctionEnv(CFG)
    mcfg = mh.model_config(env.obs_dim)
    stack = jax.tree_util.tree_map(lambda x: x[None], mh.init(mcfg, jax.random.PRNGKey(0)))
    states, obs, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(2), N_ENVS))
    seating = rollout.constant_seating(N_ENVS, [0, 0, 0, 0])
    steps = CFG["max_step"]
    *_, traj = rollout.collect(env, mcfg, stack, states, obs, seating, jax.random.PRNGKey(3), steps)
    last = np.asarray(traj.reported[-1])
    assert np.asarray(traj.done[-1]).all() and last.any()
    assert np.asarray(traj.terminated[-1])[last].all() and not np.asarray(traj.truncated).any()
    targets = np.asarray(gae.value_targets(
        traj.value, traj.next_value, traj.reward, traj.terminated, traj.truncated, 0.97, 0.9
    )[0])  # fmt: skip
    np.testing.assert_allclose(
        targets[-1][last], np.asarray(traj.reward[-1])[last], rtol=0, atol=1e-6
    )
