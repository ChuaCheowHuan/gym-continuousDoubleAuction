"""Live metrics and statistics (plan §11.5).

- P&L after fees, per UTC day and in total; Sharpe and Sortino of daily P&L (annualised over 365
  days, crypto trades every day); maximum drawdown of the NAV path.
- Execution: fill rate (filled orders over placed orders), maker share, markouts (mid move 1 s,
  10 s and 60 s after each fill, signed by the fill's direction: negative is adverse selection).
- Deflated Sharpe ratio (Bailey and López de Prado 2014): the probability that the true Sharpe
  is above zero after correcting for `trials` strategies tried on the same window, and for the
  skew and kurtosis of the returns.
- Spearman rank correlation, for RQ7 (sim score vs live score across candidates).
"""

from __future__ import annotations

import bisect
import math
from datetime import datetime, timezone
from typing import Dict, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as _st

EULER_GAMMA = 0.5772156649015329
MARKOUT_S = (1, 10, 60)


def daily_pnl(navs: Sequence[Tuple[int, float]]) -> Dict[str, float]:
    """`[(t_ns, nav)]` -> {UTC day: P&L that day} (close of day minus close of the day before)."""
    out: Dict[str, float] = {}
    if not navs:
        return out
    prev_close: float = navs[0][1]  # the first day is measured from the first NAV
    current: Optional[str] = None
    close = prev_close
    for t, nav in navs:
        d = datetime.fromtimestamp(t / 1e9, tz=timezone.utc).strftime("%Y-%m-%d")
        if d != current:
            if current is not None:
                out[current] = close - prev_close
                prev_close = close
            current = d
        close = nav
    out[current] = close - prev_close
    return out


def sharpe(x: Sequence[float], periods: float = 365.0) -> Optional[float]:
    a = np.asarray(x, float)
    if a.size < 2 or a.std(ddof=1) == 0:
        return None
    return float(a.mean() / a.std(ddof=1) * math.sqrt(periods))


def sortino(x: Sequence[float], periods: float = 365.0) -> Optional[float]:
    a = np.asarray(x, float)
    down = a[a < 0]
    if a.size < 2 or down.size == 0:
        return None
    dd = math.sqrt(float(np.mean(np.minimum(a, 0.0) ** 2)))
    return float(a.mean() / dd * math.sqrt(periods)) if dd else None


def max_drawdown(navs: Sequence[float]) -> float:
    peak, worst = -math.inf, 0.0
    for v in navs:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, (v - peak) / peak)
    return worst


def markouts(
    fills, mids: Sequence[Tuple[int, float]], horizons_s=MARKOUT_S
) -> Dict[str, Optional[float]]:
    """Mean signed mid move per unit after each fill (`fills`: objects with t_ns, side, mid)."""
    ts = [t for t, _ in mids]
    out: Dict[str, Optional[float]] = {}
    for h in horizons_s:
        vals = []
        for f in fills:
            if f.mid is None:
                continue
            i = bisect.bisect_left(ts, f.t_ns + int(h * 1e9))
            if i < len(ts):
                sign = 1.0 if f.side == "bid" else -1.0
                vals.append(sign * (mids[i][1] - f.mid))
        out[f"{h}s"] = float(np.mean(vals)) if vals else None
    return out


def deflated_sharpe(
    returns: Sequence[float], trials: int, sr_variance: Optional[float] = None
) -> Optional[float]:
    """P(true Sharpe > 0) for the best of `trials` tries (per-period Sharpe, not annualised)."""
    r = np.asarray(returns, float)
    n = r.size
    if n < 3 or r.std(ddof=1) == 0:
        return None
    sr = r.mean() / r.std(ddof=1)
    skew = float(_st.skew(r))
    kurt = float(_st.kurtosis(r, fisher=False))
    var = sr_variance if sr_variance is not None else 1.0 / (n - 1)
    if trials > 1:
        z1 = _st.norm.ppf(1 - 1.0 / trials)
        z2 = _st.norm.ppf(1 - 1.0 / (trials * math.e))
        sr0 = math.sqrt(var) * ((1 - EULER_GAMMA) * z1 + EULER_GAMMA * z2)
    else:
        sr0 = 0.0
    denom = 1 - skew * sr + (kurt - 1) / 4.0 * sr**2
    if denom <= 0:
        return None
    return float(_st.norm.cdf((sr - sr0) * math.sqrt(n - 1) / math.sqrt(denom)))


def spearman(a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    if len(a) < 3:
        return None
    rho = _st.spearmanr(a, b).statistic
    return None if rho != rho else float(rho)


def summary(
    broker, navs: Sequence[Tuple[int, float]], mids: Sequence[Tuple[int, float]], trials: int = 1
) -> Dict:
    daily = daily_pnl(navs)
    rets = [v / broker.capital for v in daily.values()]
    placed = [e for e in broker.events if e["kind"] == "place"]
    filled_ids = {f.order for f in broker.fills}
    end_nav = navs[-1][1] if navs else broker.capital
    return {
        "pnl": end_nav - broker.capital,
        "return": (end_nav - broker.capital) / broker.capital,
        "fees": broker.fees,
        "days": len(daily),
        "daily_pnl": daily,
        "sharpe": sharpe(rets),
        "sortino": sortino(rets),
        "deflated_sharpe": deflated_sharpe(rets, trials),
        "max_drawdown": max_drawdown([v for _, v in navs]),
        "orders": len(placed),
        "fills": len(broker.fills),
        "fill_rate": len(filled_ids) / len(placed) if placed else None,
        "maker_share": float(np.mean([f.passive for f in broker.fills])) if broker.fills else None,
        "markouts": markouts(broker.fills, mids),
        "final_position": broker.position,
        "rejected": broker.rejected,
    }
