"""Training-health charts from the JAX run's `progress.jsonl` (the counterpart of gym-CDA's
`visualize_training`).

gym-CDA's file holds the whole RLlib result dict, so its charts are of RLlib's metrics. The JAX
driver writes one record per iteration with what it computes (`train.train._record`): the steps sampled,
each trainable module's update metrics, the per-module episode statistics, `vf_explained_var`, the
league's mean and standard deviation, the champion count and the NAV violation count. Four panels share
an iteration axis: NAV conservation (violations marked), league return (promotions marked), trades per
episode by module, and `vf_explained_var` by trainable module. The reward-term and behaviour-fraction
panels of gym-CDA's chart are not drawn: the JAX record does not carry those metrics (register entry 53).
"""

import glob
import json
import os
import warnings

import matplotlib.pyplot as plt
import numpy as np

from ..config_loader import constant
from .paths import output_path

PROGRESS_FILE = "progress.jsonl"

#: Status colors, reserved for the two discrete events this dashboard marks.
_VIOLATION_COLOR = "#d03b3b"
_PROMOTION_COLOR = "#0ca30c"
_SERIES = ("#2a78d6", "#eb6834", "#898781", "#7b55c9", "#c9a227", "#0ca30c")


def default_log_root():
    """Where `progress.jsonl` lives: the configured path if it exists, else the fallback."""
    root = constant("visualize_paths", "training_log_dir")
    return root if os.path.isdir(root) else constant("visualize_paths", "training_log_fallback")


def latest_run_dir(root):
    """The run under `root` whose `progress.jsonl` was written last."""
    dirs = [
        d
        for d in glob.glob(os.path.join(root, "*"))
        if os.path.isfile(os.path.join(d, PROGRESS_FILE))
    ]
    return (
        max(dirs, key=lambda d: os.path.getmtime(os.path.join(d, PROGRESS_FILE))) if dirs else None
    )


def load_progress(run_dir=None):
    """This run's records, one per iteration, sorted. A partial last line (a run in progress, or one killed
    mid-write) is skipped with a warning."""
    if run_dir is None:
        root = default_log_root()
        run_dir = latest_run_dir(root)
        if run_dir is None:
            raise FileNotFoundError(
                f"no {PROGRESS_FILE} found under {root!r}; run training first or pass run_dir"
            )
    path = run_dir if run_dir.endswith(".jsonl") else os.path.join(run_dir, PROGRESS_FILE)
    if not os.path.isfile(path):
        raise FileNotFoundError(f"{path} does not exist")
    rows, skipped = [], 0
    with open(path) as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                row = None
            if not isinstance(row, dict) or "training_iteration" not in row:
                skipped += 1
                continue
            rows.append(row)
    if skipped:
        warnings.warn(
            f"{path}: skipped {skipped} line(s) that are not a complete iteration record",
            stacklevel=2,
        )
    if not rows:
        raise ValueError(f"{path} contains no rows")
    rows.sort(key=lambda row: row["training_iteration"])
    return rows


def series(rows, getter):
    """`(iterations, values)` of `getter(row)` over the rows where it is a number."""
    its, vals = [], []
    for row in rows:
        value = getter(row)
        if value is not None and np.isfinite(float(value)):
            its.append(row["training_iteration"])
            vals.append(float(value))
    return np.array(its), np.array(vals)


def promotion_iterations(rows):
    """The iterations at which the champion count rose."""
    out, last = [], 0
    for row in rows:
        count = row.get("champions") or 0
        if count > last:
            out.append(row["training_iteration"])
        last = count
    return out


def _mark(ax, iterations, color, label):
    for i, iteration in enumerate(iterations):
        ax.axvline(
            iteration,
            color=color,
            linestyle="--",
            linewidth=1.0,
            alpha=0.7,
            label=label if i == 0 else None,
        )


def _modules(rows, field):
    return sorted({m for row in rows for m in (row.get(field) or {})})


def _plot_nav(ax, rows):
    its, count = series(rows, lambda r: r.get("nav_conservation_error"))
    if len(its):
        ax.step(
            its,
            count,
            where="mid",
            color=_SERIES[0],
            linewidth=1.5,
            label="Episodes violating conservation",
        )
    _mark(ax, [i for i, c in zip(its, count) if c > 0], _VIOLATION_COLOR, "Violation")
    ax.set_ylabel("episodes")
    ax.set_title("NAV Conservation (0 is conserved)")
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left")


def _plot_league(ax, rows):
    its, mean = series(rows, lambda r: r.get("league_mean"))
    _, std = series(rows, lambda r: r.get("league_std"))
    if len(its) and len(std) == len(its):
        ax.plot(its, mean, color=_SERIES[0], linewidth=1.5, label="League mean return")
        ax.fill_between(its, mean - std, mean + std, color=_SERIES[0], alpha=0.15, label="± 1 std")
    _mark(ax, promotion_iterations(rows), _PROMOTION_COLOR, "Champion promoted")
    ax.set_ylabel("episode return")
    ax.set_title("League Return")
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left")


def _plot_module_stat(ax, rows, key, title, ylabel):
    for k, module in enumerate(_modules(rows, "module_stats")):
        its, vals = series(
            rows, lambda r, m=module: (r.get("module_stats") or {}).get(m, {}).get(key)
        )
        if len(its):
            ax.plot(its, vals, color=_SERIES[k % len(_SERIES)], linewidth=1.3, label=module)
    ax.set_ylabel(ylabel)
    ax.set_title(title)
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left", ncol=1)


def _plot_vf(ax, rows):
    for k, module in enumerate(_modules(rows, "vf_explained_var")):
        its, vals = series(rows, lambda r, m=module: (r.get("vf_explained_var") or {}).get(m))
        if len(its):
            ax.plot(its, vals, color=_SERIES[k % len(_SERIES)], linewidth=1.3, label=module)
    ax.axhline(0.0, color="#898781", linewidth=0.8)
    ax.set_ylabel("explained variance")
    ax.set_title("Value-function explained variance (trainable modules)")
    ax.grid(True, linestyle="--", alpha=0.5)
    ax.legend(bbox_to_anchor=(1.01, 1), loc="upper left")


def visualize_training(run_dir=None, out_dir=None, show=True):
    """Plot a run's training health and save it as `training_visualization.png` under `chart_dir`.
    Returns the path written."""
    rows = load_progress(run_dir)
    print(
        f"{len(rows)} iterations, {rows[0]['training_iteration']} to {rows[-1]['training_iteration']}."
    )
    fig, axes = plt.subplots(4, 1, figsize=(14, 16), sharex=True)
    _plot_nav(axes[0], rows)
    _plot_league(axes[1], rows)
    _plot_module_stat(axes[2], rows, "trades", "Trades per episode by module", "trades")
    _plot_vf(axes[3], rows)
    axes[3].set_xlabel("Training Iteration")
    fig.suptitle("Training Health")
    plt.tight_layout(rect=[0, 0, 1, 0.98])
    target = output_path("chart_dir", "training_visualization.png", out_dir)
    os.makedirs(target.parent, exist_ok=True)
    plt.savefig(target)
    print(f"Visualization saved to {target}")
    if show:
        plt.show()
    plt.close(fig)
    return target


if __name__ == "__main__":
    visualize_training()
