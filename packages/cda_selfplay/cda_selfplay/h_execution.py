"""Replay each H phase exit on matched markets with random orders both off and on."""

import argparse
import csv
import hashlib
import json
from pathlib import Path

import jax
import jax.numpy as jnp
import numpy as np

from . import config, g_choices, g_panel, market, ppo, stage2


def usage(actions, has, quality, n):
    """Decode the paired index before counting quote sides and trader traits."""
    paired = actions[..., 1] == n
    decoded = actions.copy()
    decoded[..., 2] = np.where(paired, n, actions[..., 2])
    result = g_choices.quote_stats(decoded)
    result["paired"] = paired.mean()
    for name, mask in [
        ("target", has),
        ("no_target", ~has),
        ("high", quality == market.HIGH),
        ("none", quality == market.NONE),
    ]:
        result["paired_" + name] = paired[:, mask].mean() if mask.any() else np.nan
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--first", type=int, default=0)
    parser.add_argument("--stop", type=int, default=None)
    for key in ("plan", "run", "out"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    raw = args.plan.read_bytes()
    plan = json.loads(raw)
    header = json.loads((args.run / "progress.jsonl").read_text().splitlines()[0])
    assert (
        hashlib.sha256(raw).hexdigest() == header["plan_sha256"] and header["paired_offset"] == 16
    )
    phases = plan["curriculum"]["phases"]
    cfg = stage2.phase_config(phases[-1], paired_offset=16)
    init, _, act = ppo.make(cfg, config.load_ppo(**plan["ppo_overrides"]))
    like = init(jax.random.PRNGKey(0))
    replay = g_panel.make_run(cfg, act)
    with args.out.open("w", newline="") as f:
        writer = None
        for i in plan["seeds"][args.first : args.stop]:
            path = args.run / f"seed_{i}"
            k0, k1 = jax.random.split(jax.random.PRNGKey(1_000_000 + i))
            keys = jax.random.split(k0, plan["final_eval_episodes"])
            for index, phase in enumerate(phases):
                prefix = path / f"exit_{index}"
                if not prefix.with_suffix(".json").exists():
                    break
                ck = stage2._load_ckpt(str(prefix), like.params, like.opt_state)
                assert ck["phase"] == index
                # The same underlying reset keys isolate changes to fees and signal mix.
                cases = [(index, index, 0), (index, index, 1)]
                if index < 2:
                    cases.extend(
                        (mix, fee, 0)
                        for mix in (0, 1)
                        for fee in (0, 1)
                        if (mix, fee) != (index, index)
                    )
                reference = None
                for mix, fee, random in cases:
                    schedule = stage2.phase_config(phases[fee])
                    settings = stage2.phase_config(
                        phases[mix],
                        paired_offset=16,
                        maker_fee_bps=schedule.maker_fee_bps,
                        taker_fee_bps=schedule.taker_fee_bps,
                    )
                    base = jax.vmap(lambda k, c=settings: market.reset(c, k))(keys)
                    states = base._replace(
                        rand_p=base.rand_p * random,
                        rec=base.rec._replace(passive=jnp.zeros((*base.pos.shape, 3))),
                    )
                    result = replay(ck["params"], states, k1, 0)
                    row, detail = g_panel.measure(settings, result)
                    if reference is None:
                        reference = detail
                    for name in ("target", "deadline", "has", "risk", "value"):
                        np.testing.assert_array_equal(detail[name], reference[name])
                    sampling = usage(
                        detail["actions"], detail["has"], detail["quality"], len(cfg.quote_offsets)
                    )
                    out = dict(
                        seed=i,
                        phase=phase["name"],
                        signals=phases[mix]["name"],
                        fees=phases[fee]["name"],
                        random=random,
                        **sampling,
                        **{k: v for k, v in row.items() if not k.startswith("selected_")},
                    )
                    if writer is None:
                        writer = csv.DictWriter(f, fieldnames=list(out), lineterminator="\n")
                        writer.writeheader()
                    writer.writerow(out)
                    f.flush()


if __name__ == "__main__":
    main()
