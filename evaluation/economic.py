"""Independent economic metrics computed from supplied episode observations."""

import math

from research import schema


def _number(value, name, *, minimum=None):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"invalid {name}")
    if minimum is not None and value < minimum:
        raise ValueError(f"invalid {name}")
    return value


def normalize_ledger_point(point, *, orders_released):
    """Convert ledger balances into conventional cash, preserving the input mapping."""
    if not isinstance(point, dict) or type(orders_released) is not bool:
        raise ValueError("ledger point and order release state required")
    cash = _number(point.get("cash"), "cash")
    hold = _number(point.get("cash_on_hold"), "cash on hold", minimum=0)
    position = _number(point.get("position"), "position")
    basis = _number(point.get("cost_basis"), "cost basis", minimum=0)
    borrowed = _number(point.get("borrowed"), "borrowed", minimum=0)
    normalized = None
    if all(value is not None for value in (cash, hold, position, basis, borrowed)):
        normalized = cash + hold - borrowed + (2 * basis if position < 0 else 0)
    return dict(point, normalized_cash=normalized, orders_released=orders_released)


def _book(point):
    """Validate current executable depth; None indicates unavailable or stale quotes."""
    fresh = point.get("quote_fresh")
    if fresh is None:
        return None
    if type(fresh) is not bool:
        raise ValueError("invalid quote freshness")
    if not fresh or point.get("bids") is None or point.get("asks") is None:
        return None
    sides = []
    for name in ("bids", "asks"):
        levels = point[name]
        if not isinstance(levels, list):
            raise ValueError("invalid depth")
        parsed = []
        for level in levels:
            if not isinstance(level, list) or len(level) != 2:
                raise ValueError("invalid level")
            price, quantity = level
            _number(price, "price", minimum=0)
            _number(quantity, "quantity", minimum=0)
            if price is None or quantity is None or price == 0 or quantity == 0:
                raise ValueError("invalid level")
            parsed.append((price, quantity))
        prices = [level[0] for level in parsed]
        if prices != sorted(prices, reverse=(name == "bids")):
            raise ValueError("unsorted depth")
        sides.append(parsed)
    bids, asks = sides
    if bids and asks and bids[0][0] > asks[0][0]:
        raise ValueError("crossed book")
    return bids, asks


def _mid(book):
    if book is None or not book[0] or not book[1]:
        return None
    return (book[0][0][0] + book[1][0][0]) / 2


def _liquidate(cash, position, book, rate):
    if cash is None or position is None:
        return None, None, None
    if position == 0:
        return cash, 0, 0
    if book is None or rate is None:
        return None, None, None
    remaining = abs(position)
    proceeds = 0
    for price, available in book[0 if position > 0 else 1]:
        quantity = min(remaining, available)
        proceeds += quantity * price
        remaining -= quantity
        if remaining == 0:
            break
    fees = proceeds * rate
    residual = math.copysign(remaining, position) if remaining else 0
    settled_cash = cash + (proceeds if position > 0 else -proceeds) - fees
    return (settled_cash if not remaining else None), residual, fees


def evaluate(episode):
    """Compute metrics from normalized cash; flows are cumulative net deposits."""
    if not isinstance(episode, dict):
        raise ValueError("episode must be an object")
    starting = _number(episode.get("starting_equity"), "starting equity", minimum=0)
    if starting == 0:
        raise ValueError("starting equity must be positive")
    rate = _number(episode.get("liquidation_fee_rate"), "liquidation fee rate", minimum=0)
    if rate is not None and rate > 1:
        raise ValueError("invalid liquidation fee rate")
    points = episode.get("points")
    if not isinstance(points, list) or not points:
        raise ValueError("points required")
    series = []
    for point in points:
        if not isinstance(point, dict):
            raise ValueError("invalid point")
        time = _number(point.get("time"), "time")
        if time is None or (series and time <= series[-1]["time"]):
            raise ValueError("point times must increase")
        cash = _number(point.get("normalized_cash"), "normalized cash")
        position = _number(point.get("position"), "position")
        deposits = _number(point.get("net_deposits"), "net deposits")
        book = _book(point)
        mid = _mid(book)
        equity = (
            cash + position * mid
            if cash is not None and position is not None and mid is not None
            else None
        )
        if position == 0 and cash is not None:
            equity = cash
        series.append(
            {
                "time": time,
                "cash": cash,
                "position": position,
                "deposits": deposits,
                "book": book,
                "mid": mid,
                "equity": equity,
            }
        )
    last = series[-1]
    released = points[-1].get("orders_released")
    if released is not None and type(released) is not bool:
        raise ValueError("invalid order release state")
    if released is True:
        liquidation, residual, exit_fees = _liquidate(
            last["cash"], last["position"], last["book"], rate
        )
    else:
        liquidation, residual, exit_fees = None, None, None

    def net_return(equity):
        if equity is None or starting is None or last["deposits"] is None:
            return None
        return (equity - starting - last["deposits"]) / starting

    exposure = [
        abs(p["position"] * p["mid"])
        if p["position"] is not None and p["mid"] is not None
        else (0 if p["position"] == 0 else None)
        for p in series
    ]
    adjusted = [
        p["equity"] - p["deposits"]
        if p["equity"] is not None and p["deposits"] is not None
        else None
        for p in series
    ]
    drawdown = None
    if starting is not None and all(value is not None for value in adjusted):
        peak = starting
        drawdown = 0.0
        for value in adjusted:
            peak = max(peak, value)
            drawdown = max(drawdown, (peak - value) / peak)
    trades = episode.get("trades")
    turnover = fees = None
    if trades is not None:
        if not isinstance(trades, list):
            raise ValueError("invalid trades")
        notionals, charges = [], []
        for trade in trades:
            if not isinstance(trade, dict):
                raise ValueError("invalid trade")
            quantity = _number(trade.get("quantity"), "trade quantity", minimum=0)
            price = _number(trade.get("price"), "trade price", minimum=0)
            fee = _number(trade.get("fee"), "trade fee")
            notionals.append(None if quantity is None or price is None else quantity * price)
            charges.append(fee)
        if all(value is not None for value in notionals):
            turnover = sum(notionals)
        if all(value is not None for value in charges):
            fees = sum(charges)
    activity = episode.get("activity")
    if activity is not None:
        if not isinstance(activity, dict):
            raise ValueError("invalid activity")
        activity = {
            key: _number(activity.get(key), key, minimum=0)
            for key in ("new_orders", "cancels", "fills", "steps")
        }
    opening = _number(episode.get("opening_price"), "opening price", minimum=0)
    if opening == 0:
        raise ValueError("opening price must be positive")
    closing = _number(episode.get("closing_price"), "closing price", minimum=0)
    book = last["book"]
    return {
        "midpoint_equity": last["equity"],
        "midpoint_return": net_return(last["equity"]),
        "liquidation_equity": liquidation,
        "liquidation_return": net_return(liquidation),
        "residual_inventory": residual,
        "liquidation_fees": exit_fees,
        "turnover_notional": turnover,
        "trading_fees": fees,
        "total_fees": fees + exit_fees if fees is not None and exit_fees is not None else None,
        "spread": book[1][0][0] - book[0][0][0] if book and book[0] and book[1] else None,
        "peak_exposure": max(exposure) if all(v is not None for v in exposure) else None,
        "max_drawdown": drawdown,
        "activity": activity,
        "final_over_opening": closing / opening
        if closing is not None and opening is not None
        else None,
    }


def evaluation_record(metadata, metrics):
    """Make a schema-compatible evaluation record without changing the registry or inputs."""
    record = dict(metadata, outcomes=metrics)
    schema.validate(record)
    if record["kind"] != "evaluation":
        raise ValueError("evaluation record required")
    return record


def price_diagnostics(ratios, *, low, high, share_limit):
    """Report closed-market price displacement with an explicit warning threshold."""
    if not isinstance(ratios, list) or not ratios:
        raise ValueError("price ratios required")
    for name, value in (("low", low), ("high", high), ("share_limit", share_limit)):
        if _number(value, name, minimum=0) is None:
            raise ValueError("price limits required")
    if low > high or share_limit > 1:
        raise ValueError("invalid price limits")
    for value in ratios:
        _number(value, "price ratio", minimum=0)
    if any(value is None for value in ratios):
        return {"outside_share": None, "hold_for_review": None}
    share = sum(value < low or value > high for value in ratios) / len(ratios)
    return {"outside_share": share, "hold_for_review": share > share_limit}


def summarize_development(*, trading, simulator, research, development_split_ids):
    """Summarize supplied development observations without combining system scores."""
    if (
        not isinstance(development_split_ids, (set, frozenset, list, tuple))
        or not development_split_ids
    ):
        raise ValueError("development split IDs required")
    if any(not isinstance(split, str) or not split for split in development_split_ids):
        raise ValueError("invalid development split IDs")
    identity_fields = (
        "split_id",
        "policy_digest",
        "simulator_digest",
        "controller_digest",
        "benchmark_version",
        "evaluator_digest",
        "metric_version",
    )
    for collection in (trading, simulator, research):
        if not isinstance(collection, list) or any(not isinstance(row, dict) for row in collection):
            raise ValueError("development observations must be lists of objects")
        expected = None
        for row in collection:
            if (
                row.get("purpose") != "development"
                or row.get("split_id") not in development_split_ids
            ):
                raise ValueError("protected or undeclared split")
            if any(
                not isinstance(row.get(key), str) or not row[key]
                for key in (*identity_fields, "source_id")
            ):
                raise ValueError("missing evidence identity")
            units = row.get("units")
            if (
                not isinstance(units, dict)
                or not units
                or any(
                    not isinstance(k, str) or not k or not isinstance(v, str) or not v
                    for k, v in units.items()
                )
            ):
                raise ValueError("invalid units")
            identity = tuple(row[key] for key in identity_fields) + (tuple(sorted(units.items())),)
            if expected is not None and identity != expected:
                raise ValueError("mixed evidence identity")
            expected = identity
    permitted = ("spread_capture", "signed_price_move", "inventory_revaluation", "costs")
    attribution = []
    for row in trading:
        value = row.get("fill_attribution")
        if value is not None:
            if not isinstance(value, dict) or not set(value).issubset(permitted):
                raise ValueError("invalid fill attribution")
            value = {key: _number(number, key) for key, number in value.items()}
        attribution.append(value)

    def values(rows, field, minimum=None):
        return [_number(row.get(field), field, minimum=minimum) for row in rows]

    def mean_or_unknown(numbers):
        return (
            sum(numbers) / len(numbers) if numbers and all(n is not None for n in numbers) else None
        )

    returns = values(trading, "liquidation_return")
    drawdowns = values(trading, "max_drawdown", minimum=0)
    distances = values(simulator, "distance", minimum=0)
    uncertainties = values(simulator, "uncertainty", minimum=0)
    coverages = values(simulator, "coverage", minimum=0)
    if any(value is not None and value > 1 for value in coverages):
        raise ValueError("invalid coverage")
    costs = values(research, "cost", minimum=0)
    outcomes = [row.get("outcome") for row in research]
    valid_outcomes = {
        "failed",
        "complete",
        "stopped",
        "invalid",
        "incomplete",
        "rejected",
        "retained",
    }
    if any(
        outcome is not None and (not isinstance(outcome, str) or outcome not in valid_outcomes)
        for outcome in outcomes
    ):
        raise ValueError("invalid proposal outcome")
    return {
        "trading": {
            "episodes": len(trading),
            "mean_after_cost_return": mean_or_unknown(returns),
            "max_drawdown": max(drawdowns)
            if drawdowns and all(n is not None for n in drawdowns)
            else None,
            "fill_attribution": attribution if trading else None,
        },
        "simulator": {
            "observations": len(simulator),
            "mean_distance": mean_or_unknown(distances),
            "uncertainty": [*uncertainties] if uncertainties else None,
            "mean_coverage": mean_or_unknown(coverages),
        },
        "research": {
            "proposals": len(research),
            "outcomes": outcomes if research else None,
            "total_cost": sum(costs) if costs and all(n is not None for n in costs) else None,
        },
    }
