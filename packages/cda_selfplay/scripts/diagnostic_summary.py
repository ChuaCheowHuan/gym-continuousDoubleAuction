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
    if "depth" in data:
        depth = data["depth"]
        timing["resting_lots"] = depth.sum(-1).mean()
        timing["two_sided_share"] = (depth > 0).all(-1).mean()
        timing["floor_passes"] = data["floor"].sum()
        timing["median_fill_rate"] = np.median(data["rate"])
        timing["non_target_quoted"] = data["quoted"][:, : has.shape[1]][~has].mean()
        remaining = data["deadline"] - np.arange(len(depth))[:, None, None]
        affected = (has & (remaining > 0) & (remaining <= window)).any(-1)
        timing["affected_steps"] = affected.sum()
        timing["affected_resting_lots"] = depth[affected].sum()
        timing["affected_two_sided"] = (depth[affected] > 0).all(-1).sum()
        other = affected[..., None] & ~has
        timing["other_requested"] = np.abs(data["trace"][..., 1][other]).sum()
        timing["other_filled"] = np.abs(data["trace"][..., 2][other]).sum()
    if trace.shape[-1] >= 5:
        observed, desired = trace[-1, :, 3:5].T
        wrong = short[-1] & (request[-1] * np.sign(target) < 0)
        already_wrong = (target - observed) * (desired - observed) < 0
        timing["away_unchanged_inventory"] = np.sum(wrong & (observed == pos[-1]))
        timing["away_already_wrong"] = np.sum(wrong & already_wrong)
        timing["away_changed_inventory"] = np.sum(wrong & (observed != pos[-1]))
        timing["away_previously_toward"] = np.sum(
            wrong & ((target - observed) * (desired - observed) > 0)
        )
    if trace.shape[-1] == 6:
        start = trace[..., 3]
        own_end = trace[..., 5]
        step_end = np.concatenate([start[1:], end[None]], axis=0)

        # Passive fills can occur before cancellation and after posting new quotes.
        def points(p):
            return np.clip(p / target, 0, 1)

        passive = points(pos) - points(start) + points(step_end) - points(own_end)
        timing["passive_window"] = passive.sum(0).mean()
        timing["passive_deadline"] = passive[-1].mean()
        timing["after_quotes"] = score(own_end[-1])
        timing["overshoot"] = np.sum(end / target > 1)
        timing["excess_lots"] = np.maximum((end - target) * np.sign(target), 0).sum()
        timing["mean_abs_error"] = np.abs(end - target).mean()
        timing["ever_full_then_short"] = np.sum((points(step_end).max(0) == 1) & (points(end) < 1))
    if "taker_q" in data:
        lots = data["taker_q"][has].sum()
        slip = data["slip"][has].sum()
        np.testing.assert_allclose(slip / len(target), data["cost"], rtol=1e-6)
        timing["taker_lots_per_seat"] = "" if liquid else lots / len(target)
        timing["ticks_per_lot"] = "" if liquid or not lots else slip / lots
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
