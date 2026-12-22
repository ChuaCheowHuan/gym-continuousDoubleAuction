"""The K1 runner on the JAX trainer (7h): the research PPO settings, the told overlay at every reset, the verdict by hand, and a short run end to end."""

import jax
import numpy as np
import pytest

from gym_continuousDoubleAuction_jax import config_loader
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.envs.research import overlay as ro
from gym_continuousDoubleAuction_jax.envs.research import signals as sg
from gym_continuousDoubleAuction_jax.train import k1, research_ppo
from gym_continuousDoubleAuction_jax.train import known_truth as kt


def _small(steps=6, agents=4):
    return continuousDoubleAuctionEnv(
        {**k1.env_config(agents), "max_step": steps, "max_step_min": steps, "max_step_max": steps}
    )


def test_the_research_ppo_settings_are_the_research_loops_laid_over_the_trainers():
    g = config_loader.constants("jax_research_ppo")
    p = research_ppo.ppo_config(8192)
    assert (p.gamma, p.lambda_, p.lr, p.num_epochs) == (0.99, 0.95, 3e-4, 4)
    assert (p.clip_param, p.vf_clip_param, p.vf_loss_coeff, p.grad_clip) == (0.2, 10.0, 0.5, 0.5)
    assert p.minibatch_size == 8192 // 8 and p.use_kl_loss is False
    assert p.entropy_coeff == p.entropy_coeff_final == 0.01  # constant: the schedule is flat
    assert research_ppo.ppo_config(8192, lr=1e-3).lr == 1e-3
    with pytest.raises(ValueError, match="unknown PPO settings"):
        research_ppo.ppo_config(8192, hidden=3)
    env = _small()
    m = research_ppo.model_config(env)
    assert (
        m.fcnet_hiddens == (256, 256)
        and m.fcnet_activation == "tanh"
        and m.vf_share_layers is False
    )
    assert set(research_ppo.settings()) == {k for k in g if not k.startswith("_")}


def test_the_k1_market_is_the_research_markets_and_refuses_what_it_cannot_run_on():
    cfg = k1.env_config()
    market = config_loader.constants("jax_research_ppo")["market"]
    assert {k: cfg[k] for k in market} == market and set(cfg["research"]) == {
        "value",
        "signals",
        "need",
        "action",
        "instruments",
        "told",
    }
    assert cfg["research"]["signals"] == {"signal_sd_high": 1e-6}
    assert (
        k1.env_config(3)["num_of_agents"] == 3
        and k1.env_config(seats={})["research"]["seats"] == {}
    )
    for missing in ("signals", "need", "action"):
        over = {
            k: v for k, v in cfg["research"].items() if k not in (missing, "instruments")
        }  # the record would refuse a missing action first
        with pytest.raises(ValueError, match=f"research.told needs the {missing} overlay"):
            ro.from_config(over)
    with pytest.raises(ValueError, match="research.told takes no settings"):
        ro.from_config({**cfg["research"], "told": {"x": 1}})
    assert (
        ro.from_config(cfg["research"]).told
        and not ro.from_config({k: v for k, v in cfg["research"].items() if k != "told"}).told
    )


def test_every_reset_tells_seat_0_the_value_including_the_automatic_ones():
    env = _small(steps=3)
    state, obs, _ = env.reset(jax.random.PRNGKey(0))
    assert (
        state.res.quality.tolist() == [sg.HIGH, sg.NONE, sg.NONE, sg.NONE]
        and np.asarray(obs[0]).any()
    )
    assert float(state.res.traits.risk[0]) == 0.0 and not bool(state.res.traits.has_target[0])
    step = jax.jit(env.step_auto)
    resets = 0
    for t in range(7):  # three-step episodes: two of them end and restart
        state, out = step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(50 + t)
        )
        resets += int(out.done)
        assert state.res.quality.tolist() == [sg.HIGH, sg.NONE, sg.NONE, sg.NONE] and not bool(
            state.done[0]
        )
    assert resets == 2


def test_the_verdict_by_hand():
    scripted = np.array([10.0, 12.0, 8.0, 10.0])
    v = k1.k1_verdict([6.0, 7.0, 5.0, 6.0], [1.0, 2.0, 3.0, 2.0], scripted, 0.5)
    assert (
        v["passed"]
        and v["share_of_scripted"] == pytest.approx(0.6)
        and v["trained_mean_pnl"] == 6.0
        and v["scripted_mean_pnl"] == 10.0
    )
    assert v["sampled_mean_pnl"] == 2.0 and v["share_required"] == 0.5
    assert v["trained_se"] == pytest.approx(np.std([6.0, 7.0, 5.0, 6.0]) / 2) and v[
        "scripted_se"
    ] == pytest.approx(scripted.std() / 2)
    assert not k1.k1_verdict([0.5, 4.5, 0.5, 4.5], [0] * 4, [4.0] * 4, 0.5)[
        "passed"
    ]  # half the scripted seat, but only 2.5 standard errors above zero
    assert not k1.k1_verdict([4.0, 5.0, 4.0, 5.0], [0] * 4, scripted, 0.5)[
        "passed"
    ]  # 0.45 of the scripted seat: below the share
    assert k1.k1_verdict([5.0, 5.0, 5.0, 5.0], [0] * 4, scripted, 0.5)[
        "passed"
    ]  # exactly the share is enough
    assert not k1.k1_verdict([9.0, -8.0, 9.0, -8.0], [0] * 4, scripted, 0.5)[
        "passed"
    ]  # 0.5 mean but not above zero by 3 standard errors
    assert k1.k1_verdict([1.0, 2.0], [1.0, 2.0], [0.0, 0.0], 0.5)["share_of_scripted"] is None
    negative = k1.k1_verdict(
        [-1.0, -1.0], [0.0, 0.0], [-4.0, -4.0], 0.5
    )  # at least the share of a negative mean, but not above zero
    assert negative["share_of_scripted"] == 0.25 and not negative["passed"]


def test_seat_0_plays_the_network_and_every_other_seat_the_random_baseline():
    from gym_continuousDoubleAuction_jax.train import rollout
    from gym_continuousDoubleAuction_jax.train.model import action_dist as ad
    from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

    env = _small()
    mcfg = research_ppo.model_config(env)
    p1, p2 = mh.init(mcfg, jax.random.PRNGKey(1)), mh.init(mcfg, jax.random.PRNGKey(2))
    _, obs, _ = env.reset_batch(jax.random.split(jax.random.PRNGKey(0), 5))
    ka, kr = jax.random.PRNGKey(3), jax.random.PRNGKey(4)
    a = env.cfg.action
    mode = ad.mode(mh.forward(mcfg, p1, obs)[0], mcfg.heads)
    drawn = ad.sample(ka, mh.forward(mcfg, p1, obs)[0], mcfg.heads)
    rnd = rollout.random_action(kr, obs, mcfg, a.size_low, a.size_high)
    greedy, sampled = (
        k1.choose(env, mcfg, p1, obs, ka, kr, True),
        k1.choose(env, mcfg, p1, obs, ka, kr, False),
    )
    for n in mode:
        assert np.array_equal(greedy[n][:, 0], mode[n][:, 0]) and np.array_equal(
            sampled[n][:, 0], drawn[n][:, 0]
        )
        assert np.array_equal(greedy[n][:, 1:], rnd[n][:, 1:]) and np.array_equal(
            sampled[n][:, 1:], rnd[n][:, 1:]
        )
    other = k1.choose(
        env, mcfg, p2, obs, ka, kr, True
    )  # other parameters change seat 0 and nobody else
    assert all(np.array_equal(other[n][:, 1:], greedy[n][:, 1:]) for n in mode) and any(
        not np.array_equal(other[n][:, 0], greedy[n][:, 0]) for n in mode
    )
    assert (
        k1.eval_key(3).tolist() == jax.random.PRNGKey(10_003).tolist()
        and k1.eval_key(3).tolist() != k1.eval_key(4).tolist()
    )


def test_a_short_run_trains_plays_the_same_markets_greedily_and_reports():
    env = _small(steps=6)
    rows = []
    out = k1.k1_check(
        env,
        iterations=2,
        seed=1,
        eval_episodes=4,
        n_envs=4,
        rollout_len=6,
        log_every=1,
        log=rows.append,
    )
    assert [r["iteration"] for r in out["curve"]] == [1, 2] == [r["iteration"] for r in rows]
    assert (
        out["env_steps"] == 2 * 4 * 6 and out["iterations"] == 2 and isinstance(out["passed"], bool)
    )
    assert all(
        np.isfinite(out[k])
        for k in (
            "trained_mean_pnl",
            "trained_se",
            "scripted_mean_pnl",
            "sampled_mean_pnl",
            "trained_fees",
        )
    )
    assert out["trained_fees"] > 0  # the market charges fees and the trained seat paid some
    again = k1.k1_check(
        env,
        iterations=2,
        seed=1,
        eval_episodes=4,
        n_envs=4,
        rollout_len=6,
        log_every=1,
        log=lambda r: None,
    )
    assert {k: v for k, v in again.items() if k not in ("curve", "train_seconds")} == {
        k: v for k, v in out.items() if k not in ("curve", "train_seconds")
    }  # seeded: the same run
    # greedy play is the same whatever the sampling key, and plays the scripted seat's markets (the same reset draws)
    from gym_continuousDoubleAuction_jax.train import ppo as jppo
    from gym_continuousDoubleAuction_jax.train import trainer

    mcfg = research_ppo.model_config(env)
    pcfg = research_ppo.ppo_config(24)
    state = trainer.init(env, mcfg, pcfg, jppo.optimizer(pcfg), jax.random.PRNGKey(0), 1, n_envs=4)
    params = state.modules[0].params
    a = k1.play_trained(env, mcfg, params, jax.random.PRNGKey(5), 4, greedy=True)
    b = k1.play_trained(env, mcfg, params, jax.random.PRNGKey(5), 4, greedy=True)
    s = k1.play_trained(env, mcfg, params, jax.random.PRNGKey(5), 4, greedy=False)
    assert np.array_equal(np.asarray(a.accs.net_position), np.asarray(b.accs.net_position))
    scripted = kt.scripted_episodes(env, jax.random.PRNGKey(5), 4)
    for x in (a, s):
        assert np.array_equal(
            np.asarray(x.res.traits.target), np.asarray(scripted.res.traits.target)
        )
        assert np.array_equal(
            np.asarray(x.res.traits.deadline), np.asarray(scripted.res.traits.deadline)
        )
        assert x.t_step.tolist() == [6] * 4
    # only seat 0 is the network: the others' actions are the random baseline's, which does not depend on greedy
    assert np.asarray(a.accs.net_position).shape == (4, 4) and np.asarray(s.accs.net_position).any()
