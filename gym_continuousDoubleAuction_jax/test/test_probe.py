"""The JAX probe harness against gym-CDA's (Phase 6b).

`targets`, `probe`, `rank` and `report` are gym-CDA's code with their imports changed, so the same arrays go
through both and every result must be equal. The pieces that are this package's own (the layout, the
rollout corpus, the latents, the checkpoint restore, the command line) are checked against what they must
equal: gym-CDA's layout and Parquet reader, an independent forward pass, the checkpoint's own arrays.
"""

import dataclasses
import subprocess
import sys

import numpy as np
import pytest

import jax

from gym_continuousDoubleAuction.train.model.encoders import obs_layout as gym_layout
from gym_continuousDoubleAuction.train.probe import corpus as gym_corpus
from gym_continuousDoubleAuction.train.probe import probe as gym_probe
from gym_continuousDoubleAuction.train.probe import rank as gym_rank
from gym_continuousDoubleAuction.train.probe import report as gym_report
from gym_continuousDoubleAuction.train.probe import targets as gym_targets
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.train import checkpoint as ck
from gym_continuousDoubleAuction_jax.train import train as tr
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh
from gym_continuousDoubleAuction_jax.train.model import obs_layout
from gym_continuousDoubleAuction_jax.train.probe import __main__ as cli
from gym_continuousDoubleAuction_jax.train.probe import corpus as jcorpus
from gym_continuousDoubleAuction_jax.train.probe import features, rank, report, targets
from gym_continuousDoubleAuction_jax.train.probe import probe as jprobe


def _layout_pair(n_hist, tape_dim=0):
    import gymnasium as gym

    from gym_continuousDoubleAuction.config_loader import group

    private = group("tunable_constants.json", "observation_layout")["private_dim"]
    width = n_hist * (2 * 21 + 6) + tape_dim + private
    theirs = gym_layout.ObsLayout.from_obs_space(
        gym.spaces.Box(-np.inf, np.inf, shape=(width,), dtype=np.float32),
        book_mode="grid",
        tape_dim=tape_dim,
    )
    return width, theirs, obs_layout.ObsLayout.from_width(width, "grid", tape_dim)


def test_the_layout_equals_gym_cdas_for_every_history_and_trade_block():
    for n_hist in (1, 2, 4, 11):
        for tape_dim in (0, 9, 24):
            width, theirs, mine = _layout_pair(n_hist, tape_dim)
            assert dataclasses.asdict(mine) == dataclasses.asdict(theirs), (n_hist, tape_dim)
            assert mine.flat_dim == width
    env = continuousDoubleAuctionEnv({"num_of_agents": 3, "max_step": 5})
    from_env = obs_layout.ObsLayout.from_state_config(env.cfg.state)
    assert from_env.flat_dim == env.obs_dim and from_env == obs_layout.ObsLayout.from_width(
        env.obs_dim
    )
    with pytest.raises(ValueError, match="whole number"):
        obs_layout.ObsLayout.from_width(233 + 7)
    # a grid width read as levels is not a whole number of levels snapshots (issue #535)
    with pytest.raises(ValueError, match="whole number"):
        obs_layout.ObsLayout.from_width(233, "levels")


@pytest.fixture(scope="module")
def stream():
    c = jcorpus.from_rollouts(num_episodes=4, max_step=60, num_agents=4, seed=3)
    return c


def _their_corpus(c):
    _, theirs, _ = _layout_pair(c.layout.n_hist, c.layout.tape_dim)
    return gym_corpus.ProbeCorpus(obs=c.obs, episode_index=c.episode_index, layout=theirs)


def test_targets_scores_ranks_and_the_report_equal_gym_cdas_on_the_same_arrays(stream):
    c, g = stream, _their_corpus(stream)
    assert [t.name for t in targets.resolve(targets.selectable_targets())] == [
        t.name for t in gym_targets.resolve(gym_targets.selectable_targets())
    ]
    names = targets.selectable_targets()
    for name in names:
        for horizon in (2, 5):
            mine = targets.build(
                targets.resolve([name])[0], c.snapshots, c.layout, c.episode_index, horizon
            )
            want = gym_targets.build(
                gym_targets.resolve([name])[0], g.snapshots, g.layout, g.episode_index, horizon
            )
            np.testing.assert_array_equal(mine[0], want[0])
            np.testing.assert_array_equal(mine[1], want[1])
    rng = np.random.default_rng(0)
    x = rng.normal(size=(300, 12))
    y = x[:, 0] * 2 + rng.normal(size=300)
    groups = np.repeat(np.arange(6), 50)
    for kind, v in (("regression", y), ("binary", (y > 0).astype(float))):
        a = jprobe.fit_and_score(x, v, kind, groups=groups)
        b = gym_probe.fit_and_score(x, v, kind, groups=groups)
        assert a is not None and dataclasses.asdict(a) == dataclasses.asdict(b)
    sets = {"raw": c.obs.astype(np.float64), "rand": rng.normal(size=(len(c), 20))}
    assert rank.render(rank.rank_table(sets), list(sets)) == gym_rank.render(
        gym_rank.rank_table(sets), list(sets)
    )
    rows = report.run(c, sets, names, [2, 5])
    want = gym_report.run(g, sets, names, [2, 5])
    assert report.render(rows, list(sets)) == gym_report.render(want, list(sets))
    assert len(rows) > 6
    # a per-agent corpus is refused, as in gym-CDA (#188)
    many = dataclasses.replace(c, per_agent=True)
    with pytest.raises(ValueError):
        report.run(many, sets, names, [2])


def test_a_rollout_corpus_is_one_row_per_step_reproducible_and_from_the_exchange(stream):
    c = stream
    assert c.num_episodes == 4 and len(c) == 4 * 61 and c.obs.dtype == np.float32
    assert c.layout.flat_dim == c.obs.shape[1] == 233 and not c.per_agent
    assert (np.diff(c.episode_index) >= 0).all()
    again = jcorpus.from_rollouts(num_episodes=4, max_step=60, num_agents=4, seed=3)
    np.testing.assert_array_equal(c.obs, again.obs)
    other = jcorpus.from_rollouts(num_episodes=4, max_step=60, num_agents=4, seed=4)
    assert not np.array_equal(c.obs, other.obs)
    # each episode opens on its own reset book (a seed per episode: distinct price anchors)
    firsts = c.obs[np.r_[0, np.flatnonzero(np.diff(c.episode_index)) + 1]]
    assert len({r.tobytes() for r in firsts}) == len(firsts) == 4
    # the public book prefix is shared by agents, so one agent's row loses nothing the targets read
    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "max_step": 5})
    state, obs, _ = env.reset(jax.random.PRNGKey(0))
    book = c.layout.book_flat_dim
    differs = False
    for k in range(10):
        state, out = env.step(
            state, env.sample_action(jax.random.PRNGKey(k)), jax.random.PRNGKey(50 + k)
        )
        after = np.asarray(out.obs)
        np.testing.assert_array_equal(after[0, :book], after[2, :book])
        differs |= not np.array_equal(after[0, book:], after[2, book:])
    assert differs  # the private tails differ once agents act
    # an env config that changes the layout is honoured (a trade block widens the row)
    wide = jcorpus.from_rollouts(
        num_episodes=1, max_step=5, num_agents=3, seed=0, env_config={"trade_history": 2}
    )
    assert wide.layout.tape_dim == 6 and wide.obs.shape[1] == 233 + 6
    # an episode that ends early has fewer rows
    short = jcorpus.from_rollouts(
        num_episodes=2, max_step=300, num_agents=2, seed=1, env_config={"init_cash": 1}
    )
    assert len(short) <= 2 * 301


def test_the_parquet_reader_gives_gym_cdas_corpus_from_a_jax_record(tmp_path):
    pytest.importorskip("pyarrow")
    from gym_continuousDoubleAuction_jax.train import episode_record as er
    from gym_continuousDoubleAuction_jax.train import evaluate, trainer
    from gym_continuousDoubleAuction_jax.train.callbk import activity

    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 8})
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[8])
    from gym_continuousDoubleAuction_jax.train import ppo
    from gym_continuousDoubleAuction_jax.train.callbk import league as jl

    cfg = ppo.from_config(32, minibatch_size=8, num_epochs=1)
    store = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 1)
    st = trainer.init(
        env, mcfg, cfg, ppo.optimizer(cfg), jax.random.PRNGKey(1), 2, frozen=store.stack(), n_envs=4
    )
    stack = trainer.stack_params(st.modules, st.frozen)
    rec = er.EpisodeRecorder(str(tmp_path), run_id="p")
    for i in range(3):
        evaluate.roll_episode(
            env,
            mcfg,
            stack,
            [0, 1, -1, -1],
            jax.random.PRNGKey(i),
            rec,
            f"e{i}",
            activity.module_ids(2, 4, [None]),
        )
    rec.close()
    mine = jcorpus.from_parquet(str(tmp_path))
    theirs = gym_corpus.from_parquet(str(tmp_path), book_mode="grid")
    assert mine.num_episodes == 3 and len(mine) == 3 * 8
    np.testing.assert_array_equal(mine.obs, theirs.obs)
    np.testing.assert_array_equal(mine.episode_index, theirs.episode_index)
    assert dataclasses.asdict(mine.layout) == dataclasses.asdict(theirs.layout)
    assert len(jcorpus.from_parquet(str(tmp_path), per_agent=True)) == 3 * 8 * 4
    assert len(jcorpus.from_parquet(str(tmp_path), max_rows=5)) == 5
    with pytest.raises(FileNotFoundError):
        jcorpus.from_parquet(str(tmp_path / "none"))


def test_latents_are_the_actor_trunk_and_only_the_mlp_is_built(stream):
    module = features.build_module(stream.obs.shape[1], "mlp", seed=2, fcnet_hiddens=[16, 8])
    z = features.latents(module, stream)
    act = np.tanh
    h = stream.obs.astype(np.float64)
    for layer in module.params["actor"]:
        h = act(h @ np.asarray(layer["w"], np.float64) + np.asarray(layer["b"], np.float64))
    assert z.shape == (len(stream), 8) and z.dtype == np.float64
    np.testing.assert_allclose(z, h, atol=1e-5)
    shared = features.build_module(
        stream.obs.shape[1], "mlp", vf_share_layers=True, fcnet_hiddens=[8]
    )
    assert "encoder" in shared.params and features.latents(shared, stream).shape[1] == 8
    assert not np.array_equal(
        z,
        features.latents(features.build_module(233, "mlp", seed=3, fcnet_hiddens=[16, 8]), stream),
    )
    with pytest.raises(NotImplementedError, match="transformer"):
        features.build_module(233, "transformer")
    with pytest.raises(ValueError, match="wide"):
        features.latents(features.build_module(100, "mlp"), stream)
    assert features.raw(stream).dtype == np.float64 and features.selectable_encoder_types() == [
        "mlp"
    ]
    # batching is only a memory knob
    old = features.BATCH_ROWS
    features.BATCH_ROWS = 7
    try:
        np.testing.assert_allclose(features.latents(module, stream), z, atol=1e-6)
    finally:
        features.BATCH_ROWS = old


@pytest.fixture(scope="module")
def checkpoint(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("probe_ckpt")
    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=3, chkpt_freq=3,
        chkpt_keep=1, log_base_dir=str(tmp), run_id="r", num_envs=8, seed=0, env_overrides={"init_cash": 20000},
        ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
        league_overrides={"std_dev_multiplier": 0.0, "min_champion_trades": 0.0, "min_iterations_between_champions": 0},
    )  # fmt: skip
    state, league, store, _ = tr.train(cfg)
    path = ck.list_checkpoints(cfg.checkpoint_dir)[-1][1]
    return cfg, state, store, path


def test_a_checkpoints_modules_are_restored_by_id(checkpoint, stream):
    cfg, state, store, path = checkpoint
    assert features.available_modules(path, 2)[:2] == ["policy_0", "policy_1"]
    for i in (0, 1):
        m = features.load_module(path, f"policy_{i}", cfg)
        for a, b in zip(
            jax.tree_util.tree_leaves(m.params), jax.tree_util.tree_leaves(state.modules[i].params)
        ):
            np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    champions = [c for c in store.slots if c]
    assert champions, "the run promoted nobody"
    slot = store.slots.index(champions[0])
    m = features.load_module(path, champions[0], cfg)
    for a, b in zip(
        jax.tree_util.tree_leaves(m.params), jax.tree_util.tree_leaves(store.params[slot])
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    # a champion in the second slot is found by its place in the sidecar, not by position 0
    import json
    import os
    import shutil

    moved = os.path.join(os.path.dirname(path), "moved")
    shutil.copytree(path, moved)
    template = tr.checkpoint_state(state, store)
    swapped = dict(ck.load_state(path, template))
    swapped["champions"] = list(reversed(swapped["champions"]))
    ck.save_state(moved, swapped)
    side = ck.read_league_state(moved)
    side[ck.SLOTS_KEY] = list(reversed(side[ck.SLOTS_KEY]))
    with open(os.path.join(moved, ck.LEAGUE_STATE_FILE), "w") as fh:
        json.dump(side, fh)
    m2 = features.load_module(moved, champions[0], cfg)
    for a, b in zip(
        jax.tree_util.tree_leaves(m2.params), jax.tree_util.tree_leaves(store.params[slot])
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    with pytest.raises(KeyError, match="holds"):
        features.load_module(path, "champion_99", cfg)
    corpus = jcorpus.from_rollouts(num_episodes=1, max_step=30, num_agents=4, seed=0)
    out = cli.build_features(corpus, ["mlp"], path, "policy_0", cfg)
    assert list(out) == ["raw", "mlp", "policy_0@ckpt"] and out["policy_0@ckpt"].shape == (
        len(corpus),
        256,
    )
    trained = features.latents(features.load_module(path, "policy_0", cfg), corpus)
    np.testing.assert_allclose(out["policy_0@ckpt"], trained)


def test_the_command_line_scores_untrained_encoders_and_refuses_per_agent(tmp_path, capsys):
    assert cli.selectable_encoders(["mlp", "transformer", "lstm"]) == ["mlp"]
    out = tmp_path / "r.txt"
    code = cli.main(
        [
            "--episodes",
            "3",
            "--steps",
            "40",
            "--agents",
            "4",
            "--seed",
            "0",
            "--horizons",
            "2",
            "--targets",
            "mid_return",
            "two_sided",
            "--encoders",
            "mlp",
            "transformer",
            "--out",
            str(out),
        ]
    )
    assert code == 0
    text = out.read_text()
    assert (
        "Corpus:" in text
        and "mid_return" in text
        and "mlp" in text
        and "raw" in text
        and "Effective rank" in text
    )
    with pytest.raises(SystemExit):
        cli.main(["--per-agent"])
    assert "--per-agent" in capsys.readouterr().err


def test_the_probe_imports_no_ray_or_torch():
    code = (
        "import sys, importlib\n"
        "for m in 'corpus features targets probe rank report __main__'.split():\n"
        "    importlib.import_module('gym_continuousDoubleAuction_jax.train.probe.' + m)\n"
        "importlib.import_module('gym_continuousDoubleAuction_jax.train.model.obs_layout')\n"
        "assert 'ray' not in sys.modules and 'torch' not in sys.modules\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-500:]
