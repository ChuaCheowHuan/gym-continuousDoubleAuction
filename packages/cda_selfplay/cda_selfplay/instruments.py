"""Instruments (Stage 1b part 2): they measure and change nothing (docs/instruments.md).

Everything here reads finished episodes (a `market.State` after its last step,
possibly batched over markets with leading axes) or arrays collected from them, on
the host with numpy. Nothing here touches the market's step or any agent, so the
instruments run everywhere without breaking the pure-RL rule (P1).

* **Accounting and attribution** (judge.md section 1): conservation, trading P&L,
  fees, rule P&L, and P&L split by counterparty.
* **The behaviour census** (instruments.md section 1): six measures per seat and
  the cell each seat falls in.
* **Stylized facts and the trade floor** (sections 5 and 6).
* **Probes** (section 2): ridge probes against a shuffled-label baseline, and Probe
  3's lean-move and pos-gap.
* **Plasticity monitors** (section 3) and **alarms** (section 4).

Thresholds are the provisional ones of docs/stage0.md; each is a keyword argument
so the stage that fixes it can pass the frozen value.
"""

from __future__ import annotations

import math
from typing import Dict, NamedTuple

import numpy as np

MAKER, INFORMED, EXECUTOR, OTHER, SAT_OUT = 0, 1, 2, 3, -1
CELL_NAMES = {
    MAKER: "maker",
    INFORMED: "informed taker",
    EXECUTOR: "need-driven executor",
    OTHER: "other",
}


def _np(x):
    return np.asarray(x)


# ---------------------------------------------------------------------------
# Accounting and attribution
# ---------------------------------------------------------------------------


class AccountingAlarm(RuntimeError):
    """The conservation identity failed: a bug, never a result."""


class PositionAlarm(RuntimeError):
    """A seat passed its position cap: a bug in the action mapping."""


def accounting_residual(s) -> np.ndarray:
    """|sum of cash + sum of fees| per market; zero up to float rounding."""
    return np.abs(_np(s.cash).sum(-1) + _np(s.fees_paid).sum(-1))


def check_accounting(s, abs_tol: float = 1.0, rel_tol: float = 1e-6) -> None:
    """Raise `AccountingAlarm` unless positions and money are conserved in every market.

    Positions must sum to zero exactly. Money is float32, so cash plus fees may miss
    zero by rounding: `abs_tol` ticks plus `rel_tol` of the notional traded (measured
    2026-12-18: at most 0.5 ticks on about 2 million traded).
    """
    pos_sum = np.abs(_np(s.pos).sum(-1))
    traded = np.abs(_np(s.rec.flow_n)).sum((-1, -2)) / 2
    resid = accounting_residual(s)
    bad = (pos_sum != 0) | (resid > abs_tol + rel_tol * traded)
    if np.any(bad):
        raise AccountingAlarm(
            f"conservation failed in {int(bad.sum())} market(s): "
            f"max |sum pos| {pos_sum.max()}, max residual {resid.max():.4f}"
        )


def check_positions(s) -> None:
    """Raise `PositionAlarm` if any seat holds more than its own cap."""
    over = np.abs(_np(s.pos)) > _np(s.ep.cap)
    if np.any(over):
        raise PositionAlarm(f"{int(over.sum())} seat(s) past their position cap")


class Attribution(NamedTuple):
    trading: np.ndarray  # [..., S] P&L from fills, marked at the value, before fees
    fees: np.ndarray  # [..., S]
    rule: np.ndarray  # [..., S] anything else (marking, liquidation); zero in the core
    nav: np.ndarray  # [..., S] episode P&L
    by_counterparty: np.ndarray  # [..., S, S] seat i's trading P&L made against seat j


def attribution(s) -> Attribution:
    """Split each seat's P&L (judge.md section 1)."""
    v = _np(s.value)[..., None, None]
    pair = _np(s.rec.flow_q) * v - _np(s.rec.flow_n)
    trading = pair.sum(-1)
    fees = _np(s.fees_paid)
    navv = _np(s.cash) + _np(s.pos) * _np(s.value)[..., None]
    rule = navv - (trading - fees)
    return Attribution(trading, fees, rule, navv, pair)


def rule_pnl_alarm(att: Attribution, seat: int, limit_share: float = 0.10) -> np.ndarray:
    """True where `seat`'s rule P&L passes `limit_share` of its absolute P&L (provisional 10%)."""
    edge = np.abs(att.nav[..., seat])
    return np.abs(att.rule[..., seat]) > limit_share * np.maximum(edge, 1e-9)


def pnl_by_class(att: Attribution, seat: int, classes: np.ndarray) -> Dict[int, np.ndarray]:
    """`seat`'s trading P&L against each counterparty class (`classes` [..., S] of codes)."""
    pair = att.by_counterparty[..., seat, :]
    return {int(c): np.where(classes == c, pair, 0.0).sum(-1) for c in np.unique(classes)}


# ---------------------------------------------------------------------------
# The behaviour census
# ---------------------------------------------------------------------------


class Census(NamedTuple):
    two_sided: np.ndarray  # share of steps in which it posted a bid and an ask
    spread_capture: np.ndarray  # ticks per passive contract
    half_life: np.ndarray  # steps for inventory to halve (inf if it does not revert)
    fill_ratio: np.ndarray  # contracts filled passively / contracts quoted
    alignment: np.ndarray  # corr(position, value - mid) over the episode's steps
    completion: np.ndarray  # share of the target reached by the deadline (nan without one)
    cell: np.ndarray  # MAKER, INFORMED, EXECUTOR, OTHER, or SAT_OUT


def census(
    s,
    cfg,
    *,
    two_sided_min: float = 0.5,
    half_life_max: float = 20.0,
    alignment_min: float = 0.2,
    completion_min: float = 0.95,
) -> Census:
    """The census measures and cells of every seat, from finished episodes."""
    rec = s.rec
    L = cfg.learning_seats
    steps = np.maximum(_np(s.t), 1)[..., None].astype(float)
    two = _np(rec.two_sided) / steps
    maker_q = _np(rec.maker_q)
    capture = np.where(maker_q > 0, _np(rec.spread_cap) / np.maximum(maker_q, 1e-9), 0.0)
    a = _np(rec.align)
    n = steps
    sx, sy, sxx, syy, sxy = (a[..., i] for i in range(5))
    cov = sxy / n - (sx / n) * (sy / n)
    vx = sxx / n - (sx / n) ** 2
    vy = syy / n - (sy / n) ** 2
    align = np.where((vx > 1e-12) & (vy > 1e-12), cov / np.sqrt(np.maximum(vx * vy, 1e-24)), 0.0)
    inv = _np(rec.inv)
    slope = np.where(inv[..., 1] > 0, inv[..., 0] / np.maximum(inv[..., 1], 1e-9), 0.0)
    with np.errstate(divide="ignore"):
        half = np.where(slope < 0, math.log(2) / np.maximum(-slope, 1e-12), np.inf)
    quoted = _np(rec.quoted_q)
    fill = np.where(quoted > 0, maker_q / np.maximum(quoted, 1e-9), 0.0)
    shape = two.shape
    completion = np.full(shape, np.nan)
    tgt = _np(s.target).astype(float)
    got = _np(rec.deadline_pos).astype(float)
    comp = np.where(
        tgt != 0, np.clip(got * np.sign(tgt) / np.maximum(np.abs(tgt), 1), 0, 1), (got == 0) * 1.0
    )
    completion[..., :L] = np.where(_np(s.has_target), comp, np.nan)
    has_target = np.zeros(shape, bool)
    has_target[..., :L] = _np(s.has_target)
    cell = np.full(shape, OTHER)
    is_exec = has_target & (np.nan_to_num(completion, nan=0.0) >= completion_min)
    cell = np.where(is_exec, EXECUTOR, cell)
    cell = np.where(align >= alignment_min, INFORMED, cell)
    is_maker = (two >= two_sided_min) & (capture > 0) & (half <= half_life_max)
    cell = np.where(is_maker, MAKER, cell)
    cell = np.where(_np(s.active), cell, SAT_OUT)
    return Census(two, capture, half, fill, align, completion, cell)


def census_pass(
    cells: np.ndarray, learning_seats: int, share: float = 0.8, diversity_max: float = 0.7
):
    """(passes, details): each named cell has a learning seat in at least `share` of markets.

    `cells` is [markets, S]. Diversity (largest cell's share of learning seats under
    `diversity_max`) is reported, not gated, until Stage 2 sets a band.
    """
    c = np.asarray(cells)[:, :learning_seats]
    present = {
        name: float(np.mean(np.any(c == code, axis=1)))
        for code, name in CELL_NAMES.items()
        if code != OTHER
    }
    taking = c[c != SAT_OUT]
    largest = (
        max((float(np.mean(taking == code)) for code in CELL_NAMES), default=0.0)
        if taking.size
        else 0.0
    )
    passes = all(v >= share for v in present.values())
    return passes, {
        "present_share": present,
        "largest_cell_share": largest,
        "diverse": largest < diversity_max,
    }


# ---------------------------------------------------------------------------
# Stylized facts and the trade floor
# ---------------------------------------------------------------------------

BANDS = {
    "kurtosis": (1.0, np.inf),
    "vol_clustering": (0.05, np.inf),
    "abs_acf10": (-np.inf, 0.1),
    "bounce": (-np.inf, 0.0),
    "flow_moves_price": (0.1, np.inf),
}


def _acf1(x):
    x = np.asarray(x, float)
    if x.size < 3 or x.std() == 0:
        return np.nan
    x = x - x.mean()
    return float(np.dot(x[:-1], x[1:]) / np.dot(x, x))


def stylized_facts(mid: np.ndarray, imbalance: np.ndarray) -> Dict[str, float]:
    """The five gated facts for one market's mid and touch-imbalance series.

    A statistic the market leaves undefined (a mid that never moves) is nan, which
    fails its band, so a dead market cannot pass by leaving facts undefined.
    """
    mid = np.asarray(mid, float)
    r = np.diff(mid)
    out = {}
    if r.size > 3 and r.std() > 0:
        z = (r - r.mean()) / r.std()
        out["kurtosis"] = float(np.mean(z**4) - 3.0)
        out["vol_clustering"] = _acf1(np.abs(r))
        out["bounce"] = _acf1(r)
        imb = np.asarray(imbalance, float)[1:]
        out["flow_moves_price"] = float(np.corrcoef(imb, r)[0, 1]) if imb.std() > 0 else np.nan
    else:
        out.update(kurtosis=np.nan, vol_clustering=np.nan, bounce=np.nan, flow_moves_price=np.nan)
    blocks = mid[::10]
    r10 = np.diff(blocks)
    out["abs_acf10"] = abs(_acf1(r10)) if r10.size > 3 else np.nan
    return out


def facts_in_bands(facts: Dict[str, float], bands=BANDS) -> Dict[str, bool]:
    return {k: bool(np.isfinite(v) and bands[k][0] < v < bands[k][1]) for k, v in facts.items()}


def market_facts(s, length=None) -> Dict[str, float]:
    """Stylized facts of one finished market (unbatched state)."""
    n = int(length if length is not None else min(int(s.t), _np(s.rec.mid_hist).shape[0]))
    return stylized_facts(_np(s.rec.mid_hist)[:n], _np(s.rec.imb_hist)[:n])


def trade_floor(s, cfg, per_seat_per: int = 50, minimum: float = 1.0):
    """(trades per active learning seat per `per_seat_per` steps, meets the floor) per market."""
    L = cfg.learning_seats
    seats = np.maximum(_np(s.active)[..., :L].sum(-1), 1)
    steps = np.maximum(_np(s.t), 1)
    rate = _np(s.trades) / seats / steps * per_seat_per
    return rate, rate >= minimum


# ---------------------------------------------------------------------------
# Probes
# ---------------------------------------------------------------------------


def _ridge(X, y, lam):
    Xm = X.mean(0)
    ym = y.mean(0)
    Xc = X - Xm
    w = np.linalg.solve(Xc.T @ Xc + lam * np.eye(X.shape[1]), Xc.T @ (y - ym))
    return w, Xm, ym


def _standardize(train, test):
    """z-score with the training set's statistics; constant columns are dropped."""
    m, sd = train.mean(0), train.std(0)
    keep = sd > 1e-9
    return (train[:, keep] - m[keep]) / sd[keep], (test[:, keep] - m[keep]) / sd[keep]


def _r2(y, pred):
    ss = np.sum((y - y.mean()) ** 2)
    return float(1 - np.sum((y - pred) ** 2) / ss) if ss > 0 else 0.0


class ProbeResult(NamedTuple):
    score: float  # held-out R2 (regression) or accuracy above chance (classes)
    shuffled_mean: float
    shuffled_sd: float
    reads: bool


def probe(
    X_train,
    y_train,
    X_test,
    y_test,
    *,
    classes: bool = False,
    lam: float = 10.0,
    shuffles: int = 5,
    min_score: float = 0.1,
    sds: float = 3.0,
    seed: int = 0,
) -> ProbeResult:
    """A ridge probe against the same probe on shuffled labels (instruments.md section 2).

    With `classes`, labels are integers, the probe is ridge on one-hot targets, and its
    score is held-out accuracy minus the majority class's share. Features are
    standardized on the training set, and a held-out score below zero counts as zero
    (a probe cannot know less than nothing), which keeps an overfitted shuffled probe
    from inflating the baseline's spread.
    """
    Xtr, Xte = _standardize(np.asarray(X_train, float), np.asarray(X_test, float))
    ytr, yte = np.asarray(y_train), np.asarray(y_test)
    rng = np.random.default_rng(seed)

    def fit_score(labels):
        if classes:
            k = int(max(ytr.max(), yte.max())) + 1
            Y = np.eye(k)[labels.astype(int)]
            w, Xm, Ym = _ridge(Xtr, Y, lam)
            pred = ((Xte - Xm) @ w + Ym).argmax(1)
            chance = np.bincount(yte.astype(int), minlength=k).max() / yte.size
            return max(float(np.mean(pred == yte) - chance), 0.0)
        w, Xm, ym = _ridge(Xtr, labels.astype(float), lam)
        return max(_r2(yte.astype(float), (Xte - Xm) @ w + ym), 0.0)

    score = fit_score(ytr)
    sh = np.array([fit_score(rng.permutation(ytr)) for _ in range(shuffles)])
    sd = float(sh.std())
    reads = score >= min_score and score > sh.mean() + sds * max(sd, 1e-9)
    return ProbeResult(float(score), float(sh.mean()), sd, bool(reads))


def lean_move(lean, mid, horizon: int = 16) -> float:
    """Probe 3: corr(action lean at t, mid change from t to t + horizon) (cda_rsi stage1.md)."""
    lean = np.asarray(lean, float)
    mid = np.asarray(mid, float)
    if lean.size <= horizon:
        return float("nan")
    move = mid[horizon:] - mid[:-horizon]
    a = lean[: move.size]
    if a.std() == 0 or move.std() == 0:
        return 0.0
    return float(np.corrcoef(a, move)[0, 1])


def pos_gap(position, mispricing) -> float:
    """Probe 3: corr(position, value - mid); near zero means positions ignore the mispricing."""
    p = np.asarray(position, float)
    m = np.asarray(mispricing, float)
    if p.std() == 0 or m.std() == 0:
        return 0.0
    return float(np.corrcoef(p, m)[0, 1])


# ---------------------------------------------------------------------------
# Plasticity monitors and learned-model alarms
# ---------------------------------------------------------------------------


def dormant_share(activations, tau: float = 0.025) -> float:
    """Share of units whose mean |activation| is below `tau` of the layer's mean (ReDo).

    `activations` is [samples, units] for one layer.
    """
    a = np.abs(np.asarray(activations, float)).mean(0)
    return float(np.mean(a < tau * max(a.mean(), 1e-12)))


def grad_norms(grads) -> Dict[str, float]:
    """The L2 norm of each leaf of a gradient pytree (a dict of arrays, nested)."""
    out = {}

    def walk(prefix, node):
        if isinstance(node, dict):
            for k, v in node.items():
                walk(f"{prefix}/{k}" if prefix else str(k), v)
        elif isinstance(node, (list, tuple)):
            for i, v in enumerate(node):
                walk(f"{prefix}/{i}", v)
        else:
            out[prefix] = float(np.linalg.norm(np.asarray(node, float)))

    walk("", grads)
    return out


def fixed_probe_fit(
    features_train, target_train, features_test, target_test, lam: float = 1.0
) -> float:
    """The fixed-probe learning test: held-out R2 of a fresh linear head on fixed features.

    A closed-form ridge head stands in for the 200 gradient steps of the spec; a falling
    score across checkpoints is the sign of lost plasticity.
    """
    w, Xm, ym = _ridge(np.asarray(features_train, float), np.asarray(target_train, float), lam)
    pred = (np.asarray(features_test, float) - Xm) @ w + ym
    return _r2(np.asarray(target_test, float), pred)


def collapse_alarm(latents, std_min: float = 0.1, prev_offdiag=None) -> bool:
    """True when a self-prediction latent has collapsed: low spread, or off-diagonal covariance rising."""
    z = np.asarray(latents, float)
    std = z.std(0).mean()
    c = np.cov(z, rowvar=False)
    off = float(np.abs(c - np.diag(np.diag(c))).mean())
    rising = prev_offdiag is not None and off > prev_offdiag
    return bool(std < std_min or rising)


def model_exploitation_alarm(imagined_return, real_return, real_seed_sd: float) -> bool:
    """True when imagined return beats real return by more than the real seed spread."""
    return bool(np.mean(imagined_return) - np.mean(real_return) > real_seed_sd)
