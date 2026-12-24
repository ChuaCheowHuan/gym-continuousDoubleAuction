"""CLI: `python -m gym_continuousDoubleAuction_jax.train.probe` (gym-CDA's `train/probe/__main__.py`).

Defaults come from `config/cli_defaults.json` -> `cda_probe`, shared with gym-CDA's; this module holds no
literal default. An encoder the config lists that this package does not have (`transformer`) is skipped with
a log line, so gym-CDA's defaults still run here.
"""

import argparse
import logging
import sys
from typing import Dict, List

import numpy as np

from ... import config_loader
from . import corpus as corpus_module
from . import features as features_module
from . import rank as rank_module
from . import report as report_module
from . import targets as targets_module

logger = logging.getLogger("gym_continuousDoubleAuction_jax.train.probe")


def _cli(key):
    return config_loader.cli_default("cda_probe", key)


def selectable_encoders(requested) -> List[str]:
    """`requested` without the architectures this package does not have (each skipped one is logged)."""
    keep = [e for e in requested or [] if e in features_module.ENCODERS]
    for e in set(requested or []) - set(keep):
        logger.info(
            "encoder %r is not in the JAX port (%s); skipped", e, list(features_module.ENCODERS)
        )
    return keep


def build_features(
    corpus, encoders: List[str], checkpoint=None, module_id=None, run_config=None
) -> Dict[str, np.ndarray]:
    """The feature matrices to compare: `raw`, each encoder untrained, and a checkpoint's module."""
    obs_dim = corpus.obs.shape[1]
    features = {features_module.RAW_FEATURES: features_module.raw(corpus)}
    for encoder_type in encoders:
        module = features_module.build_module(obs_dim, encoder_type)
        features[encoder_type] = features_module.latents(module, corpus)
        logger.info("%s: untrained latents %s", encoder_type, features[encoder_type].shape)
    if checkpoint:
        module = features_module.load_module(checkpoint, module_id, run_config)
        name = f"{module_id}@ckpt"
        features[name] = features_module.latents(module, corpus)
        logger.info("%s: trained latents %s", name, features[name].shape)
    return features


def main(argv=None):
    p = argparse.ArgumentParser(
        description="Score observation encoders on reward-free microstructure targets "
        "(gym-CDA's docs/23_probe_harness.md)."
    )
    p.add_argument(
        "--encoders",
        nargs="*",
        default=_cli("encoders"),
        help=f"Available: {', '.join(features_module.ENCODERS)}.",
    )
    p.add_argument(
        "--targets",
        nargs="*",
        default=_cli("targets"),
        help=f"Available: {', '.join(targets_module.selectable_targets())}.",
    )
    p.add_argument(
        "--horizons",
        nargs="*",
        type=int,
        default=_cli("horizons"),
        help="Steps ahead each target looks.",
    )
    p.add_argument("--episodes", type=int, default=_cli("num_episodes"))
    p.add_argument("--steps", type=int, default=_cli("max_step"))
    p.add_argument("--agents", type=int, default=_cli("num_agents"))
    p.add_argument("--seed", type=int, default=_cli("seed"))
    p.add_argument(
        "--parquet",
        type=str,
        default=None,
        help="Read the corpus from the episode record instead of running rollouts.",
    )
    p.add_argument("--max-rows", type=int, default=None, help="Cap on rows read from --parquet.")
    p.add_argument(
        "--book-mode",
        choices=("grid", "levels"),
        default=None,
        help="The run's book_mode; needed only for a width that fits both.",
    )
    p.add_argument(
        "--per-agent",
        action="store_true",
        help="Refused: per-agent rows are several per step and targets shift by rows (#188).",
    )
    p.add_argument(
        "--checkpoint",
        type=str,
        default=None,
        help="An iter_<n> checkpoint directory, scored alongside the untrained encoders.",
    )
    p.add_argument("--module-id", type=str, default=_cli("module_id"))
    p.add_argument(
        "--trained-agents",
        type=int,
        default=None,
        help="Trainable modules of the checkpoint's run (default: train_config.json).",
    )
    p.add_argument("--out", type=str, default=None, help="Write the report here too.")
    p.add_argument("--log-level", type=str, default=_cli("log_level") or "INFO")
    args = p.parse_args(argv)
    if args.per_agent:
        p.error(
            "--per-agent keeps several rows per step, and probe targets look a number of rows ahead, so "
            "the scores would be for the wrong step. Score a corpus with one row per step."
        )
    logging.basicConfig(level=args.log_level.upper(), format="%(levelname)s %(name)s: %(message)s")

    if args.parquet:
        corpus = corpus_module.from_parquet(
            args.parquet, max_rows=args.max_rows, per_agent=False, book_mode=args.book_mode
        )
    else:
        corpus = corpus_module.from_rollouts(
            num_episodes=args.episodes, max_step=args.steps, num_agents=args.agents, seed=args.seed
        )
    run_config = None
    if args.checkpoint:
        from ..train import RunConfig

        overrides = {"num_agents": args.agents}
        if args.trained_agents is not None:
            overrides["num_trained_agents"] = args.trained_agents
        run_config = RunConfig(**overrides)
    features = build_features(
        corpus, selectable_encoders(args.encoders), args.checkpoint, args.module_id, run_config
    )
    rows = report_module.run(corpus, features, args.targets, args.horizons)
    ranks = rank_module.rank_table(features)
    text = "\n".join(
        [
            f"Corpus: {corpus.describe()}",
            f"Source: {args.parquet or 'random-agent rollouts (JAX exchange)'}",
            "",
            report_module.render(rows, list(features)),
            "",
            rank_module.render(ranks, list(features)),
        ]
    )
    logger.info("probe report\n%s", text)
    if args.out:
        with open(args.out, "w") as handle:
            handle.write(text + "\n")
        logger.info("wrote %s", args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
