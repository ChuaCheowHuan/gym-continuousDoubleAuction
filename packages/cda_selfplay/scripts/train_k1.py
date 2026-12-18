"""Stage 1b part 3: the K1 training check.

Trains seat 0 of the told-value market with the core PPO loop, then scores it
against the scripted told seat on fresh episodes (cda_selfplay/known_truth.py).

    python scripts/train_k1.py --iterations 300 --seed 0 --out k1.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import jax  # noqa: E402

from cda_selfplay import config  # noqa: E402
from cda_selfplay import known_truth  # noqa: E402


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--iterations", type=int, required=True)
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--eval-episodes", type=int, required=True)
    p.add_argument("--out", type=str, required=True)
    a = p.parse_args(argv)
    cfg, pcfg = config.load(), config.load_ppo()
    res = known_truth.k1_check(cfg, pcfg, a.iterations, a.seed, a.eval_episodes)
    res.pop("params")
    res["device"] = str(jax.devices()[0])
    with open(a.out, "w") as fh:
        json.dump(res, fh, indent=2)
    print(json.dumps({k: v for k, v in res.items() if k != "curve"}, indent=2))


if __name__ == "__main__":
    main()
