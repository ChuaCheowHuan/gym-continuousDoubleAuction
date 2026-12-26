"""The research instruments that read arrays (Phase 7g-i): they measure and change nothing.

A port of `cda_selfplay/instruments.py` (packages/cda_selfplay/docs/instruments.md). Everything here is numpy on the host over finished episodes or arrays
collected from them, so nothing touches the exchange's step or an agent. This part has the pieces that need no record of the episode:

* stylized facts of a mid-price series and their bands, the census's pass test over cells, rule P&L and P&L by counterparty class;
* ridge probes against a shuffled-label baseline, Probe 3's lean-move and position gap;
* plasticity monitors and learned-model alarms.

The thresholds are the provisional ones of `stage0.md`, in `config/tunable_constants.json` -> `jax_instruments` (rule 1); each is also a keyword argument,
so the stage that freezes one passes the frozen value. The census, the accounting alarms and the attribution of a finished episode need the exchange's record
of it (7g-ii).
"""

from __future__ import annotations

from typing import Dict, NamedTuple, Optional

import math

import numpy as np

from .. import config_loader

MAKER, INFORMED, EXECUTOR, OTHER, SAT_OUT = 0, 1, 2, 3, -1
CELL_NAMES = {
    MAKER: "maker",
    INFORMED: "informed taker",
    EXECUTOR: "need-driven executor",
    OTHER: "other",
}


def _setting(name, value):
    """`value` if given, else the configured threshold."""
    return config_loader.constants("jax_instruments")[name] if value is None else value


def bands():
    """The five gated facts' bands from the config, as (low, high) with +-inf for no bound."""
    raw = config_loader.constants("jax_instruments")["bands"]
    return {
        k: (-np.inf if lo is None else lo, np.inf if hi is None else hi)
        for k, (lo, hi) in raw.items()
    }


# ---------------------------------------------------------------------------
# Attribution (the pieces that read an attribution's arrays)
# ---------------------------------------------------------------------------


class Attribution(NamedTuple):
    trading: np.ndarray  # [..., S] P&L from fills, marked at the value, before fees
    fees: np.ndarray  # [..., S]
    rule: np.ndarray  # [..., S] anything else (marking, liquidation); zero in the core
    nav: np.ndarray  # [..., S] episode P&L
    by_counterparty: np.ndarray  # [..., S, S] seat i's trading P&L made against seat j


def rule_pnl_alarm(att: Attribution, seat: int, limit_share=None) -> np.ndarray:
    """True where `seat`'s rule P&L passes `limit_share` of its absolute P&L (provisional 10%)."""
    limit_share = _setting("rule_pnl_share", limit_share)
    edge = np.abs(att.nav[..., seat])
    return np.abs(att.rule[..., seat]) > limit_share * np.maximum(edge, 1e-9)


def pnl_by_class(att: Attribution, seat: int, classes: np.ndarray) -> Dict[int, np.ndarray]:
    """`seat`'s trading P&L against each counterparty class (`classes` [..., S] of codes)."""
    pair = att.by_counterparty[..., seat, :]
    return {int(c): np.where(classes == c, pair, 0.0).sum(-1) for c in np.unique(classes)}


def census_pass(cells: np.ndarray, learning_seats: int, share=None, diversity_max=None):
    """(passes, details): each named cell has a learning seat in at least `share` of markets.

    `cells` is [markets, S]. Diversity (largest cell's share of learning seats under `diversity_max`) is reported, not gated, until Stage 2 sets a band.
    """
    share, diversity_max = (
        _setting("census_share", share),
        _setting("census_diversity_max", diversity_max),
    )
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
# Stylized facts
# ---------------------------------------------------------------------------


def _acf1(x):
    x = np.asarray(x, float)
    if x.size < 3 or x.std() == 0:
        return np.nan
    x = x - x.mean()
    return float(np.dot(x[:-1], x[1:]) / np.dot(x, x))


def stylized_facts(mid: np.ndarray, imbalance: np.ndarray, block=None) -> Dict[str, float]:
    """The five gated facts for one market's mid and touch-imbalance series.

    A statistic the market leaves undefined (a mid that never moves) is nan, which fails its band, so a dead market cannot pass by leaving facts undefined.
    """
    block = int(_setting("abs_acf_block", block))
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
    r_block = np.diff(mid[::block])
    out["abs_acf10"] = abs(_acf1(r_block)) if r_block.size > 3 else np.nan
    return out


def facts_in_bands(facts: Dict[str, float], band=None) -> Dict[str, bool]:
    band = bands() if band is None else band
    return {k: bool(np.isfinite(v) and band[k][0] < v < band[k][1]) for k, v in facts.items()}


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
    lam=None,
    shuffles=None,
    min_score=None,
    sds=None,
    seed=None,
) -> ProbeResult:
    """A ridge probe against the same probe on shuffled labels (instruments.md section 2).

    With `classes`, labels are integers, the probe is ridge on one-hot targets, and its score is held-out accuracy minus the majority class's share.
    Features are standardized on the training set, and a held-out score below zero counts as zero (a probe cannot know less than nothing), which keeps an
    overfitted shuffled probe from inflating the baseline's spread.
    """
    lam, shuffles = _setting("probe_lam", lam), int(_setting("probe_shuffles", shuffles))
    min_score, sds, seed = (
        _setting("probe_min_score", min_score),
        _setting("probe_sds", sds),
        int(_setting("probe_seed", seed)),
    )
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


def lean_move(lean, mid, horizon=None) -> float:
    """Probe 3: corr(action lean at t, mid change from t to t + horizon)."""
    horizon = int(_setting("lean_horizon", horizon))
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


def dormant_share(activations, tau=None) -> float:
    """Share of units whose mean |activation| is below `tau` of the layer's mean (ReDo). `activations` is [samples, units] for one layer."""
    tau = _setting("dormant_tau", tau)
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


def fixed_probe_fit(features_train, target_train, features_test, target_test, lam=None) -> float:
    """The fixed-probe learning test: held-out R2 of a fresh linear head on fixed features.

    A closed-form ridge head stands in for the 200 gradient steps of the spec; a falling score across checkpoints is the sign of lost plasticity.
    """
    lam = _setting("fixed_probe_lam", lam)
    w, Xm, ym = _ridge(np.asarray(features_train, float), np.asarray(target_train, float), lam)
    pred = (np.asarray(features_test, float) - Xm) @ w + ym
    return _r2(np.asarray(target_test, float), pred)


def collapse_alarm(latents, std_min=None, prev_offdiag=None) -> bool:
    """True when a self-prediction latent has collapsed: low spread, or off-diagonal covariance rising."""
    std_min = _setting("collapse_std_min", std_min)
    z = np.asarray(latents, float)
    std = z.std(0).mean()
    c = np.cov(z, rowvar=False)
    off = float(np.abs(c - np.diag(np.diag(c))).mean())
    rising = prev_offdiag is not None and off > prev_offdiag
    return bool(std < std_min or rising)


def model_exploitation_alarm(imagined_return, real_return, real_seed_sd: float) -> bool:
    """True when imagined return beats real return by more than the real seed spread."""
    return bool(np.mean(imagined_return) - np.mean(real_return) > real_seed_sd)


# ---------------------------------------------------------------------------
# Over a finished episode (7g-ii): the record, accounting, attribution, the census
# ---------------------------------------------------------------------------


class Episode(NamedTuple):
    """A finished episode (or a batch, with leading axes) as the instruments read it: the attributes of the research market's `State` they use.
    Money is in price units (ticks times the tick size), cash net of fees; `rec` is `envs/research/record.Record` as numpy."""

    cash: np.ndarray  # [..., S]
    fees_paid: np.ndarray  # [..., S]
    pos: np.ndarray  # [..., S]
    value: np.ndarray  # [...]
    t: np.ndarray  # [...] steps taken
    trades: np.ndarray  # [...]
    target: np.ndarray  # [..., L]
    has_target: np.ndarray  # [..., L]
    active: np.ndarray  # [..., S]
    cap: np.ndarray  # [..., S] each seat's position cap
    rec: object
    quality: Optional[np.ndarray] = (
        None  # [..., L] each agent's signal quality (`signals.NONE`, `LOW`, `HIGH`)
    )
    maker_fee: Optional[np.ndarray] = (
        None  # [..., S] each seat's maker fee per contract at the opening price, in price units
    )


def snapshot(cfg, state) -> Episode:
    """The exchange's state after an episode (one, or a batch stacked on the first axis) as an `Episode`. Needs `research.instruments`.

    A seat's cash is its NAV at the hidden value less its starting NAV and less its position at that value (the research market's cash, net of fees)."""
    import jax
    import jax.numpy as jnp

    from ..envs.account import money
    from ..envs.exchg import terminal_value as tv

    if state.res is None or state.res.rec is None:
        raise ValueError("snapshot needs the research.instruments overlay")
    S, L, rs = cfg.n_agents + cfg.n_random, cfg.n_agents, cfg.research

    def one(s):
        res = s.res
        value = res.value.value.astype(jnp.float64)
        nav = tv.settlement_nav(s.accs, value / cfg.tick)[:S]
        pos = s.accs.net_position[:S]
        cash = (nav - s.accs.init_nav[:S]) / money.UNIT - pos * value
        cap = (
            res.ep.seat_cap
            if res.ep is not None
            else jnp.full(S, rs.base_settings()["position_cap"])
        )
        tr = res.traits
        target = tr.target if tr is not None else jnp.zeros(L, jnp.int32)
        has = tr.has_target if tr is not None else jnp.zeros(L, bool)
        active = res.active if res.active is not None else jnp.ones(S, bool)
        ranged = {} if res.ep is None else res.ep.values  # this episode's drawn settings
        maker_bps = ranged.get("maker_fee_bps", cfg.maker_fee_bps)
        mult = jnp.ones(S) if res.ep is None else res.ep.seat_fee_mult
        maker_fee = jnp.float64(cfg.initial_price_min) * maker_bps * mult / 1e4
        return Episode(
            cash,
            s.accs.fees_paid[:S] / money.UNIT,
            pos,
            value,
            s.t_step,
            res.rec.trades,
            target,
            has,
            active,
            cap,
            res.rec,
            res.quality,
            maker_fee,
        )

    batched = jnp.ndim(state.t_step) > 0
    ep = jax.vmap(one)(state) if batched else one(state)
    return jax.tree_util.tree_map(np.asarray, ep)


class AccountingAlarm(RuntimeError):
    """The conservation identity failed: a bug, never a result."""


class PositionAlarm(RuntimeError):
    """A seat passed its position cap: a bug in the action mapping."""


def accounting_residual(s) -> np.ndarray:
    """|sum of cash + sum of fees| per market; zero up to rounding."""
    return np.abs(np.asarray(s.cash).sum(-1) + np.asarray(s.fees_paid).sum(-1))


def check_accounting(s, abs_tol=None, rel_tol=None) -> None:
    """Raise `AccountingAlarm` unless positions and money are conserved in every market.

    Positions must sum to zero exactly; cash plus fees may miss zero by `abs_tol` ticks plus `rel_tol` of the notional traded."""
    abs_tol, rel_tol = (
        _setting("accounting_abs_tol", abs_tol),
        _setting("accounting_rel_tol", rel_tol),
    )
    pos_sum = np.abs(np.asarray(s.pos).sum(-1))
    traded = np.abs(np.asarray(s.rec.flow_n)).sum((-1, -2)) / 2
    resid = accounting_residual(s)
    bad = (pos_sum != 0) | (resid > abs_tol + rel_tol * traded)
    if np.any(bad):
        raise AccountingAlarm(
            f"conservation failed in {int(bad.sum())} market(s): max |sum pos| {pos_sum.max()}, max residual {resid.max():.4f}"
        )


def check_positions(s) -> None:
    """Raise `PositionAlarm` if any seat holds more than its own cap."""
    over = np.abs(np.asarray(s.pos)) > np.asarray(s.cap)
    if np.any(over):
        raise PositionAlarm(f"{int(over.sum())} seat(s) past their position cap")


def attribution(s) -> Attribution:
    """Split each seat's P&L: trading (fills marked at the value), fees, the rule's (anything else), NAV, and trading by counterparty."""
    v = np.asarray(s.value)[..., None, None]
    pair = np.asarray(s.rec.flow_q) * v - np.asarray(s.rec.flow_n)
    trading = pair.sum(-1)
    fees = np.asarray(s.fees_paid)
    navv = np.asarray(s.cash) + np.asarray(s.pos) * np.asarray(s.value)[..., None]
    rule = navv - (trading - fees)
    return Attribution(trading, fees, rule, navv, pair)


class Census(NamedTuple):
    two_sided: np.ndarray  # share of steps in which it posted a bid and an ask
    spread_capture: np.ndarray  # price units per passive contract
    half_life: np.ndarray  # steps for inventory to halve (inf if it does not revert)
    fill_ratio: np.ndarray  # contracts filled passively / contracts quoted
    alignment: np.ndarray  # corr(position, value - mid) over the episode's steps
    completion: np.ndarray  # share of the target reached by the deadline (nan without one)
    cell: np.ndarray  # MAKER, INFORMED, EXECUTOR, OTHER, or SAT_OUT


def census(
    s,
    learning_seats: int,
    *,
    two_sided_min=None,
    half_life_max=None,
    alignment_min=None,
    completion_min=None,
) -> Census:
    """The census measures and cells of every seat, from finished episodes."""
    two_sided_min, half_life_max = (
        _setting("census_two_sided_min", two_sided_min),
        _setting("census_half_life_max", half_life_max),
    )
    alignment_min, completion_min = (
        _setting("census_alignment_min", alignment_min),
        _setting("census_completion_min", completion_min),
    )
    rec, L = s.rec, learning_seats
    steps = np.maximum(np.asarray(s.t), 1)[..., None].astype(float)
    two = np.asarray(rec.two_sided, float) / steps
    maker_q = np.asarray(rec.maker_q, float)
    capture = np.where(
        maker_q > 0, np.asarray(rec.spread_cap, float) / np.maximum(maker_q, 1e-9), 0.0
    )
    a = np.asarray(rec.align, float)
    n = steps
    sx, sy, sxx, syy, sxy = (a[..., i] for i in range(5))
    cov = sxy / n - (sx / n) * (sy / n)
    vx = sxx / n - (sx / n) ** 2
    vy = syy / n - (sy / n) ** 2
    align = np.where((vx > 1e-12) & (vy > 1e-12), cov / np.sqrt(np.maximum(vx * vy, 1e-24)), 0.0)
    inv = np.asarray(rec.inv, float)
    slope = np.where(inv[..., 1] > 0, inv[..., 0] / np.maximum(inv[..., 1], 1e-9), 0.0)
    with np.errstate(divide="ignore"):
        half = np.where(slope < 0, math.log(2) / np.maximum(-slope, 1e-12), np.inf)
    quoted = np.asarray(rec.quoted_q, float)
    fill = np.where(quoted > 0, maker_q / np.maximum(quoted, 1e-9), 0.0)
    shape = two.shape
    completion = np.full(shape, np.nan)
    tgt = np.asarray(s.target).astype(float)
    got = np.asarray(rec.deadline_pos).astype(float)
    comp = np.where(
        tgt != 0, np.clip(got * np.sign(tgt) / np.maximum(np.abs(tgt), 1), 0, 1), (got == 0) * 1.0
    )
    completion[..., :L] = np.where(np.asarray(s.has_target), comp, np.nan)
    has_target = np.zeros(shape, bool)
    has_target[..., :L] = np.asarray(s.has_target)
    cell = np.full(shape, OTHER)
    is_exec = has_target & (np.nan_to_num(completion, nan=0.0) >= completion_min)
    cell = np.where(is_exec, EXECUTOR, cell)
    cell = np.where(align >= alignment_min, INFORMED, cell)
    is_maker = (two >= two_sided_min) & (capture > 0) & (half <= half_life_max)
    cell = np.where(is_maker, MAKER, cell)
    cell = np.where(np.asarray(s.active), cell, SAT_OUT)
    return Census(two, capture, half, fill, align, completion, cell)


def market_facts(s, length=None) -> Dict[str, float]:
    """Stylized facts of one finished market (an unbatched `Episode`)."""
    mid = np.asarray(s.rec.mid_hist)
    n = int(length if length is not None else min(int(s.t), mid.shape[0]))
    return stylized_facts(mid[:n], np.asarray(s.rec.imb_hist)[:n])


def trade_floor(s, learning_seats: int, per_seat_per=None, minimum=None):
    """(trades per active learning seat per `per_seat_per` steps, meets the floor) per market."""
    per_seat_per, minimum = (
        _setting("trade_floor_per", per_seat_per),
        _setting("trade_floor_min", minimum),
    )
    seats = np.maximum(np.asarray(s.active)[..., :learning_seats].sum(-1), 1)
    steps = np.maximum(np.asarray(s.t), 1)
    rate = np.asarray(s.trades) / seats / steps * per_seat_per
    return rate, rate >= minimum
