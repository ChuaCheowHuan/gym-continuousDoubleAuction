"""Summarize a directory of cda_selfplay.diagnostic traces, one row per seed and mode."""

import csv
import sys
from pathlib import Path

import numpy as np


def summarize(data, liquid):
    has = data["has"]
    target = data["target"][has]
    end = data["position"][has]
    deadline = data["deadline"][has]
    window = int(data["window"])
    if np.any(deadline < window):
        raise ValueError("Trace window starts before episode reset")
    rows = deadline[None, :] + np.arange(-window, 0)[:, None]
    history = data["trace"][:, has]
    trace = history[rows, np.arange(len(target))]
    pos, request, fill = trace[..., :3].transpose(2, 0, 1)
    short = (target - pos) * np.sign(target) > 0
    toward = short & (request * np.sign(target) > 0)
    executed = request if liquid else fill
    after = pos[-1] + executed[-1]

    def score(p):
        return np.clip(p / target, 0, 1).mean()

    np.testing.assert_allclose(score(end), data["completion"])
    timing = {}
    if trace.shape[-1] == 5:
        observed, desired = trace[-1, :, 3:].T
        wrong = short[-1] & (request[-1] * np.sign(target) < 0)
        already_wrong = (target - observed) * (desired - observed) < 0
        timing["away_unchanged_inventory"] = np.sum(wrong & (observed == pos[-1]))
        timing["away_already_wrong"] = np.sum(wrong & already_wrong)
        timing["away_changed_inventory"] = np.sum(wrong & (observed != pos[-1]))
        timing["away_previously_toward"] = np.sum(
            wrong & ((target - observed) * (desired - observed) > 0)
        )
    if "urgency_window" in data:
        timing["urgency_window"] = int(data["urgency_window"])
        timing["slippage"] = "" if liquid else float(data["cost"])
        for field in ("official_completion", "official_cost"):
            if field in data:
                timing[field] = float(data[field]) if np.isfinite(data[field]) else ""
        for left in (40, 20, 10, 5):
            if left <= deadline.min():
                timing[f"before_{left}"] = score(
                    history[deadline - left, np.arange(len(target)), 0]
                )
    return dict(
        seats=len(target),
        completion=score(end),
        before_turn=score(pos[-1]),
        after_market=score(after),
        exact=np.sum(end == target),
        short=short.sum(),
        toward=toward.sum(),
        away=np.sum(short & (request * np.sign(target) < 0)),
        requested=np.abs(request[toward]).sum(),
        filled_on_book=np.abs(fill[toward]).sum(),
        deadline_short=short[-1].sum(),
        deadline_toward=toward[-1].sum(),
        deadline_toward_no_fill=np.sum(toward[-1] & (fill[-1] == 0)),
        deadline_toward_full_fill=np.sum(toward[-1] & (fill[-1] == request[-1])),
        later_loss=np.sum(np.clip(after / target, 0, 1) > np.clip(end / target, 0, 1)),
        later_gain=np.sum(np.clip(after / target, 0, 1) < np.clip(end / target, 0, 1)),
        deadline_away=np.sum(short[-1] & (request[-1] * np.sign(target) < 0)),
        deadline_at_target=np.sum(pos[-1] == target),
        abandon=np.sum((pos[-1] == target) & (request[-1] != 0)),
        **timing,
    )


def main(root):
    writer = None
    for path in sorted(root.glob("*_*.npz")):
        seed, mode = path.stem.split("_")
        with np.load(path) as data:
            row = dict(seed=seed, mode=mode, **summarize(data, mode in ("liquid", "both")))
        if writer is None:
            writer = csv.DictWriter(sys.stdout, fieldnames=row, lineterminator="\n")
            writer.writeheader()
        writer.writerow(row)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
