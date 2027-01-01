"""The JAX checkpoints against gym-CDA's (Phase 5e).

The directory logic (listing, retention by modification time, the foreign-checkpoint warning, the
restore candidates, the layout-stamp check) is run on the same directory trees gym-CDA's functions
were run on and must give the answers they gave, stored in `golden/train_cases.json`
(`golden/generate_train.py` (tag `rllib-final`)), with both markers (RLlib's and this package's) in every checkpoint
directory. The arrays are checked by a round trip, by what a mismatch is refused for, and
by resuming: an iteration run from restored modules equals the one run from the originals.
"""

import copy
import json
import logging
import os

import numpy as np
import pytest

import jax

from frozen import digest, load
from gym_continuousDoubleAuction_jax.envs import layout_version as layout
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)
from gym_continuousDoubleAuction_jax.train import checkpoint as ck
from gym_continuousDoubleAuction_jax.train import ppo, trainer
from gym_continuousDoubleAuction_jax.train.callbk import league as jl
from gym_continuousDoubleAuction_jax.train.model import model_handler as mh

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


def _relpath(path, root):
    """A path relative to `root`, with `/` whatever the platform, so a stored answer is portable."""
    return os.path.relpath(path, root).replace(os.sep, "/")


def _rel(pairs, root):
    return [(i, _relpath(p, root)) for i, p in pairs]


def listing_trials():
    """The 30 seeded directory trees: (names, mtimes, extra, staged with a marker, old layout)."""
    rng = np.random.default_rng(0)
    out = []
    for trial in range(30):
        names = [
            f"iter_{k:05d}"
            for k in rng.choice(np.arange(1, 40), size=int(rng.integers(0, 9)), replace=False)
        ]
        mtimes = rng.choice(np.arange(1000, 1006), size=len(names)).tolist()  # ties on purpose
        extra = ["iter_00099.tmp", "iter_abc", "notes", "iter_"] if trial % 2 else []
        staged = [f"iter_{k:05d}.tmp" for k in (90, 91)] if trial % 3 == 0 else []
        out.append((names, mtimes, extra, staged, trial % 5 == 0))
    return out


KEEPS = (0, 1, 2, 5)


def build_tree(root, names, mtimes, extra, staged, old_layout, with_staged=True):
    _tree(root, names, mtimes, extra)
    if with_staged:
        _tree(root, staged)  # a staged save that got as far as its marker
    if old_layout:  # the old single-directory layout: the root itself is a checkpoint
        for marker in (gym_ck_marker(), ck.MARKER_FILE):
            _touch(os.path.join(root, marker))


def restore_choices(names):
    """The restore paths each trial asks for, relative to the root: none, the newest, a missing one."""
    return [None, names[-1] if names else None, "nope"]


def raised(e, root):
    message = str(e).split(" - ")[0].replace(root, "ROOT").replace(os.sep, "/")
    return ["raises", message.split("\n")[0][:20]]


def test_listing_retention_and_candidates_equal_gym_cdas_on_the_same_trees(tmp_path):
    stored = load("train_cases.json")["checkpoint_listing"]
    for trial, (case, want) in enumerate(zip(listing_trials(), stored, strict=True)):
        b = str(tmp_path / f"b{trial}")
        build_tree(b, *case)
        assert [list(x) for x in _rel(ck.list_checkpoints(b), b)] == want["listing"], trial
        for keep, kept in zip(KEEPS, want["pruned"]):
            rb = str(tmp_path / f"rb{trial}{keep}")
            build_tree(rb, *case, with_staged=False)
            ck._prune_checkpoints(rb, keep)
            assert sorted(os.listdir(rb)) == kept, (trial, keep)
        for is_restore, warned in zip((True, False), want["warned"]):
            got = ck.warn_about_foreign_checkpoints(b, is_restore)
            assert [_relpath(p, b) for p in got] == warned
        k = 0
        for choice in restore_choices(case[0]):
            restore_path = None if choice is None else os.path.join(b, choice)
            for is_restore in (True, False):
                expect = want["candidates"][k]
                k += 1
                try:
                    got = [
                        list(x) for x in _rel(ck.restore_candidates(b, restore_path, is_restore), b)
                    ]
                except ValueError as e:
                    got = raised(e, b)
                assert (got == expect) or (got[:1] == expect[:1] == ["raises"]), (
                    trial,
                    restore_path,
                    is_restore,
                    got,
                    expect,
                )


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
    assert repairs == []  # nothing disagreed: loading the sidecar is not a repair (#580)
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
    assert fresh_store.slots == ["champion_1", "champion_2", None]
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
    side[ck.SLOTS_KEY] = ["champion_1", None, None]
    with open(os.path.join(path, ck.LEAGUE_STATE_FILE), "w") as fh:
        json.dump(side, fh)
    again = _league()
    _, repairs = ck.restore_checkpoint(
        path, state, again, jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(5)), 2)
    )
    assert any("champion_2" in r for r in repairs) and [
        c["id"] for c in again.champion_history
    ] == ["champion_1"]
    assert again.available_modules == [
        f"policy_{i}" for i in range(len(again.available_modules) - 1)
    ] + ["champion_1"]


@pytest.mark.parametrize("text", ["{ trunc", "", "null", "[]", None])
def test_an_unreadable_sidecar_is_an_error_and_a_missing_one_is_not(tmp_path, text):
    """Issue #579: an unreadable sidecar read as none, so the restore skipped its checks and dropped every
    champion. The error is not a ValueError, which `train.restore` takes for a mismatch and does not fall
    back from."""
    if text is None:
        assert ck.read_league_state(str(tmp_path)) is None
        return
    (tmp_path / ck.LEAGUE_STATE_FILE).write_text(text)
    with pytest.raises(ck.UnreadableSidecar, match=ck.LEAGUE_STATE_FILE) as err:
        ck.read_league_state(str(tmp_path))
    assert not isinstance(err.value, ValueError)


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


STAMP_MODES = ((None, None), ("grid", 0), ("levels", 2))


def stamp_sidecars():
    """The sidecars of the layout-stamp test: none, empty, no stamp, the current one, and 80
    seeded edits of it."""
    rng = np.random.default_rng(2)
    current = layout.layout_stamp()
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
    return cases


def check_outcome(fn, sidecar, book_mode, trade_history):
    """None if the check passes, else a digest of the message it refused with."""
    try:
        fn(sidecar, "PATH", book_mode, trade_history)
        return None
    except ValueError as e:
        return digest(str(e))


def test_the_layout_stamp_check_equals_gym_cdas_on_random_sidecars():
    stored = load("train_cases.json")["layout_check"]
    assert layout.layout_stamp() == stored["stamp"]
    want = iter(stored["outcomes"])
    raised_n = 0
    for sidecar in stamp_sidecars():
        for book_mode, trade_history in STAMP_MODES:
            got = check_outcome(layout.check_layout_stamp, sidecar, book_mode, trade_history)
            assert got == next(want), (sidecar, got)
            raised_n += got is not None
    assert next(want, "end") == "end"
    assert raised_n > 30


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


# --- a full league's spare slot (issue #616) -------------------------------------------------------


def _full_of_one(mcfg, seed=5):
    league = _league()
    league.max_champions = 1
    return league, jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(seed)), 1)


def _add(league, store, k, params):
    store.add(f"champion_{k}", params)
    league.available_modules.append(f"champion_{k}")
    league.champion_history.append(
        {"id": f"champion_{k}", "source_policy": "policy_0", "iteration": k, "return": 1.0}
    )
    league.champion_count, league.champion_id_counter = len(league.champion_history), k
    league._evict_over_limit(store)


def test_a_run_saved_right_after_a_replacement_comes_back_the_same(tmp_path):
    env, mcfg, cfg, tx, _, st = _state()
    league, store = _full_of_one(mcfg, seed=0)
    _add(league, store, 1, st.modules[0].params)
    _add(league, store, 2, st.modules[1].params)
    state = _ckpt_state(st, store)
    path = ck.save_checkpoint(str(tmp_path), 0, 7, state, league, store)
    again, fresh = _full_of_one(mcfg)
    _, repairs = ck.restore_checkpoint(path, _ckpt_state(st, fresh), again, fresh)
    assert repairs == [] and fresh.slots == store.slots == [None, "champion_2"]
    assert again.champion_history == league.champion_history
    for a, b in zip(
        jax.tree_util.tree_leaves(fresh.params), jax.tree_util.tree_leaves(store.params)
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    for a, b in zip(again.pool_arrays(fresh, 2), league.pool_arrays(store, 2)):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))


def _save_without_spare(tmp_path, mcfg, st):
    """A checkpoint as written before the spare slot: `max_champions` slots and no marker."""
    old = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 1)
    del old.slots[1:], old.params[1:]
    league = _league()
    league.max_champions = 1
    _add(league, old, 1, st.modules[0].params)
    path = ck.save_checkpoint(str(tmp_path), 0, 7, _ckpt_state(st, old), league, old)
    side = ck.read_league_state(path)
    side.pop("spare_champion_slot", None)
    with open(os.path.join(path, ck.LEAGUE_STATE_FILE), "w") as fh:
        json.dump(side, fh)
    return path, old


def test_a_checkpoint_from_before_the_spare_slot_still_loads(tmp_path):
    env, mcfg, cfg, tx, _, st = _state()
    path, old = _save_without_spare(tmp_path, mcfg, st)
    league, store = _full_of_one(mcfg)
    _, repairs = ck.restore_checkpoint(path, _ckpt_state(st, store), league, store)
    assert repairs == [] and store.slots == ["champion_1", None]
    for a, b in zip(
        jax.tree_util.tree_leaves(store.params[0]), jax.tree_util.tree_leaves(old.params[0])
    ):
        np.testing.assert_array_equal(np.asarray(a), np.asarray(b))
    assert all(not np.asarray(x).any() for x in jax.tree_util.tree_leaves(store.params[1]))
    _add(league, store, 2, st.modules[1].params)  # and it can now be replaced
    assert store.slots == [None, "champion_2"]
    # one slot short is all that is forgiven: a run asking for more champions is still refused
    bigger = jl.ChampionStore(mh.init(mcfg, jax.random.PRNGKey(0)), 2)
    with pytest.raises(ValueError, match="arrays in the checkpoint"):
        ck.restore_checkpoint(path, _ckpt_state(st, bigger), _league(), bigger)
