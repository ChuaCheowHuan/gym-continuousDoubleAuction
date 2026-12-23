"""The command line: `python -m gym_continuousDoubleAuction_jax.train.cli` (the counterpart of gym-CDA's
`train/cli.py`). Every flag defaults to the value in `config/train_config.json` (rule 1: precedence is that
file, then `--config <other file>` is not ported, then the flags), so a flag appears here only to override."""

import argparse
import logging
import sys

from .train import RunConfig, train


def _parse_args(argv=None) -> RunConfig:
    p = argparse.ArgumentParser(description="Train the CDA league with the JAX port.")
    p.add_argument("--agents", type=int, dest="num_agents")
    p.add_argument("--trained-agents", type=int, dest="num_trained_agents")
    p.add_argument("--iters", type=int, dest="num_iters")
    p.add_argument("--num-envs", type=int, dest="num_envs")
    p.add_argument("--market-preset", dest="market_preset")
    p.add_argument("--max-step", type=int, dest="max_step")
    p.add_argument("--episodes-per-iter", type=int, dest="num_episodes_per_iter")
    p.add_argument("--chkpt-freq", type=int, dest="chkpt_freq")
    p.add_argument("--chkpt-keep", type=int, dest="chkpt_keep")
    p.add_argument("--log-base-dir", dest="log_base_dir")
    p.add_argument("--run-id", dest="run_id")
    p.add_argument("--restore", action="store_true", default=None, dest="is_restore")
    p.add_argument("--restore-path", dest="restore_path")
    p.add_argument("--seed", type=int, dest="seed")
    p.add_argument("--delta", action="store_true", default=None, dest="num_iters_is_delta")
    args = vars(p.parse_args(argv))
    return RunConfig(**{k: v for k, v in args.items() if v is not None})


def main(argv=None) -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    train(_parse_args(argv))


if __name__ == "__main__":
    main(sys.argv[1:])
