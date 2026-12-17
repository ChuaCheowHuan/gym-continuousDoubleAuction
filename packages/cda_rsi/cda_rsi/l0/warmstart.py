"""Priority 2's warm start: clone a Priority 1 rule into the arm's PPO module.

1. **Demonstrations.** The rule plays seeded episodes in seat 0 of the arm's own env (its
   training env config, so the observation and the size settings are the ones PPO trains
   with), against the panel's validation opponents and two random noise seats. Each step
   records the 233-float observation seat 0 acted on and the rule's action.
2. **The module.** gym-CDA builds the arm's algorithm exactly as its trainer would (same config
   file and command-line arguments), and the first trainable module is taken from the Learner.
3. **Cloning.** Cross-entropy on the `category` head for every step; on limit-order steps,
   cross-entropy on the `price` and `price_offset` heads too (where a quote sits); and the
   Gaussian log-likelihood of the `size` head on market- and limit-order steps (the ones where
   the size is used). Heads a step ignores are left alone there: training them to one value
   would only cut the policy's entropy. The size target is mapped into the module's normalised
   range, since gym-CDA trains with RLlib's `normalize_actions`. The batch is moved to the
   module's device, so a module built on the GPU clones there.
4. **Saved** as an RLModule directory that gym-CDA's `init_weights_from` loads into every
   trainable module (`config.build_overrides`).

The demonstrations come from a rule that may read only public data (`large_print`,
`predictor`, or the panel's `market_maker`, which quotes around the book from its own
position), so the cloned policy learns nothing PPO could not see. The oracle is refused.
"""

from __future__ import annotations

import json
import os
import tempfile
from typing import Any, Dict, List, Optional

import numpy as np

from cda_rsi.baseline import episodes as ep_mod
from cda_rsi.baseline import rules
from cda_rsi.evaluator.opponents import Policy

#: Demonstration seeds start here, away from the panel's and the P1 dataset's.
SEED_BASE = 8_000_000
#: Rules a module may be cloned from: P1's public rules and the panel's market maker, which
#: reads only the book and its own position (panel version 4 is calibrated on it; version 5 on
#: the predictor).
WARM_RULES = tuple(rules.PUBLIC) + ("market_maker",)


class Demonstrator(Policy):
    kind = "demonstrator"

    def __init__(self, inner: Policy):
        self.inner = inner
        self.obs: List[np.ndarray] = []
        self.actions: List[Dict[str, Any]] = []

    def reset(self, seed):
        self.inner.reset(seed)

    def act(self, env, index, obs):
        a = self.inner.act(env, index, obs)
        self.obs.append(np.asarray(obs, dtype=np.float32))
        self.actions.append(a)
        return a


def train_env_config(meta: Dict[str, Any]) -> Dict[str, Any]:
    """The env config gym-CDA trains the arm in (its `TrainConfig.env_config`)."""
    return dict(_train_config(meta).env_config)


def _train_config(meta: Dict[str, Any], log_dir: Optional[str] = None):
    from gym_continuousDoubleAuction.train.cli import _parse_args

    from cda_rsi.l0.config import train_args

    log_dir = log_dir or tempfile.mkdtemp(prefix="l0-clone-")
    return _parse_args(train_args(dict(meta, iters=1), 0, log_dir))


def demonstrations(
    rule_spec: Dict[str, Any],
    env_config: Dict[str, Any],
    n_episodes: int,
    steps: Optional[int] = None,
    seed_base: int = SEED_BASE,
) -> Dict[str, np.ndarray]:
    """`{"obs", "category", "size"}` from `n_episodes` of the rule in seat 0."""
    if rule_spec["kind"] not in WARM_RULES:
        raise ValueError(
            f"clone only a public-information rule ({WARM_RULES}); {rule_spec['kind']!r} "
            "reads what the policy cannot see"
        )
    from cda_rsi.evaluator.play import play_episode

    env = dict(env_config)
    if steps is not None:
        env["max_step"] = int(steps)
    opps = ep_mod.validation_opponents()
    obs, cat, size, price, offset = [], [], [], [], []
    for i in range(int(n_episodes)):
        demo = Demonstrator(rules.build(rule_spec))
        others = ep_mod.panel_seats({"kind": "idle"}, opps[i % len(opps)])[1:]
        play_episode(env, [demo] + [rules.build(s) for s in others], seed_base + i)
        obs.extend(demo.obs)
        cat.extend(int(a["category"]) for a in demo.actions)
        size.extend(float(np.asarray(a["size"]).reshape(-1)[0]) for a in demo.actions)
        price.extend(int(a.get("price", 0)) for a in demo.actions)
        offset.extend(int(a.get("price_offset", 0)) for a in demo.actions)
    return {
        "obs": np.asarray(obs, dtype=np.float32),
        "category": np.asarray(cat, dtype=np.int64),
        "size": np.asarray(size, dtype=np.float32),
        "price": np.asarray(price, dtype=np.int64),
        "price_offset": np.asarray(offset, dtype=np.int64),
    }


def _slices(action_space) -> Dict[str, slice]:
    import gymnasium as gym

    out, offset = {}, 0
    for name, space in action_space.spaces.items():
        width = (
            int(space.n)
            if isinstance(space, gym.spaces.Discrete)
            else 2 * int(np.prod(space.shape))
        )
        out[name] = slice(offset, offset + width)
        offset += width
    return out


MARKET = (1, 5)  # buy / sell market (gym-CDA docs/06)
LIMIT = (2, 6)  # buy / sell limit


def clone_into(
    module,
    demos: Dict[str, np.ndarray],
    epochs: int = 20,
    batch: int = 512,
    lr: float = 1e-3,
    size_weight: float = 1.0,
    holdout: float = 0.2,
    seed: int = 0,
) -> Dict[str, Any]:
    """Behaviour-clone `demos` into `module` in place; return the fit's metrics."""
    import torch
    from ray.rllib.core.columns import Columns

    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    n = len(demos["category"])
    if n < 2:
        raise ValueError("too few demonstration steps to clone")
    order = rng.permutation(n)
    cut = max(1, int(round(n * (1 - holdout))))
    train_idx, test_idx = order[:cut], order[cut:]
    sl = _slices(module.action_space)
    box = module.action_space["size"]
    low, high = float(box.low.reshape(-1)[0]), float(box.high.reshape(-1)[0])
    params = [p for p in module.parameters() if p.requires_grad]
    # The batch goes where the module is: gym-CDA builds the Learner's module on the GPU when
    # one is visible (num_gpus_per_learner), and a CPU batch then fails in the first forward.
    device = params[0].device if params else torch.device("cpu")
    obs = torch.as_tensor(demos["obs"]).to(device)
    cat = torch.as_tensor(demos["category"]).to(device)
    # RLlib's normalize_actions: the module's Gaussian lives in [-1, 1], unsquashed to [low, high].
    size = torch.as_tensor((demos["size"] - low) / (high - low) * 2.0 - 1.0).to(device)
    market = torch.as_tensor(np.isin(demos["category"], MARKET)).to(device)
    limit = torch.as_tensor(np.isin(demos["category"], LIMIT)).to(device)
    sized = market | limit
    zeros = np.zeros(n, dtype=np.int64)
    price = torch.as_tensor(demos.get("price", zeros)).to(device)
    offset = torch.as_tensor(demos.get("price_offset", zeros)).to(device)
    opt = torch.optim.Adam(params, lr=lr)

    def losses(idx):
        idx = idx.to(device)
        out = module.forward_train({Columns.OBS: obs[idx]})
        logits = out[Columns.ACTION_DIST_INPUTS]
        ce = torch.nn.functional.cross_entropy(logits[:, sl["category"]], cat[idx])
        lim = limit[idx]
        if bool(lim.any()):
            # Where a limit order sits: its price level and offset heads, on limit steps only.
            for head, target in (("price", price), ("price_offset", offset)):
                ce = ce + torch.nn.functional.cross_entropy(
                    logits[lim][:, sl[head]], target[idx][lim]
                )
        mean, log_std = logits[:, sl["size"]].chunk(2, dim=-1)
        nll = 0.5 * ((size[idx, None] - mean) / log_std.exp()) ** 2 + log_std
        m = sized[idx]
        size_nll = nll[m].mean() if bool(m.any()) else torch.zeros((), device=device)
        acc = (logits[:, sl["category"]].argmax(-1) == cat[idx]).float().mean()
        return ce, size_nll, acc

    history = []
    module.train()
    for epoch in range(int(epochs)):
        perm = rng.permutation(train_idx)
        for start in range(0, len(perm), int(batch)):
            idx = torch.as_tensor(perm[start : start + int(batch)])
            ce, size_nll, _ = losses(idx)
            loss = ce + size_weight * size_nll
            opt.zero_grad()
            loss.backward()
            opt.step()
        with torch.no_grad():
            idx = torch.as_tensor(test_idx if len(test_idx) else train_idx)
            ce, size_nll, acc = losses(idx)
        history.append(
            {"epoch": epoch, "ce": float(ce), "size_nll": float(size_nll), "acc": float(acc)}
        )
    counts = np.bincount(demos["category"], minlength=sl["category"].stop - sl["category"].start)
    return {
        "steps": int(n),
        "holdout_steps": int(len(test_idx)),
        "category_share": (counts / counts.sum()).tolist(),
        "majority_acc": float(counts.max() / counts.sum()),
        "final": history[-1],
        "history": history,
    }


def clone(
    meta: Dict[str, Any],
    rule_spec: Dict[str, Any],
    out_dir: str,
    n_episodes: int = 32,
    steps: Optional[int] = None,
    epochs: int = 20,
    seed: int = 0,
) -> Dict[str, Any]:
    """Demonstrations, the arm's module, the clone; the module saved under `out_dir/module`."""
    import ray
    from gym_continuousDoubleAuction.train.build import build_algo

    cfg = _train_config(meta, os.path.join(out_dir, "build"))
    demos = demonstrations(rule_spec, dict(cfg.env_config), n_episodes, steps)
    started_ray = not ray.is_initialized()
    if started_ray:
        ray.init(num_cpus=2, include_dashboard=False, log_to_driver=False)
    algo, _ = build_algo(cfg)
    try:
        from gym_continuousDoubleAuction.train.policy.policy_handler import trainable_policy_ids

        pid = trainable_policy_ids(int(meta["trained_agents"]))[0]
        module = algo.learner_group._learner.module[pid].unwrapped()
        report = clone_into(module, demos, epochs=epochs, seed=seed)
        path = os.path.join(out_dir, "module")
        module.save_to_path(path)
    finally:
        algo.stop()
        if started_ray:
            ray.shutdown()
    report.update({"module": os.path.abspath(path), "rule": rule_spec, "arm": meta["arm"]})
    rep = dict(report, rule={k: v for k, v in rule_spec.items() if k != "params"})
    with open(os.path.join(out_dir, "clone.json"), "w") as fh:
        json.dump(rep, fh, indent=2, default=str)
    return report
