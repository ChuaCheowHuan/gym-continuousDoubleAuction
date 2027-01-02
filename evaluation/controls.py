"""Synthetic control decisions and independent paired-market diagnostics."""

import math
from types import MappingProxyType

from evaluation import economic
from research import schema


# Only these scalar values cross the policy boundary. The reference path is evaluator-only.
PUBLIC_FIELDS = ("time", "best_bid", "best_ask", "position", "cash", "time_remaining")


def policy_observation(observation):
    if not isinstance(observation, dict):
        raise ValueError("observation must be an object")
    public = {}
    for field in PUBLIC_FIELDS:
        value = observation.get(field)
        if value is not None and (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("invalid public observation")
        public[field] = value
    return MappingProxyType(public)


def control_action(kind, observation, *, size, draw, frozen):
    """Return a single fixture control action; no market or model is executed here."""
    public = policy_observation(observation)
    if kind == "flat":
        return {"action": "hold"}
    if kind == "frozen":
        if not callable(frozen):
            raise ValueError("frozen policy required")
        result = frozen(public)
        if not isinstance(result, dict) or set(result) - {"action", "price", "size"}:
            raise ValueError("invalid frozen action")
        if result.get("action") not in ("hold", "buy", "sell"):
            raise ValueError("invalid frozen action")
        if result["action"] == "hold":
            if set(result) != {"action"}:
                raise ValueError("invalid hold action")
        else:
            _positive(result.get("price"), "price")
            _positive(result.get("size"), "size")
        return dict(result)
    if kind not in ("quoting", "random"):
        raise ValueError("unknown control")
    _positive(size, "size")
    if kind == "quoting":
        bid, ask = public["best_bid"], public["best_ask"]
        if bid is None or ask is None:
            return {"action": "hold"}
        _positive(bid, "bid")
        _positive(ask, "ask")
        if bid > ask:
            raise ValueError("crossed book")
        return {"action": "quote", "bid": bid, "ask": ask, "size": size}
    if type(draw) is not int or draw not in (0, 1):
        raise ValueError("binary draw required")
    side = "buy" if draw == 0 else "sell"
    price = public["best_bid" if side == "buy" else "best_ask"]
    if price is None:
        return {"action": "hold"}
    _positive(price, "price")
    return {"action": side, "price": price, "size": size}


def _positive(value, name):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"invalid {name}")
    return value


def matched_attribution(active, control, reference, *, withdrawal_index, exogenous, tolerance):
    """Compare observed paired paths on matching outside streams; never return the reference path."""
    if exogenous is not True:
        raise ValueError("reference settlement requires exogenous flow")
    for path in (active, control):
        if (
            not isinstance(path, dict)
            or not isinstance(path.get("stream_id"), str)
            or not path["stream_id"]
        ):
            raise ValueError("outside stream required")
    if (
        active["stream_id"] != control["stream_id"]
        or active.get("scenario_id") != control.get("scenario_id")
        or not active.get("scenario_id")
    ):
        raise ValueError("unmatched scenarios")
    if active.get("reference_id") != control.get("reference_id") or not active.get("reference_id"):
        raise ValueError("unmatched references")
    left, right = active.get("prices"), control.get("prices")
    if not isinstance(left, list) or not isinstance(right, list) or not isinstance(reference, list):
        raise ValueError("price paths required")
    if len(left) < 2 or len(left) != len(right) or len(left) != len(reference):
        raise ValueError("incompatible price paths")
    if type(withdrawal_index) is not int or not 0 < withdrawal_index < len(left) - 1:
        raise ValueError("withdrawal must have before and after observations")
    for value in (*left, *right, *reference):
        _positive(value, "path price")
    if left[0] != right[0]:
        raise ValueError("unmatched opening price")
    if (
        isinstance(tolerance, bool)
        or not isinstance(tolerance, (int, float))
        or not math.isfinite(tolerance)
        or tolerance < 0
    ):
        raise ValueError("invalid tolerance")
    reference_move = reference[-1] - reference[0]
    control_move = right[-1] - right[0]
    supported = abs(reference_move) > tolerance and all(
        abs((right[i] - right[0]) - (reference[i] - reference[0])) <= tolerance
        for i in range(len(right))
    )
    deviations = [a - b for a, b in zip(left, right, strict=True)]
    pre, post = deviations[withdrawal_index], deviations[-1]
    return {
        "reference_id": active["reference_id"],
        "stream_id": active["stream_id"],
        "reference_move": reference_move,
        "control_move": control_move,
        "control_minus_reference_move": control_move - reference_move,
        "trend": "common_external" if supported else "unexplained",
        "candidate_increment": deviations[-1] - deviations[0],
        "active_reference_deviation": left[-1] - reference[-1],
        "control_reference_deviation": right[-1] - reference[-1],
        "deviation_at_withdrawal": pre,
        "deviation_after_withdrawal": post,
        "reversal_toward_control": abs(post) < abs(pre),
    }


def closed_assessment(episodes, *, low, high, share_limit):
    """Apply the closed-market development alarm and return an ineligible evidence state."""
    if not isinstance(episodes, list) or not episodes:
        raise ValueError("episodes required")
    metrics = [economic.evaluate(episode) for episode in episodes]
    ratios = []
    for episode, metric in zip(episodes, metrics, strict=True):
        points = episode["points"]
        marks = []
        for point, name in ((points[0], "opening_price"), (points[-1], "closing_price")):
            stated = episode.get(name)
            mark = economic._mid(economic._book(point))
            if (
                stated is not None
                and mark is not None
                and not math.isclose(stated, mark, rel_tol=1e-9, abs_tol=1e-9)
            ):
                raise ValueError(f"{name} disagrees with observed book")
            marks.append(mark if stated is not None else None)
        ratio = marks[1] / marks[0] if all(mark is not None for mark in marks) else None
        metric["final_over_opening"] = ratio
        ratios.append(ratio)
    warning = economic.price_diagnostics(ratios, low=low, high=high, share_limit=share_limit)
    return {
        "episodes": metrics,
        "price_warning": warning,
        "eligible": False,
        "decision": "hold" if warning["hold_for_review"] else "inconclusive",
        "qualification": "rejected" if warning["hold_for_review"] else "inconclusive",
    }


def evidence_separation(
    comparison,
    *,
    trading_return,
    independent,
    expected_digests,
    development_split_ids,
    development_stream_ids,
    distance,
    fidelity_limit,
    coverage,
    minimum_coverage,
):
    """Record independent synthetic trading and fidelity evidence without granting qualification."""
    schema.validate(comparison)
    if comparison.get("kind") != "comparison" or not comparison["synthetic"]:
        raise ValueError("synthetic comparison required")
    if comparison["purpose"] != "development" or type(independent) is not bool:
        raise ValueError("development evidence and independence declaration required")
    for allowed in (development_split_ids, development_stream_ids):
        if (
            not isinstance(allowed, (set, frozenset, list, tuple))
            or not allowed
            or any(not isinstance(item, str) or not item for item in allowed)
        ):
            raise ValueError("development allowlists required")
    if comparison["split_id"] not in development_split_ids or any(
        stream["sealed"] or stream["id"] not in development_stream_ids
        for stream in comparison["streams"]
    ):
        raise ValueError("protected or unknown development stream")
    digests = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    if not isinstance(expected_digests, dict) or expected_digests != digests:
        raise ValueError("missing or mismatched component digests")
    _positive(fidelity_limit, "fidelity limit")
    for name, value in (("coverage", coverage), ("minimum coverage", minimum_coverage)):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or not 0 <= value <= 1
        ):
            raise ValueError(f"invalid {name}")
    if minimum_coverage == 0:
        raise ValueError("minimum coverage must be positive")
    if distance is not None and (
        isinstance(distance, bool)
        or not isinstance(distance, (int, float))
        or not math.isfinite(distance)
        or distance < 0
    ):
        raise ValueError("invalid distance")
    if trading_return is not None and (
        isinstance(trading_return, bool)
        or not isinstance(trading_return, (int, float))
        or not math.isfinite(trading_return)
    ):
        raise ValueError("invalid return")
    fidelity = (
        "inconclusive"
        if not independent or distance is None or coverage < minimum_coverage
        else ("pass" if distance <= fidelity_limit else "fail")
    )
    return {
        "comparison_id": comparison["id"],
        "independent": independent,
        "fidelity_limit": fidelity_limit,
        "minimum_coverage": minimum_coverage,
        "split_id": comparison["split_id"],
        "streams": [stream["id"] for stream in comparison["streams"]],
        "component_digests": {
            name: comparison["components"][name]["digest"]
            for name in ("policy", "simulator", "controller")
        },
        "simulator": {"distance": distance, "coverage": coverage, "fixture_fidelity": fidelity},
        "trading": {"after_cost_return": trading_return, "qualification": "inconclusive"},
        "eligible": False,
    }


def reference_settlement(
    *,
    exogenous,
    normalized_cash,
    position,
    reference_price,
    starting_equity,
    net_deposits,
    midpoint_return,
):
    """Compute evaluator-only reference-mark diagnostic; it is not an executable exit."""
    if exogenous is not True:
        raise ValueError("reference settlement requires exogenous flow")
    _positive(reference_price, "reference price")
    _positive(starting_equity, "starting equity")
    for value in (normalized_cash, position, net_deposits):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
        ):
            raise ValueError("settlement inputs required")
    if midpoint_return is not None and (
        isinstance(midpoint_return, bool)
        or not isinstance(midpoint_return, (int, float))
        or not math.isfinite(midpoint_return)
    ):
        raise ValueError("invalid midpoint return")
    result = (
        normalized_cash + position * reference_price - starting_equity - net_deposits
    ) / starting_equity
    return {
        "reference_return": result,
        "midpoint_minus_reference": None if midpoint_return is None else midpoint_return - result,
    }


def evidence_record(comparison, result, *, development_split_ids, development_stream_ids):
    """Wrap one scoped synthetic result as an immutable schema evaluation event."""
    schema.validate(comparison)
    if (
        not isinstance(result, dict)
        or not isinstance(result.get("simulator"), dict)
        or not isinstance(result.get("trading"), dict)
    ):
        raise ValueError("invalid evidence result")
    validated = evidence_separation(
        comparison,
        trading_return=result["trading"].get("after_cost_return"),
        independent=result.get("independent"),
        expected_digests=result.get("component_digests"),
        development_split_ids=development_split_ids,
        development_stream_ids=development_stream_ids,
        distance=result["simulator"].get("distance"),
        fidelity_limit=result.get("fidelity_limit"),
        coverage=result["simulator"].get("coverage"),
        minimum_coverage=result.get("minimum_coverage"),
    )
    if result != validated:
        raise ValueError("evidence result is not the validated diagnostic")
    expected = {
        name: comparison["components"][name]["digest"]
        for name in ("policy", "simulator", "controller")
    }
    if (
        not comparison["synthetic"]
        or comparison["purpose"] != "development"
        or any(stream["sealed"] for stream in comparison["streams"])
        or result.get("comparison_id") != comparison["id"]
        or result.get("component_digests") != expected
        or result.get("split_id") != comparison["split_id"]
        or result.get("streams") != [stream["id"] for stream in comparison["streams"]]
        or result.get("eligible") is not False
    ):
        raise ValueError("evidence does not match development comparison")
    event = {
        "version": schema.VERSION,
        "kind": "evaluation",
        "id": "fixture-evidence:" + comparison["id"],
        "synthetic": True,
        "snapshot_id": comparison["checkpoint_id"],
        "evaluator_digest": comparison["evaluator_digest"],
        "benchmark_version": comparison["components"]["benchmark"]["id"]
        if comparison["components"]["benchmark"]
        else None,
        "scenario": comparison["purpose"],
        "opponent": None,
        "seat": None,
        "episode_id": comparison["episode_id"],
        "outcomes": result,
        "costs": None,
        "intervals": None,
        "flags": ["synthetic", "ineligible"],
        "verdict": None,
        "evidence_ids": [comparison["id"]],
        "comparison_binding": {
            "id": comparison["id"],
            "digest": schema.comparison_digest(comparison),
        },
    }
    schema.validate(event)
    return event
