"""The L0 training arms, as gym-CDA config overrides (plan P2, stages A and C, and P5).

Every arm trains in the scored market (`exogenous` on, `terminal_valuation: "settlement"`).
An arm is a list of named parts, each a set of `train_config.json` overrides, so what an arm
changes is readable from its name:

- `dial_market`: the arm's base market is the panel's training market, its first validation
  edge regime (`dial_settlement` since panel version 5, 2026-12-06): the exogenous market with
  the fundamental moving four times as far and the informed traders 4 steps late, where public
  data predicts the mispricing well enough to trade (docs/l0.md). Without it an arm trains in
  gym-CDA's default exogenous market (`EXO`), version 4's `exo_settlement`.
- `small_orders`: `mkt_max_size` 10, `limit_size_multiple` 2, read from the evaluator's
  protocol, which plays every seat at these sizes since Approval 2 (2026-12-04). The size
  action is a fraction of `mkt_max_size`, so gym-CDA's default 100 / 10 let an order reach
  about 500 contracts against 20 a level.
- `trade_tape`: gym-CDA's recent-trade block, the newest `trade_history` prints (16, the
  protocol's, Approval 3): a plain tape of signed size, distance from mid and age, so the
  policy can see order flow without hand-built features. Needs encoder_type `mlp`.
- `long_explore`: entropy falls from 0.01 to 0.003 over 400 iterations instead of to 0.001
  over 16, so the policy is not deterministic before it has seen a trade pay.
- `panel_bots`: the panel's validation opponents (mm_tight, momentum_fast, meanrev_fast,
  random) in the opponent seats, through the `rsi_curriculum` wrapper's scripted members.
- `llm_bots`: the vetted Claude-written bots (`cda_rsi/llm_agents/bots/manifest.json`, LLM agents
  milestone M2) in half of the opponent seats, through the `rsi_curriculum` wrapper's
  `llm_bot` members, each in its own sandboxed child with noise-trader order sizes. Training
  only: the panel does not change. Added 2026-12-07 for milestone M3 (an arm with the bots
  against the same arm without, `--add llm_bots`).
- `bots_no_info`: with `regime_mix`, only the markets without a fundamental seat the panel's
  validation opponents (as `panel_bots`: 80%, the league 20%); the dial markets keep the
  league alone. Added 2026-12-08 for D9 (Huan: "yes, proceed"): D6 to D7q trained those
  markets only against copies of themselves, with no background traders, and were scored
  there against these bots, losing up to 1% to mm_tight.
- `regime_mix`: each episode's market is drawn, equally weighted, from the panel's validation
  regimes (the four edge markets and the three no-information ones, in panel version 4 and
  in version 5, whose edge markets are the dial markets; `exo_replay_btc` is left out, a 60-step replay of one 64-row file), through the
  `rsi_curriculum` wrapper. The no-information markets train at gym-CDA's liquidation value,
  as the evaluator scores them. Added 2026-12-05: the arms trained only in the exogenous
  market lost 0.2-1% in the markets they never saw.
- `warm_start`: both trainable modules start from a behaviour-cloned public rule
  (`warmstart.py`, gym-CDA `init_weights_from`): a Priority 1 rule, or since 2026-12-05 the
  panel's market maker, the public rule panel version 4 is calibrated on, or since 2026-12-06
  the predictor fitted in the dial market, the rule panel version 5 is calibrated on.
- `anchor`: with `warm_start`, the `rsi_anchor` extension adds `ANCHOR_COEFF` times the mean
  KL from the cloned module to the policy to PPO's loss (`anchor.py`). Added 2026-12-06: the
  clone earned +0.081% on the dial markets' edge cells before any update, and D1 and D2 kept
  only +0.0045% and +0.024% of it after 1M steps.
- `anchor_strong`: `anchor` at `ANCHOR_STRONG_COEFF` (1.0), five times the weight.
- `anchor_edge`: `anchor` counted only in the markets with a hidden fundamental (the dial
  markets; `rsi_anchor`'s `edge_only`), so in the no-information markets PPO is free to learn
  to sit out. Needs `regime_mix`. Added 2026-12-06: D3 kept the clone's edge (+0.098%) and also
  its losses in the no-information markets (-0.07% to -0.10% on all 18 checkpoints).
- `flatten`: the `rsi_flatten` extension charges, in training only, inventory held on an
  episode's last 64 steps in the markets without a fundamental (`flatten.py`). Needs
  `regime_mix`. Added 2026-12-06: D4 ended those episodes about 10 lots long or short and lost
  about 0.04% selling them, three to seven times the no-harm margin.
- `flatten_strong`: with `flatten`, its charge at `FLATTEN_STRONG` (coeff 0.2, ten times the
  default, over the last 128 steps instead of 64). Added 2026-12-08 for D10 (Huan's choice
  after D9's diagnostic): D9's high-edge modules ended the no-information episodes holding
  117-277 lots and lost 0.29-0.74% liquidating them, though `flatten` at 0.02 was on.
- `activity`: the `rsi_activity` extension (`activity.py`): prints per step and two shares,
  computed in the module from the observation's recent-trade block and added to the inputs of
  `pi` and `vf` through zero-initialised maps. No observation or evaluator change. Added
  2026-12-07 (D7): the D arms could not tell the no-information markets from the dial ones.
- `flow`: the `rsi_flow` extension (`flow.py`): the predictor's order-flow features (signed
  volume over 1, 4 and 16 steps and since the episode began, touch and depth imbalance, the mid's
  move), computed in the module from the newest book frame with the last 16 steps' signed volume
  kept as recurrent state, and added to the inputs of `pi` and `vf` through zero-initialised maps.
  No observation or evaluator change. Added 2026-12-08 (D8): the predictor's largest weight is
  16-step flow, which the observation's 4 frames and 16 prints (about 5 steps) cannot show.
- `quiet`: the `rsi_quiet` extension (`quiet.py`) charges, in training only, a position held
  on any step the agent's own tape reads fewer than 2 prints per step. D7's fallback.
- `gentle`: a smaller learning rate (2e-5) and entropy bonus (0.003 falling to 0.001 over 100
  iterations), for fine-tuning a clone rather than learning from scratch. Applied after
  `long_explore`, so it replaces that schedule.
- `step_charge`: with `regime_mix`, the markets without a fundamental value the position
  against the book on every step (gym-CDA 2.7 `step_valuation: "liquidation"`), so each step's
  reward is the change in what the position would sell for. The episode total is unchanged;
  the charge for a position the book cannot absorb is felt while it is held. Added 2026-12-05:
  A3 and A4 ended those episodes 85-360 lots long or short and lost 0.2-1.4% selling them,
  while about breaking even at the mark (docs/l0.md).
- `mispricing_aux`: the `rsi_mispricing` extension's auxiliary loss (Priority 5).
- `book_aux`: the `rsi_selfsup` extension (`selfsup.py`): a training-only head predicting the
  mid's move over the next 4 and 16 steps and the signed trade flow over the next 4, its
  targets read from the book and the tape afterwards, never from the hidden fundamental.
  Added 2026-12-07 for D6: Huan's rule that L0 is RL only, every signal from the order book.
- `cbp_metrics`: Continual Backprop's `metrics_only` mode, if cda-cbp is installed: no change
  to training, a record of dead units.

`speed` (Priority 3) is not an arm: it changes how fast a run samples, not what it learns, and
any arm can take it (`--speed`).
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Mapping, Sequence

from cda_rsi.evaluator import panel as _panel

#: gym-CDA's default exogenous market (docs/31), panel version 4's `exo_settlement` regime;
#: `dial_market` moves an arm to panel version 5's training market.
EXO: Dict[str, Any] = {"exogenous": {"enabled": True}, "terminal_valuation": "settlement"}

#: The evaluator's env: the order sizes and the trade tape an arm trains with are the ones it
#: is scored with.
PROTOCOL_ENV: Dict[str, Any] = _panel.load_panel()["protocol"]["env"]


def training_market(panel: Mapping[str, Any] | None = None) -> Dict[str, Any]:
    """`dial_market`'s env keys: the panel's first validation `edge` regime (`dial_settlement`
    since panel version 5), as a regime writes them over the protocol."""
    panel = panel if panel is not None else _panel.load_panel()
    reg = next(
        r for r in _panel.regimes(dict(panel), "validation") if r.get("role", "edge") == "edge"
    )
    return copy.deepcopy(reg.get("env", {}))


#: `gentle`: a smaller step and a smaller entropy bonus, for fine-tuning a cloned module rather
#: than learning from scratch (gym-CDA's defaults: lr 5e-5; entropy 0.01 falling to 0.001, or
#: with `long_explore` to 0.003). An entropy bonus pulls a cloned policy toward uniform, away from
#: the rule it copied.
GENTLE: Dict[str, Any] = {
    "lr": 2e-5,
    "entropy_coeff": 0.003,
    "entropy_coeff_final": 0.001,
    "entropy_decay_iters": 100,
}
#: `anchor`'s KL weight (the `rsi_anchor` extension, `l0/anchor.py`), and `anchor_strong`'s. 0.2
#: is RLlib PPO's own starting `kl_coeff` (for the step-to-step KL); five times that holds the
#: policy much closer, so D3 and D3s bracket the weight.
ANCHOR_COEFF = 0.2
ANCHOR_STRONG_COEFF = 1.0

PARTS: Dict[str, Dict[str, Any]] = {
    "dial_market": training_market(),
    "small_orders": {k: PROTOCOL_ENV[k] for k in ("mkt_max_size", "limit_size_multiple")},
    "trade_tape": {"trade_history": PROTOCOL_ENV["trade_history"]},
    "long_explore": {"entropy_coeff_final": 0.003, "entropy_decay_iters": 400},
    "gentle": dict(GENTLE),
    # The next ones need files or extensions; `config.py` fills them in.
    "anchor": {},
    "anchor_strong": {},
    "anchor_edge": {},
    "flatten": {},
    "flatten_strong": {},
    "activity": {},
    "quiet": {},
    "flow": {},
    "panel_bots": {},
    "llm_bots": {},
    "bots_no_info": {},
    "regime_mix": {},
    "step_charge": {},
    "warm_start": {},
    "mispricing_aux": {},
    "book_aux": {},
    "cbp_metrics": {},
}

#: A1's parts: the three causes of L0's collapse the 2.05M-step curve showed, all addressed.
_A1 = ["small_orders", "long_explore", "trade_tape"]

#: The arms of the plan's P2 experiment table, plus the single-change arms and P5's arm.
ARMS: Dict[str, Dict[str, Any]] = {
    "A0": {"parts": [], "note": "control: the scored market, gym-CDA's defaults"},
    "small_orders": {"parts": ["small_orders"], "note": "smaller orders only"},
    "long_explore": {"parts": ["long_explore"], "note": "longer exploration only"},
    "trade_tape": {"parts": ["trade_tape"], "note": "the recent-trade block only"},
    "A1": {
        "parts": _A1,
        "note": "small orders + long entropy + the recent-trade block",
    },
    "A2": {
        "parts": _A1 + ["panel_bots"],
        "note": "A1 + the panel's validation bots in the opponent seats",
    },
    "W1": {
        "parts": _A1 + ["warm_start"],
        "note": "A1 started from a behaviour-cloned Priority 1 rule",
    },
    "X1": {
        "parts": _A1 + ["mispricing_aux"],
        "note": "A1 + the auxiliary mispricing head (Priority 5)",
    },
    "A3": {
        "parts": _A1 + ["regime_mix"],
        "note": "A1 trained across every validation market type",
    },
    "A4": {
        "parts": _A1 + ["regime_mix", "warm_start"],
        "note": "A3 started from the cloned panel market maker",
    },
    "A5": {
        "parts": _A1 + ["regime_mix", "step_charge", "warm_start"],
        "note": "A4 with the position charged against the book every step where nothing settles",
    },
    "A5n": {
        "parts": _A1 + ["regime_mix", "step_charge"],
        "note": "A5 without the warm start (A3 + the per-step charge)",
    },
    "D0": {
        "parts": _A1 + ["dial_market"],
        "note": "A1 in the panel version 5 dial market (control for D1)",
    },
    "D1": {
        "parts": _A1 + ["dial_market", "warm_start"],
        "note": "D0 started from the cloned dial-market predictor",
    },
    "D2": {
        "parts": _A1 + ["dial_market", "regime_mix", "step_charge", "warm_start"],
        "note": "D1 trained across every panel version 5 validation market, A5's recipe",
    },
    "D3": {
        "parts": _A1
        + ["dial_market", "regime_mix", "step_charge", "warm_start", "anchor", "gentle"],
        "note": "D2 kept near the clone: a KL penalty to it, a smaller step and entropy bonus",
    },
    "D3s": {
        "parts": _A1
        + ["dial_market", "regime_mix", "step_charge", "warm_start", "anchor_strong", "gentle"],
        "note": "D3 with five times the KL weight",
    },
    "D4": {
        "parts": _A1
        + ["dial_market", "regime_mix", "step_charge", "warm_start", "anchor_edge", "gentle"],
        "note": "D3 anchored only in the markets with information, free to sit out elsewhere",
    },
    "D5": {
        "parts": _A1
        + [
            "dial_market",
            "regime_mix",
            "step_charge",
            "warm_start",
            "anchor_edge",
            "gentle",
            "flatten",
        ],
        "note": "D4 charged for inventory held near the end of the no-information markets",
    },
    # Huan, 2026-12-07: RL only, every signal from the order book; no predictor, no warm start
    # from it, no anchor to it. D6 is PPO from scratch with D5's market and inventory charges.
    "D6": {
        "parts": _A1 + ["dial_market", "regime_mix", "step_charge", "flatten", "book_aux"],
        "note": "PPO from scratch, D5's markets and charges, a book-only self-supervised head",
    },
    "D6-noaux": {
        "parts": _A1 + ["dial_market", "regime_mix", "step_charge", "flatten"],
        "note": "D6 without the self-supervised head (its ablation)",
    },
    # Huan, 2026-12-07: D7 is D6 with a market-activity input, computed in the module from the
    # tape the observation already carries (no evaluator change). D6 is its control; D7q, the
    # stay-flat charge in quiet markets, is the fallback, run only if D7 still trades there.
    "D7": {
        "parts": _A1
        + ["dial_market", "regime_mix", "step_charge", "flatten", "book_aux", "activity"],
        "note": "D6 with how busy the market is as an input (prints per step, from the tape)",
    },
    # Huan, 2026-12-08: D8 is D6-noaux with the predictor's order-flow features and a 16-step
    # memory of signed volume inside the module ("module with memory": no observation or
    # evaluator change). D6-noaux is its control.
    "D8": {
        "parts": _A1 + ["dial_market", "regime_mix", "step_charge", "flatten", "flow"],
        "note": "D6-noaux with order flow over 1, 4 and 16 steps and since the start as inputs",
    },
    "D7q": {
        "parts": _A1
        + ["dial_market", "regime_mix", "step_charge", "flatten", "book_aux", "activity", "quiet"],
        "note": "D7 charged for positions held while its own tape reads a quiet market",
    },
    # Huan, 2026-12-08: train the no-information markets against the panel's bots. D9 is
    # D6-noaux with the bots in those markets' opponent seats only; D6-noaux is its control.
    "D9": {
        "parts": _A1 + ["dial_market", "regime_mix", "step_charge", "flatten", "bots_no_info"],
        "note": "D6-noaux with the panel's bots as opponents in the no-information markets",
    },
    # Huan, 2026-12-08 (after D9's diagnostic): D9 with ten times the end-of-episode inventory
    # charge in the no-information markets, over twice the window. D9 is its control.
    "D10": {
        "parts": _A1
        + [
            "dial_market",
            "regime_mix",
            "step_charge",
            "flatten",
            "bots_no_info",
            "flatten_strong",
        ],
        "note": "D9 with the no-information end charge at 0.2 over the last 128 steps",
    },
}

#: `flatten_strong`'s `rsi_flatten` settings (D10): ten times the default charge, twice the window.
FLATTEN_STRONG = {"coeff": 0.2, "window": 128}

#: Panel regimes `regime_mix` leaves out of training: a 60-step replay of one 64-row file, with
#: its own tick and horizon, would teach the file rather than a market.
MIX_SKIP = ("exo_replay_btc",)
#: How a market without a fundamental values the final position in training: gym-CDA's
#: liquidation value, the evaluator's score there.
NO_FUNDAMENTAL = {"exogenous": {"enabled": False}, "terminal_valuation": "liquidation"}
#: What `step_charge` adds to those markets: every step valued against the book (gym-CDA 2.7).
STEP_CHARGE = {"step_valuation": "liquidation"}


def regime_mix(
    panel: Mapping[str, Any] | None = None, step_charge: bool = False
) -> List[Dict[str, Any]]:
    """`regime_mix`'s curriculum regimes: every validation regime but `MIX_SKIP`, equally
    weighted, each with the env keys that build its market over the arm's own env. With
    `step_charge`, the markets without a fundamental take `STEP_CHARGE` too."""
    panel = panel if panel is not None else _panel.load_panel()
    out = []
    for reg in _panel.regimes(dict(panel), "validation"):
        if reg["name"] in MIX_SKIP:
            continue
        env = copy.deepcopy(reg.get("env", {}))
        if not (env.get("exogenous") or {}).get("enabled"):
            env = merge(env, NO_FUNDAMENTAL)
            if step_charge:
                env = merge(env, STEP_CHARGE)
        out.append({"name": reg["name"], "env": env, "weight": 1.0})
    return out


#: The opponent mix of `panel_bots`: the panel's validation opponents, equally weighted, beside
#: gym-CDA's own pool. The league share keeps the run's champions in some seats.
BOTS_LEAGUE_WEIGHT = 0.2

#: The plan's run length and checkpoint spacing, in env steps.
STEPS = 1_000_000
CHECKPOINT_EVERY = 100_000
#: The plan's L0 tier: 4 agents (2 trained), 512-step episodes.
AGENTS, TRAINED, MAX_STEP = 4, 2, 512


def merge(base: Mapping[str, Any], over: Mapping[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(dict(base))
    for k, v in over.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), Mapping):
            out[k] = merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def arm(name: str) -> Dict[str, Any]:
    if name not in ARMS:
        raise ValueError(f"unknown arm {name!r}; known: {sorted(ARMS)}")
    return ARMS[name]


def overrides(name: str, extra_parts: Sequence[str] = ()) -> Dict[str, Any]:
    """The arm's config-only overrides (the scored market and every config part)."""
    out = dict(EXO)
    for part in list(arm(name)["parts"]) + list(extra_parts):
        if part not in PARTS:
            raise ValueError(f"unknown part {part!r}; known: {sorted(PARTS)}")
        out = merge(out, PARTS[part])
    return out


def parts(name: str, extra_parts: Sequence[str] = ()) -> List[str]:
    return list(dict.fromkeys(list(arm(name)["parts"]) + list(extra_parts)))


def batch_steps(max_step: int = MAX_STEP, episodes_per_iter: int | None = None) -> int:
    if episodes_per_iter is None:
        from gym_continuousDoubleAuction.train.config import TrainConfig

        episodes_per_iter = int(TrainConfig().num_episodes_per_iter)
    return int(max_step) * int(episodes_per_iter)


def iterations(steps: int, max_step: int = MAX_STEP, episodes_per_iter: int | None = None) -> int:
    """Iterations to reach `steps` env steps (gym-CDA trains one batch per iteration)."""
    return max(1, math.ceil(int(steps) / batch_steps(max_step, episodes_per_iter)))


def checkpoint_freq(every: int = CHECKPOINT_EVERY, max_step: int = MAX_STEP) -> int:
    return max(1, round(int(every) / batch_steps(max_step)))
