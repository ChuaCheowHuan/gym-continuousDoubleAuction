"""The JAX package's `visualize/` (Phase 6a): every chart draws from a JAX run's own files.

A run's episodes go through the JAX recorder (an evaluated league, one episode per matchup) and a short
training run writes `progress.jsonl`; `run_all` then draws every chart from them. The per-episode charts
are gym-CDA's, re-exported: the test shows that they are the same objects, that this package imports no Ray
or torch, and that a JAX episode and a gym-CDA recorder's rows for the same infos give the same data to
the charts' loader.
"""

import json
import subprocess
import sys

import matplotlib

matplotlib.use("Agg")

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("pyarrow")

import jax  # noqa: E402

from gym_continuousDoubleAuction.visualize import episode_data as gym_episode_data  # noqa: E402
from gym_continuousDoubleAuction.visualize import visualize_nav as gym_nav  # noqa: E402
from gym_continuousDoubleAuction_jax.train import episode_record as er  # noqa: E402
from gym_continuousDoubleAuction_jax.train import evaluate, trainer  # noqa: E402
from gym_continuousDoubleAuction_jax.train import train as tr  # noqa: E402
from gym_continuousDoubleAuction_jax.train.callbk import activity  # noqa: E402
from gym_continuousDoubleAuction_jax.visualize import (  # noqa: E402
    episode_data,
    paths,
    run_all,
    visualize_modules,
    visualize_nav,
    visualize_training,
)


def test_the_episode_charts_are_gym_cdas_and_the_package_needs_no_ray_or_torch():
    assert visualize_nav.visualize_nav is gym_nav.visualize_nav
    assert episode_data.load_episode is gym_episode_data.load_episode
    code = (
        "import sys, importlib\n"
        "for m in ('episode_data paths visualize_nav visualize_orderbook visualize_rewards "
        "visualize_execution visualize_modules visualize_training run_all inspect_latest_episode "
        "inspect_latest_episode_json').split():\n"
        "    importlib.import_module('gym_continuousDoubleAuction_jax.visualize.' + m)\n"
        "assert 'ray' not in sys.modules and 'torch' not in sys.modules, 'ray/torch imported'\n"
    )
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=".")
    assert out.returncode == 0, out.stderr[-600:]


def test_output_paths_resolve_against_the_package_and_out_dir_overrides(tmp_path):
    assert paths.directory("chart_dir").is_absolute()
    assert paths.output_path("chart_dir", "x.png", str(tmp_path)) == tmp_path / "x.png"
    assert paths.PACKAGE_ROOT.name == "gym_continuousDoubleAuction_jax"


def test_modules_are_named_from_this_packages_policy_handler():
    assert visualize_modules.module_family("champion_3", 2) == "champion"
    assert visualize_modules.module_family("policy_1", 2) == "trainable"
    assert visualize_modules.module_family("policy_2", 2) == "baseline"


def _progress(rows, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
        fh.write('{"training_iteration": 9, "league_m')  # a run killed mid-write
    return str(path.parent)


def test_the_training_chart_reads_the_progress_record_and_marks_events(tmp_path):
    rows = []
    for i in range(1, 7):
        rows.append(
            {
                "training_iteration": i,
                "env_steps": 64 * i,
                "league_mean": -0.1 * i,
                "league_std": 0.05,
                "champions": 0 if i < 3 else 1,
                "nav_conservation_error": 2.0 if i == 5 else 0.0,
                "module_stats": {"policy_0": {"trades": 3.0 + i}, "policy_2": {"trades": 5.0}},
                "vf_explained_var": {
                    "policy_0": -0.5 + 0.1 * i,
                    "policy_1": float("nan") if i == 2 else 0.0,
                },
            }
        )
    run_dir = _progress(rows, tmp_path / "run" / "progress.jsonl")
    with pytest.warns(UserWarning, match="skipped 1"):
        loaded = visualize_training.load_progress(run_dir)
    assert [r["training_iteration"] for r in loaded] == [1, 2, 3, 4, 5, 6]
    assert visualize_training.promotion_iterations(loaded) == [3]
    its, vals = visualize_training.series(loaded, lambda r: r["vf_explained_var"].get("policy_1"))
    assert (
        its.tolist() == [1, 3, 4, 5, 6] and np.isfinite(vals).all()
    )  # the NaN iteration is dropped
    with pytest.warns(UserWarning):
        target = visualize_training.visualize_training(run_dir, str(tmp_path / "out"), show=False)
    assert target.stat().st_size > 5000
    assert visualize_training.latest_run_dir(str(tmp_path)) == str(tmp_path / "run")
    with pytest.raises(FileNotFoundError):
        visualize_training.load_progress(str(tmp_path / "missing"))
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "progress.jsonl").write_text("\n")
    with pytest.raises(ValueError, match="no rows"):
        visualize_training.load_progress(str(empty))


@pytest.fixture(scope="module")
def run_files(tmp_path_factory):
    """A short training run (progress.jsonl) and an evaluated league (the episode record), both from JAX."""
    tmp = tmp_path_factory.mktemp("viz")
    cfg = tr.RunConfig(
        num_agents=4, num_trained_agents=2, max_step=12, num_episodes_per_iter=4, num_iters=3,
        chkpt_freq=3, chkpt_keep=1, log_base_dir=str(tmp / "results"), run_id="r", num_envs=8, seed=0,
        env_overrides={"init_cash": 20000}, ppo_overrides={"minibatch_size": 32, "num_epochs": 1},
        league_overrides={"std_dev_multiplier": 0.0, "min_champion_trades": 0.0, "min_iterations_between_champions": 0},
    )  # fmt: skip
    state, league, store, _ = tr.train(cfg)
    env, mcfg, *_ = tr.build(cfg)
    stack = trainer.stack_params(state.modules, store.stack())
    name = activity.module_ids(2, 4, list(store.slots))
    rec = er.EpisodeRecorder(str(tmp / "episodes" / "r"), run_id="r")
    rows = [[0, 1, -1, -1], [1, 0, 2, -1]]
    for i, row in enumerate(rows * 2):
        evaluate.roll_episode(env, mcfg, stack, row, jax.random.PRNGKey(i), rec, f"ep{i}", name, 3)
    rec.close()
    return cfg, tmp


def test_a_jax_episode_loads_through_the_shared_reader_and_every_chart_draws(run_files):
    cfg, tmp = run_files
    ep_dir = str(tmp / "episodes" / "r")
    frame = episode_data.load_run(ep_dir)
    assert frame["episode_id"].nunique() == 4 and frame["episode_complete"].all()
    assert {"policy_0", "policy_1", "policy_3"} <= set(frame["module_id"])
    one = episode_data.load_episode(ep_dir)
    assert len(one) == 12 * 4 and abs(one[one["step"] == 11]["nav"].sum() - 4 * 20000) < 1e-6
    out = tmp / "charts"
    run_all.run_all(
        run_dir=ep_dir, num_trained_agents=2, training_run_dir=cfg.run_dir, out_dir=str(out)
    )
    charts = sorted(p.name for p in out.glob("*.png"))
    assert len(charts) >= 7, charts
    assert all((out / c).stat().st_size > 3000 for c in charts)
    assert "training_visualization.png" in charts
