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
    rows = deadline[None, :] + np.arange(-window, 0)[:, None]
    trace = data["trace"][:, has][rows, np.arange(len(target))]
    pos, request, fill = trace.transpose(2, 0, 1)
    short = (target - pos) * np.sign(target) > 0
    toward = short & (request * np.sign(target) > 0)
    executed = request if liquid else fill
    after = pos[-1] + executed[-1]

    def score(p):
        return np.clip(p / target, 0, 1).mean()

    np.testing.assert_allclose(score(end), data["completion"])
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
        deadline_away=np.sum(short[-1] & (request[-1] * np.sign(target) < 0)),
        deadline_at_target=np.sum(pos[-1] == target),
        abandon=np.sum((pos[-1] == target) & (request[-1] != 0)),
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
