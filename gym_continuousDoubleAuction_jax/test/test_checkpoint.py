"""The JAX checkpoints against gym-CDA's (Phase 5e).

The directory logic (listing, retention by modification time, the foreign-checkpoint warning, the
restore candidates, the layout-stamp check) is run on the same directory trees as gym-CDA's
functions and must give the same answers, with both markers (RLlib's and this package's) in every
checkpoint directory. The arrays are checked by a round trip, by what a mismatch is refused for, and
by resuming: an iteration run from restored modules equals the one run from the originals.
"""

import copy
import json
import logging
import os
from types import SimpleNamespace

import numpy as np
import pytest

import jax

from gym_continuousDoubleAuction.envs import layout_version as gym_layout
from gym_continuousDoubleAuction.train import checkpoint as gym_ck
from gym_continuousDoubleAuction_jax.envs import layout_version as layout
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.train import checkpoint as ck
from gym_continuousDoubleAuction_jax.train import ppo, trainer
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

logging.getLogger("gym_continuousDoubleAuction").setLevel(logging.CRITICAL)
logging.getLogger("gym_continuousDoubleAuction_jax").setLevel(logging.CRITICAL)


def _tree(root, names, mtimes=None, extra=()):
    """A checkpoint directory tree: each of `names` a checkpoint (both markers), plus `extra`."""
    os.makedirs(root, exist_ok=True)
    for i, name in enumerate(names):
        path = os.path.join(root, name)
        os.makedirs(path, exist_ok=True)
        for marker in (gym_ck_marker(), ck.MARKER_FILE):
            _touch(os.path.join(path, marker))
        if mtimes is not None:
            os.utime(path, (mtimes[i], mtimes[i]))
    for name in extra:
        os.makedirs(os.path.join(root, name), exist_ok=True)


def _touch(path):
    with open(path, "w") as fh:
        fh.write("{}")


def gym_ck_marker():
    return "rllib_checkpoint.json"


def _rel(pairs, root):
    return [(i, os.path.relpath(p, root)) for i, p in pairs]


def test_listing_retention_and_candidates_equal_gym_cdas_on_the_same_trees(tmp_path):
    rng = np.random.default_rng(0)
    for trial in range(30):
        names = [
            f"iter_{k:05d}"
            for k in rng.choice(np.arange(1, 40), size=int(rng.integers(0, 9)), replace=False)
        ]
        mtimes = rng.choice(np.arange(1000, 1006), size=len(names)).tolist()  # ties on purpose
        extra = ["iter_00099.tmp", "iter_abc", "notes", "iter_"] if trial % 2 else []
        tmp_with_marker = [f"iter_{k:05d}.tmp" for k in (90, 91)] if trial % 3 == 0 else []
        a, b = str(tmp_path / f"a{trial}"), str(tmp_path / f"b{trial}")
        for root in (a, b):
            _tree(root, names, mtimes, extra)
            _tree(root, tmp_with_marker)  # a staged save that got as far as its marker
            if trial % 5 == 0:  # the old single-directory layout: the root itself is a checkpoint
                for marker in (gym_ck_marker(), ck.MARKER_FILE):
                    _touch(os.path.join(root, marker))
        assert _rel(gym_ck.list_checkpoints(a), a) == _rel(ck.list_checkpoints(b), b), trial
        for keep in (0, 1, 2, 5):
            ra, rb = str(tmp_path / f"ra{trial}{keep}"), str(tmp_path / f"rb{trial}{keep}")
            for root in (ra, rb):
                _tree(root, names, mtimes, extra)
                if trial % 5 == 0:
                    for marker in (gym_ck_marker(), ck.MARKER_FILE):
                        _touch(os.path.join(root, marker))
            gym_ck._prune_checkpoints(ra, keep)
            ck._prune_checkpoints(rb, keep)
            assert sorted(os.listdir(ra)) == sorted(os.listdir(rb)), (trial, keep)
        for is_restore in (True, False):
            cfg = SimpleNamespace(is_restore=is_restore, checkpoint_dir=a)
            got = ck.warn_about_foreign_checkpoints(b, is_restore)
            want = gym_ck.warn_about_foreign_checkpoints(cfg)
            assert [os.path.relpath(p, b) for p in got] == [os.path.relpath(p, a) for p in want]
        newest = names[-1] if names else None
        for restore_path in (
            None,
            os.path.join(b, newest) if newest else None,
            os.path.join(b, "nope"),
        ):
            for is_restore in (True, False):
                gcfg = SimpleNamespace(
                    restore_path=(restore_path or "").replace(b, a) or None,
                    is_restore=is_restore,
                    checkpoint_dir=a,
                )
                try:
                    want = _rel(gym_ck.restore_candidates(gcfg), a)
                except ValueError as e:
                    want = ("raises", str(e).split(" - ")[0].replace(a, "ROOT").split("\n")[0][:20])
                try:
                    got = _rel(ck.restore_candidates(b, restore_path, is_restore), b)
                except ValueError as e:
                    got = ("raises", str(e).split(" - ")[0].replace(b, "ROOT").split("\n")[0][:20])
                assert (got == want) or (
                    isinstance(got, tuple) and isinstance(want, tuple) and got[0] == want[0]
                ), (trial, restore_path, is_restore, got, want)


def _state(n_trained=2):
    env = continuousDoubleAuctionEnv({"num_of_agents": 4, "init_cash": 20000, "max_step": 6})
    mcfg = mh.model_config(env.obs_dim, fcnet_hiddens=[16, 16])
    cfg = ppo.from_config(6 * 8, minibatch_size=24, num_epochs=2)
    tx = ppo.optimizer(cfg)
    store = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 2)
    st = trainer.init(
        env, mcfg, cfg, tx, jax.random.PRNGKey(0), n_trained, frozen=store.stack(), n_envs=6
    )
    return env, mcfg, cfg, tx, store, st


def _ckpt_state(st, store):
    return {
        "modules": st.modules,
        "champions": list(store.params),
        "env_steps": st.env_steps,
        "key": st.key,
    }


def _league(n_trained=2):
    return jl.League(
        n_trained,
        2,
        std_dev_multiplier=0.3,
        max_champions=2,
        min_iterations_between_champions=0,
        original_opponent_weight=1.0,
        champion_weight=2.0,
        min_champion_trades=0.0,
        promotion_reference="pooled",
    )


def test_a_saved_state_comes_back_bit_for_bit_and_a_misfit_is_refused_by_name(tmp_path):
    env, mcfg, cfg, tx, store, st = _state()
    it = jax.jit(lambda s: trainer.iteration(env, mcfg, cfg, tx, s, 6))
    st, _ = it(st)
    store.add("champion_1", st.modules[0].params)
    league = _league()
    league.available_modules.append("champion_1")
    league.champion_history = [
        {"id": "champion_1", "source_policy": "policy_0", "iteration": 1, "return": 1.0}
    ]
    league.champion_count, league.champion_id_counter = 1, 1
    state = _ckpt_state(st, store)
    path = ck.save_checkpoint(str(tmp_path / "chk"), 3, 4, state, league, store, config={"a": 1})
    assert os.path.basename(path) == "iter_00004" and ck._is_checkpoint(path)
    got, repairs = ck.restore_checkpoint(
        path, state, _league(), jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(5)), 2)
    )
    for a, b in zip(jax.tree_util.tree_leaves(got), jax.tree_util.tree_leaves(state)):
        assert np.asarray(a).dtype == np.asarray(b).dtype
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    assert (
        len(repairs) >= 1
    )  # a fresh league had no champion_1 in its pool or history: the sidecar repaired it
    bad = copy.deepcopy(jax.tree_util.tree_map(np.asarray, state))
    bad["modules"][0].params["pi"]["w"] = np.zeros((3, 3), np.float32)
    with pytest.raises(ValueError, match=r"shape .* \(checkpoint\)"):
        ck.load_state(path, bad)
    wrong_dtype = jax.tree_util.tree_map(np.asarray, state)
    wrong_dtype["env_steps"] = np.asarray(0.0, np.float32)
    with pytest.raises(ValueError, match="dtype"):
        ck.load_state(path, wrong_dtype)
    renamed = {
        "modules": state["modules"],
        "champions": state["champions"],
        "steps": state["env_steps"],
        "key": state["key"],
    }
    with pytest.raises(ValueError, match="in the checkpoint where"):
        ck.load_state(path, renamed)  # the same shapes under another name is not a fit
    with pytest.raises(ValueError, match="arrays in the checkpoint"):
        ck.load_state(path, {"modules": state["modules"]})


def test_the_league_and_store_come_back_reconciled_with_the_sidecar(tmp_path):
    env, mcfg, cfg, tx, store, st = _state()
    store.add("champion_1", st.modules[0].params)
    store.add("champion_2", st.modules[1].params)
    league = _league()
    for k in (1, 2):
        league.available_modules.append(f"champion_{k}")
        league.champion_history.append(
            {"id": f"champion_{k}", "source_policy": "policy_0", "iteration": k, "return": float(k)}
        )
    league.champion_count, league.champion_id_counter = 2, 2
    state = _ckpt_state(st, store)
    path = ck.save_checkpoint(str(tmp_path), 0, 7, state, league, store)
    fresh_store = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(5)), 2)
    fresh = _league()
    got, repairs = ck.restore_checkpoint(path, state, fresh, fresh_store)
    assert fresh_store.slots == ["champion_1", "champion_2"]
    for a, b in zip(
        jax.tree_util.tree_leaves(fresh_store.params), jax.tree_util.tree_leaves(store.params)
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    assert fresh.state() == league.state() | {
        "available_modules": fresh.state()["available_modules"]
    }
    assert fresh.champion_id_counter == 2 and [c["id"] for c in fresh.champion_history] == [
        "champion_1",
        "champion_2",
    ]
    # a sidecar claiming a champion the slots do not hold: the league drops it
    side = ck.read_league_state(path)
    side[ck.SLOTS_KEY] = ["champion_1", None]
    with open(os.path.join(path, ck.LEAGUE_STATE_FILE), "w") as fh:
        json.dump(side, fh)
    again = _league()
    _, repairs = ck.restore_checkpoint(
        path, state, again, jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(5)), 2)
    )
    assert any("champion_2" in r for r in repairs) and [
        c["id"] for c in again.champion_history
    ] == ["champion_1"]


def test_saves_are_staged_atomic_and_keep_the_good_copy_when_a_save_fails(tmp_path, monkeypatch):
    env, mcfg, cfg, tx, store, st = _state()
    league, state = _league(), _ckpt_state(st, store)
    root = str(tmp_path / "chk")
    first = ck.save_checkpoint(root, 2, 3, state, league, store)
    # an interrupted save leaves a .tmp the scanner skips, and the next save of that iteration clears it
    os.makedirs(os.path.join(root, "iter_00004.tmp"))
    _touch(os.path.join(root, "iter_00004.tmp", "junk"))
    assert [i for i, _ in ck.list_checkpoints(root)] == [3]
    ck.save_checkpoint(root, 2, 4, state, league, store)
    assert not os.path.exists(os.path.join(root, "iter_00004.tmp"))
    # a save that fails keeps what was there (gym-CDA #390)
    marker = os.path.getmtime(first)
    real = ck.save_state
    monkeypatch.setattr(
        ck, "save_state", lambda *a, **k: (_ for _ in ()).throw(OSError("disk full"))
    )
    with pytest.raises(OSError):
        ck.save_checkpoint(root, 2, 3, state, league, store)
    monkeypatch.setattr(ck, "save_state", real)
    assert ck._is_checkpoint(first) and os.path.getmtime(first) == marker
    assert [i for i, _ in ck.list_checkpoints(root)] == [3, 4]
    ck.save_checkpoint(root, 2, 5, state, league, store)  # keep=2 prunes the oldest by mtime
    assert len(ck.list_checkpoints(root)) == 2
    assert ck.load_state(ck.list_checkpoints(root)[-1][1], state) is not None


def test_the_layout_stamp_check_equals_gym_cdas_on_random_sidecars():
    rng = np.random.default_rng(2)
    current = layout.layout_stamp()
    assert current == gym_layout.layout_stamp()
    cases = [None, {}, {layout.LAYOUT_KEY: None}, {layout.LAYOUT_KEY: current}]
    for _ in range(80):
        stamp = copy.deepcopy(current)
        for _ in range(int(rng.integers(0, 4))):
            kind = int(rng.integers(0, 6))
            if kind == 0:
                stamp["observation_version"] = int(rng.integers(1, 9))
            elif kind == 1:
                stamp["action_version"] = int(rng.integers(1, 9))
            elif kind == 2:
                stamp["private_fields"] = list(stamp["private_fields"])[: int(rng.integers(1, 20))]
            elif kind == 3:
                stamp["action_keys"] = list(reversed(stamp["action_keys"]))
            elif kind == 4:
                stamp["action_sizes"] = dict(stamp["action_sizes"], price=int(rng.integers(1, 20)))
            else:
                stamp["trade_history"] = int(rng.integers(0, 4))
                stamp["book_mode"] = str(rng.choice(["grid", "levels"]))
        cases.append({layout.LAYOUT_KEY: stamp})
    raised = 0
    for sidecar in cases:
        for book_mode, trade_history in ((None, None), ("grid", 0), ("levels", 2)):
            outcomes = []
            for fn in (gym_layout.check_layout_stamp, layout.check_layout_stamp):
                try:
                    fn(sidecar, "PATH", book_mode, trade_history)
                    outcomes.append(None)
                except ValueError as e:
                    outcomes.append(str(e))
            assert outcomes[0] == outcomes[1], (sidecar, outcomes)
            raised += outcomes[0] is not None
    assert raised > 30


def test_the_structural_configuration_check_names_what_differs():
    mcfg = mh.model_config(233)
    saved = ck.config_fingerprint(8, 2, 4, "grid", 0, mcfg)
    ck.check_config(saved, dict(saved))
    ck.check_config(saved, {})
    for key, value in (
        ("env_config.num_of_agents", 6),
        ("fcnet_hiddens", [8]),
        ("env_config.book_mode", "levels"),
    ):
        with pytest.raises(ValueError, match=key.replace(".", r"\.")):
            ck.check_config(saved, dict(saved, **{key: value}))


def test_an_iteration_from_restored_modules_equals_the_one_from_the_originals(tmp_path):
    env, mcfg, cfg, tx, store, st = _state()
    it = jax.jit(lambda s: trainer.iteration(env, mcfg, cfg, tx, s, 6))
    st1, _ = it(st)
    state = _ckpt_state(st1, store)
    path = ck.save_checkpoint(str(tmp_path), 0, 1, state, _league(), store)
    got, _ = ck.restore_checkpoint(
        path, state, _league(), jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(5)), 2)
    )
    resumed = st1._replace(modules=got["modules"], env_steps=got["env_steps"], key=got["key"])
    a, ma = it(st1)
    b, mb = it(resumed)
    for x, y in zip(jax.tree_util.tree_leaves(a.modules), jax.tree_util.tree_leaves(b.modules)):
        np.testing.assert_array_equal(np.asarray(x), np.asarray(y))
    assert int(a.env_steps) == int(b.env_steps) == 2 * 6 * 6
