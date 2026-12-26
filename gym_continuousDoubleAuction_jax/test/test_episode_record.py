"""The JAX episode record against gym-CDA's recorder (Phase 5e).

The same synthetic episodes (infos with None and missing fields, extra keys, strings for NAV,
actions of every shape, observations) went through gym-CDA's `EpisodeRecorder` (through a stand-in
for the RLlib episode it reads; `golden/generate_train.py` (tag `rllib-final`)), and what it wrote is stored in
`golden/record_cases.json`: a digest of its rows and its schema. They go through the JAX one here;
the Parquet files it writes must hold the same rows, with the same schema, the same sampling decisions, the same eviction of episodes that never
end, the same `episode_complete` flags and the same size cap. The `Info` record of the exchange is
turned into the info dicts and checked to carry every column.
"""

import glob
import logging
import os

import numpy as np
import pytest

pa = pytest.importorskip("pyarrow")
import pyarrow.parquet as pq  # noqa: E402

import jax  # noqa: E402

from frozen import digest, load, unpack  # noqa: E402
from gym_continuousDoubleAuction_jax.envs.continuousDoubleAuction_env import (
    continuousDoubleAuctionEnv,
)  # noqa: E402
from gym_continuousDoubleAuction_jax.train import episode_record as er  # noqa: E402

logging.getLogger("gym_continuousDoubleAuction_jax").setLevel(logging.CRITICAL)


class FakeEpisode:
    """The slice of RLlib's `SingleAgentEpisode`/`MultiAgentEpisode` gym-CDA's recorder reads."""

    def __init__(self, episode_id, infos, observations, actions, rewards, modules):
        self.id_ = episode_id
        self._d = (infos, observations, actions, rewards)
        self._modules = modules

    def get_infos(self, i):
        return self._d[0]

    def get_observations(self, i):
        return self._d[1]

    def get_actions(self, i):
        return self._d[2]

    def get_rewards(self, i):
        return self._d[3]

    def module_for(self, agent_id):
        return self._modules.get(agent_id)


def _info(rng, agent):
    full = {
        name: (
            int(rng.integers(0, 9))
            if kind == "int64"
            else (bool(rng.integers(0, 2)) if kind == "bool" else float(rng.normal()))
        )
        for name, kind in er.INFO_COLUMNS
    }
    for name in rng.choice(list(full), size=int(rng.integers(0, 6)), replace=False):
        full[name] = None  # a missing field
    full["spread"] = None if rng.random() < 0.3 else 1.5
    full["NAV"] = str(1000 + float(rng.normal()))
    full["reward_terms"] = {t: float(rng.normal()) for t in er.REWARD_TERMS if rng.random() < 0.9}
    if rng.random() < 0.3:
        full["fundamental"] = 99.5  # a key no column names: it goes to info_extra
        full["extra_list"] = [1, 2]
    if rng.random() < 0.2:
        full["model_action"] = [1, [2.0], np.float32(3)]
    return full


def _steps(rng, n_steps, agents=("agent_0", "agent_1", "agent_2")):
    for s in range(n_steps):
        infos = {a: _info(rng, a) for a in agents if rng.random() < 0.9}
        obs = {
            a: rng.normal(size=int(rng.integers(0, 6))).astype(np.float32)
            for a in infos
            if rng.random() < 0.9
        }
        acts = {
            a: [np.int32(rng.integers(0, 9)), np.int32(2), np.array([rng.random()], np.float32)]
            for a in infos
            if rng.random() < 0.8
        }
        rew = {a: float(rng.normal()) for a in infos if rng.random() < 0.9}
        yield s, infos, obs, acts, rew


def _table(directory):
    files = sorted(glob.glob(os.path.join(directory, "*.parquet")))
    if not files:
        return None
    tables = [pq.read_table(f) for f in files]
    return pa.concat_tables(tables)


def _rows(table):
    cols = [c for c in table.column_names if c != "wall_time"]
    data = table.select(cols).to_pylist()
    return sorted(data, key=lambda r: (r["episode_id"], r["step"], r["agent_id"]))


CASES = "record_cases.json"
FILE_SETTINGS = [dict(), dict(rows_per_file=40), dict(sample_every=3, run_id="x")]
FILE_EPISODES = [(f"ep-{i}", 4 + i, i % 3 != 2) for i in range(7)]  # every third never ends
EVICT_EPISODES = [(f"e{i}", 3, i % 2 == 0) for i in range(8)]
SAMPLE_EVERY = (1, 3, 7)
CAP_EPISODES = [(f"ep-{i}", 6, True) for i in range(6)]


def schema_bytes(schema):
    """A schema as text: its IPC bytes, in base64."""
    import base64

    return base64.b64encode(schema.serialize().to_pybytes()).decode()


def rows_digest(table):
    return digest(_rows(table))


def play(make, tmp_path, episodes, tail="finish", gym=False, **kw):
    """Play `episodes` (a list of (id, n_steps, finish?)) through one recorder; return its table.
    `gym` feeds gym-CDA's recorder the stand-in episode it reads (the generator's case)."""
    out = {}
    for name in ("gym" if gym else "jax",):
        directory = str(tmp_path / name)
        rec = make(directory, **kw)
        rng = np.random.default_rng(7)
        modules = {"agent_0": "policy_0", "agent_1": "champion_2", "agent_2": None}
        live = {}
        for episode_id, n_steps, _finish in episodes:
            live[episode_id] = list(_steps(rng, n_steps))
        # interleave the episodes' steps, as parallel environments do
        cursor = {e: 0 for e in live}
        while any(cursor[e] < len(live[e]) for e in live):
            for episode_id, _n, finish in episodes:
                if cursor[episode_id] < len(live[episode_id]):
                    s, infos, obs, acts, rew = live[episode_id][cursor[episode_id]]
                    cursor[episode_id] += 1
                    if name == "gym":
                        rec.record_step(FakeEpisode(episode_id, infos, obs, acts, rew, modules), s)
                    else:
                        rec.record_step(episode_id, s, infos, obs, acts, rew, modules)
                    if cursor[episode_id] == len(live[episode_id]) and finish:
                        rec.finish_episode(episode_id)
        if tail == "finish":
            rec.flush_finished(wait=5.0)
        rec.close()
        out = _table(directory)
    return out


def row_inputs():
    """The 200 seeded rows of the row-builder test: (info, obs, action, reward)."""
    rng = np.random.default_rng(1)
    out = []
    for _ in range(200):
        info = _info(rng, "agent_0")
        obs = (
            rng.normal(size=int(rng.integers(0, 5))).astype(np.float32)
            if rng.random() < 0.8
            else None
        )
        act = [np.int32(1), np.array([0.25], np.float32)] if rng.random() < 0.7 else None
        reward = float(rng.normal()) if rng.random() < 0.8 else None
        out.append((info, obs, act, reward))
    return out


def test_the_columns_the_schema_and_the_row_builder_equal_gym_cdas():
    stored = load(CASES)["columns"]
    assert [list(c) for c in er.INFO_COLUMNS] == stored["info_columns"]
    assert list(er.REWARD_TERMS) == stored["reward_terms"]
    assert schema_bytes(er._schema()) == stored["schema"]
    assert sorted(er._HANDLED_KEYS) == stored["handled_keys"]
    for (info, obs, act, reward), want in zip(row_inputs(), stored["rows"], strict=True):
        j = er.EpisodeRecorder.__new__(er.EpisodeRecorder)
        j.run_id = "r"
        got = j._row(
            module_id="policy_3",
            episode_id="e",
            step_index=4,
            agent_id="agent_0",
            info=info,
            obs=obs,
            action=act,
            reward=reward,
            iteration=2,
            now=1.0,
        )
        assert digest(got) == want


@pytest.mark.parametrize("k", range(len(FILE_SETTINGS)))
def test_the_files_hold_the_same_rows_complete_and_in_flight(tmp_path, k):
    kw = FILE_SETTINGS[k]
    stored = load(CASES)[f"files/{k}"]
    table = play(er.EpisodeRecorder, tmp_path, FILE_EPISODES, tail="close", **kw)
    assert table is not None
    assert schema_bytes(table.schema) == stored["schema"]
    assert rows_digest(table) == stored["rows"]
    flags = {r["episode_complete"] for r in _rows(table)}
    if not kw.get("sample_every"):
        assert flags == {True, False}  # the ones that never ended are written, marked


def test_sampling_decisions_and_the_eviction_of_episodes_that_never_end_equal_gym_cdas(tmp_path):
    stored = load(CASES)["sampling"]
    for n in SAMPLE_EVERY:
        j = er.EpisodeRecorder(str(tmp_path / "j"), sample_every=n)
        assert [j.wants(f"episode-{i}") for i in range(400)] == unpack(stored[str(n)]).tolist()
        j.close()
    table = play(er.EpisodeRecorder, tmp_path / "evict", EVICT_EPISODES, max_live_episodes=2)
    assert rows_digest(table) == load(CASES)["evicted"]
    ids = {r["episode_id"] for r in _rows(table)}
    assert ids and ids < {f"e{i}" for i in range(8)}  # some episodes were evicted and never written


def test_the_size_cap_keeps_the_newest_file_and_deletes_the_oldest_of_its_own(tmp_path):
    episodes = CAP_EPISODES
    out_dirs = {}
    for name, make in (("jax", er.EpisodeRecorder),):
        directory = str(tmp_path / name)
        rec = make(directory, rows_per_file=1, max_bytes=9000)
        rng = np.random.default_rng(7)
        for episode_id, n_steps, _ in episodes:
            for s, infos, obs, acts, rew in _steps(rng, n_steps):
                if name == "gym":
                    rec.record_step(FakeEpisode(episode_id, infos, obs, acts, rew, {}), s)
                else:
                    rec.record_step(episode_id, s, infos, obs, acts, rew, {})
            rec.finish_episode(episode_id)
            rec.flush_finished(wait=5.0)
        rec.close()
        out_dirs[name] = sorted(os.listdir(directory))
    assert len(out_dirs["jax"]) == load(CASES)["capped_files"] >= 1
    total = sum(os.path.getsize(os.path.join(tmp_path / "jax", f)) for f in out_dirs["jax"])
    assert total <= 9000 + max(
        os.path.getsize(os.path.join(tmp_path / "jax", f)) for f in out_dirs["jax"]
    )
    assert len(out_dirs["jax"]) < len(episodes)  # older files went


def test_the_exchanges_info_record_becomes_rows_with_every_column(tmp_path):
    env = continuousDoubleAuctionEnv({"num_of_agents": 3, "init_cash": 20000, "max_step": 6})
    state, obs, _ = env.reset(jax.random.PRNGKey(0))
    rec = er.EpisodeRecorder(str(tmp_path), run_id="t")
    for t in range(6):
        state, out = env.step(
            state, env.sample_action(jax.random.PRNGKey(t)), jax.random.PRNGKey(100 + t)
        )
        infos = er.info_dicts(out.info, 3)
        assert set(infos) == {"agent_0", "agent_1", "agent_2"}
        for d in infos.values():
            assert {name for name, _ in er.INFO_COLUMNS} <= set(d) | {"reward"}
            assert set(d["reward_terms"]) == set(er.REWARD_TERMS)
        rec.record_step(
            "ep",
            t,
            infos,
            {f"agent_{i}": np.asarray(out.obs[i]) for i in range(3)},
            None,
            {f"agent_{i}": float(out.reward[i]) for i in range(3)},
            {f"agent_{i}": "policy_0" for i in range(3)},
            iteration=1,
        )
    rec.finish_episode("ep")
    rec.close()
    table = _table(str(tmp_path))
    assert table.num_rows == 18 and table.schema.equals(er._schema())
    rows = _rows(table)
    assert {r["episode_complete"] for r in rows} == {True} and rows[0]["module_id"] == "policy_0"
    assert abs(rows[0]["nav"] - float(rows[0]["nav_str"])) < 1e-9
    assert all(len(r["obs"]) == env.obs_dim for r in rows)
    # NAV conservation holds in the file: the three accounts' NAV sums to the starting cash
    last = [r for r in rows if r["step"] == 5]
    assert abs(sum(r["nav"] for r in last) - 3 * 20000) < 1e-6
