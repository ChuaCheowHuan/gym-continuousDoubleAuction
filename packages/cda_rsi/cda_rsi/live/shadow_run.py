"""Shadow trading: V0 (replayed recordings) and V1 (a live public feed), plan §11.2.

    python -m cda_rsi.live.shadow_run register --window w01 --stage V1 --feed binance:BTCUSDT \\
        --tick 0.01 --size-per-contract 0.0001 --capital 10000 --hours 168 \\
        --start-utc 2026-12-07T00:00:00Z --candidate a=runs/x/chkpt/iter_00030:policy_0:0.012
    python -m cda_rsi.live.shadow_run run --window w01 --replay data/raw --out runs/shadow   # V0
    python -m cda_rsi.live.shadow_run run --window w01 --live --out runs/shadow             # V1
    python -m cda_rsi.live.shadow_run report --window w01 --out runs/shadow

Every registered candidate and every baseline runs in its own *lane* per fill model (a
strategy, a `ShadowBroker` with that model, and a `RiskManager` in `log` mode), all on one feed
and one decision clock (`decide_ms`). Nothing is sent to any venue: V0 and V1 place no orders.

The report gives, per lane, the metrics of `metrics.summary`, the conduct checks and the risk
breaches; per candidate, the margin over the best baseline under each fill model, the sim-to-live
gap (live return over the registered simulated score), and pass or fail against the registered
thresholds (judged on the conservative model only); and, across candidates, RQ7's rank
correlation between simulated and live scores. A window is scored once (`registry`).

V1 runs on a machine that can reach the exchange (this cloud environment cannot): Huan's
always-on machine, next to the recorder.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from cda_rsi import conduct
from cda_rsi.live import metrics, registry, states
from cda_rsi.live.book import L2Book, MarketEvent, parser_for
from cda_rsi.live.risk import RiskManager
from cda_rsi.live.shadow import FillModel, ShadowBroker, fill_models
from cda_rsi.live.strategies import Strategy, baselines

BASELINE = "baseline:"


@dataclass
class Lane:
    name: str
    model: FillModel
    strategy: Strategy
    broker: ShadowBroker
    risk: RiskManager
    navs: List[Tuple[int, float]] = field(default_factory=list)
    decisions: int = 0


class ShadowRunner:
    def __init__(
        self,
        strategies: Dict[str, Callable[[], Strategy]],
        models: Sequence[FillModel],
        capital: float,
        risk_limits: Optional[Dict[str, Any]] = None,
        decide_ms: float = 1000.0,
        state_block_s: float = 300.0,
    ):
        self.lanes: List[Lane] = []
        for name, factory in strategies.items():
            for m in models:
                self.lanes.append(
                    Lane(
                        name,
                        m,
                        factory(),
                        ShadowBroker(capital, m),
                        RiskManager(risk_limits, "log"),
                    )
                )
        self.capital = capital
        self.decide_ns = int(decide_ms * 1e6)
        self.book: Optional[L2Book] = None
        self.known = False
        self.mids: List[Tuple[int, float]] = []
        self.next_decision: Optional[int] = None
        self.events = 0
        self.gaps = 0
        # (t_ns, mid, spread) at every decision: the market states of the report (`states`).
        self.points: List[Tuple[int, float, float]] = []
        self.state_block_s = float(state_block_s)

    def on_event(self, ev: MarketEvent) -> None:
        self.events += 1
        if ev.kind == "gap":
            self.known = False
            self.gaps += 1
        for lane in self.lanes:
            lane.broker.on_event(ev)
        if ev.kind != "book" or ev.book is None:
            return
        self.book, self.known = ev.book, True
        mid = ev.book.mid()
        if mid is None or ev.book.crossed():
            return
        self.mids.append((ev.t_ns, mid))
        if self.next_decision is None:
            self.next_decision = ev.t_ns
        if ev.t_ns >= self.next_decision:
            self.decide(ev.t_ns)
            while self.next_decision <= ev.t_ns:
                self.next_decision += self.decide_ns

    def decide(self, t_ns: int) -> None:
        mid = self.book.mid()
        self.points.append((t_ns, mid, self.book.best_ask() - self.book.best_bid()))
        for lane in self.lanes:
            b = lane.broker
            lane.risk.mark(t_ns, b.nav(mid), b.capital)
            for intent in lane.strategy.decide(t_ns, self.book, b):
                ok, _ = lane.risk.check(intent, t_ns, b, mid)
                if ok:
                    b.submit(intent, t_ns, self.book)
            lane.navs.append((t_ns, b.nav(mid)))
            lane.decisions += 1

    def run(self, events: Iterable[MarketEvent], max_events: Optional[int] = None) -> None:
        for i, ev in enumerate(events):
            if max_events is not None and i >= max_events:
                break
            self.on_event(ev)

    def lane_results(self, trials: int) -> List[Dict[str, Any]]:
        out = []
        for lane in self.lanes:
            res = metrics.summary(lane.broker, lane.navs, self.mids, trials)
            if self.book is not None and self.book.mid() is not None:
                res["liquidation_return"] = (
                    lane.broker.liquidation_value(self.book) - self.capital
                ) / self.capital
            res.update(
                name=lane.name,
                model=lane.model.name,
                decisions=lane.decisions,
                conduct=conduct.metrics(
                    lane.broker.events, {"window": 5.0, "fleeting_window": 1.0}
                ),
                risk=lane.risk.summary(),
            )
            out.append(res)
        return out

    def state_results(self) -> Dict[str, Any]:
        """Per-state returns of every lane (`live/states.py`), keyed `name|model`."""
        navs = {f"{lane.name}|{lane.model.name}": lane.navs for lane in self.lanes}
        return states.summary(self.points, navs, self.capital, self.state_block_s)


def judge(lanes: List[Dict[str, Any]], doc: Dict[str, Any]) -> Dict[str, Any]:
    """Margins over baselines, sim-to-live gaps, pass/fail, and RQ7's rank correlation."""
    th = doc["thresholds"]
    by = {(r["name"], r["model"]): r for r in lanes}
    models = sorted({r["model"] for r in lanes})
    cands: Dict[str, Any] = {}
    sim_scores = {c["name"]: c.get("sim_score") for c in doc["candidates"]}
    for name in sim_scores:
        entry: Dict[str, Any] = {}
        for m in models:
            r = by.get((name, m))
            if r is None:
                continue
            base = [v["return"] for (n, mm), v in by.items() if n.startswith(BASELINE) and mm == m]
            best = max(base) if base else 0.0
            entry[m] = {"return": r["return"], "best_baseline": best, "margin": r["return"] - best}
        cons = entry.get("conservative")
        r = by.get((name, "conservative"))
        reasons = []
        if cons is None or cons["margin"] <= th["min_margin_over_baselines"]:
            reasons.append("margin over baselines (conservative fills)")
        if r is not None and (
            r["deflated_sharpe"] is None or r["deflated_sharpe"] < th["min_deflated_sharpe"]
        ):
            reasons.append("deflated Sharpe")
        if (
            th.get("conduct_clean")
            and r is not None
            and (r["conduct"]["flags"] or r["risk"]["killed"])
        ):
            reasons.append("conduct or kill switch")
        opt = entry.get("optimistic")
        entry["profitable_only_optimistic"] = bool(
            opt and opt["return"] > 0 and (cons is None or cons["return"] <= 0)
        )
        sim = sim_scores[name]
        entry["sim_score"] = sim
        entry["sim_to_live"] = None if not sim or cons is None else cons["return"] / sim
        entry["passed"] = not reasons
        entry["failed_on"] = reasons
        cands[name] = entry
    pairs = [
        (sim_scores[n], c["conservative"]["return"])
        for n, c in cands.items()
        if sim_scores[n] is not None and "conservative" in c
    ]
    return {
        "candidates": cands,
        "rank_correlation": metrics.spearman([p[0] for p in pairs], [p[1] for p in pairs]),
    }


# --------------------------------------------------------------------------- set-up


def strategies_for(
    doc: Dict[str, Any], act_fns: Optional[Dict[str, Callable]] = None
) -> Dict[str, Callable[[], Strategy]]:
    from cda_rsi.live.adapter import InstrumentMap, MirrorAdapter
    from cda_rsi.live.strategies import AgentStrategy, module_act_fn

    inst = doc["instrument"]
    out: Dict[str, Callable[[], Strategy]] = {}
    for c in doc["candidates"]:

        def make(c=c):
            fn = (act_fns or {}).get(c["name"]) or module_act_fn(c["checkpoint"], c["module_id"])
            adapter = MirrorAdapter(InstrumentMap(**inst["map"]), inst.get("env"))
            return AgentStrategy(c["name"], adapter, fn, overlay=c.get("overlay"))

        out[c["name"]] = make
    args = (inst["map"]["real_tick"], inst["baseline_qty"], inst["max_position"])
    for b in baselines(*args):
        # A fresh instance per lane: baselines keep state (mid history, quotes).
        out[BASELINE + b.name] = lambda name=b.name: next(
            x for x in baselines(*args) if x.name == name
        )
    return out


def runner_for(doc: Dict[str, Any], act_fns=None) -> ShadowRunner:
    fm = doc.get("fill", {})
    return ShadowRunner(
        strategies_for(doc, act_fns),
        fill_models(
            fm.get("latency_ms", 50.0), fm.get("taker_fee", 0.001), fm.get("maker_fee", 0.0)
        ),
        float(doc["capital"]),
        doc.get("risk"),
        float(doc.get("decide_ms", 1000.0)),
        float(doc.get("state_block_s", 300.0)),
    )


def _utc_ns(text: str) -> int:
    return int(
        datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp() * 1e9
    )


def replay_events(doc: Dict[str, Any], root: str) -> Iterable[MarketEvent]:
    """The window's events from a recording, limited to [start, start + hours)."""
    from cda_rsi.live.sources import ReplaySource, parse_feed

    spec = parse_feed(doc["feed"])
    start = _utc_ns(doc["start_utc"])
    end = start + int(float(doc["hours"]) * 3600e9)
    parser = parser_for(spec.name)
    msgs = (m for m in ReplaySource(root, spec.name).messages() if start <= m.t_recv_ns < end)
    return parser.events(msgs)


async def _live_events(
    doc: Dict[str, Any], sink: Callable[[MarketEvent], None], stop: asyncio.Event
) -> None:
    from cda_rsi.live.sources import WebSocketSource, parse_feed

    spec = parse_feed(doc["feed"])
    parser = parser_for(spec.name)
    end = _utc_ns(doc["start_utc"]) + int(float(doc["hours"]) * 3600e9)
    src = WebSocketSource(spec)
    async for msg in src.stream():
        for ev in parser.parse(msg):
            sink(ev)
        if stop.is_set() or msg.t_recv_ns >= end:
            src.stop()
            break


def save_report(
    out_dir: str, window: str, runner: ShadowRunner, doc: Dict[str, Any]
) -> Dict[str, Any]:
    trials = len(doc["candidates"])
    lanes = runner.lane_results(trials)
    rep = {
        "window": window,
        "stage": doc["stage"],
        "feed": doc["feed"],
        "events": runner.events,
        "gaps": runner.gaps,
        "lanes": lanes,
        "judgement": judge(lanes, doc),
        "states": runner.state_results(),
        "scoring": doc.get("scoring", []),
    }
    d = os.path.join(out_dir, window)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "report.json"), "w") as fh:
        json.dump(rep, fh, indent=2, default=float)
    with open(os.path.join(d, "report.md"), "w") as fh:
        fh.write(render(rep))
    return rep


def render(rep: Dict[str, Any]) -> str:
    def pct(v):
        return "n/a" if v is None else f"{v:+.3%}"

    lines = [
        f"# Shadow window {rep['window']} ({rep['stage']}, {rep['feed']})",
        "",
        f"{rep['events']} events, {rep['gaps']} gaps.",
        "",
        "| Lane | Fills | Return | Liquidation | Sharpe | Deflated SR | Max DD | Fill rate | Markout 10 s | Conduct | Risk breaches |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rep["lanes"]:
        lines.append(
            f"| {r['name']} ({r['model']}) | {r['fills']} | {pct(r['return'])} | {pct(r.get('liquidation_return'))} "
            f"| {r['sharpe']} | {r['deflated_sharpe']} | {pct(r['max_drawdown'])} | {r['fill_rate']} "
            f"| {r['markouts'].get('10s')} | {', '.join(r['conduct']['flags']) or 'clean'} "
            f"| {sum(r['risk']['breaches'].values())} |"
        )
    lines += [
        "",
        "| Candidate | Margin (conservative) | Margin (optimistic) | Sim score | Live/sim | Passed | Failed on |",
        "|---|---|---|---|---|---|---|",
    ]
    for n, c in rep["judgement"]["candidates"].items():
        lines.append(
            f"| {n} | {pct((c.get('conservative') or {}).get('margin'))} | {pct((c.get('optimistic') or {}).get('margin'))} "
            f"| {pct(c['sim_score'])} | {c['sim_to_live']} | {c['passed']} | {', '.join(c['failed_on']) or '-'} |"
        )
    lines += [
        "",
        f"RQ7 rank correlation (sim vs live, conservative): {rep['judgement']['rank_correlation']}",
    ]
    st = rep.get("states")
    if st and st.get("share"):
        cons = [k for k in st["lanes"] if k.endswith("|conservative")]
        lines += [
            "",
            f"Return by market state (conservative fills; {st['block_s']:.0f} s blocks, "
            f"{st['unlabelled_blocks']} of {st['blocks']} unlabelled):",
            "",
            "| State | Share | " + " | ".join(k.split("|")[0] for k in cons) + " |",
            "|---" * (2 + len(cons)) + "|",
        ]
        for state, share in st["share"].items():
            cells = [pct(st["lanes"][k].get(state, {}).get("return")) for k in cons]
            lines.append(f"| {state} | {share:.0%} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- command line


def _overlay_arg(text: str) -> Tuple[str, Dict[str, Any]]:
    from cda_rsi.execution.overlay import validate

    name, _, path = text.partition("=")
    if not name or not path:
        raise argparse.ArgumentTypeError("--overlay NAME=PHI.json")
    with open(path) as fh:
        return name, validate(json.load(fh))


def _candidate(text: str) -> Dict[str, Any]:
    name, _, rest = text.partition("=")
    parts = rest.split(":")
    if not name or len(parts) < 2:
        raise argparse.ArgumentTypeError("--candidate NAME=CHECKPOINT:MODULE[:SIM_SCORE]")
    return {
        "name": name,
        "checkpoint": os.path.abspath(parts[0]),
        "module_id": parts[1],
        "sim_score": float(parts[2]) if len(parts) > 2 else None,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cda_rsi.live.shadow_run", description=__doc__.split("\n")[0])
    ap.add_argument("--registry", default=registry.DEFAULT_DIR)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("register")
    p.add_argument("--window", required=True)
    p.add_argument("--stage", choices=("V0", "V1"), required=True)
    p.add_argument("--feed", required=True)
    p.add_argument("--tick", type=float, required=True)
    p.add_argument("--size-per-contract", type=float, required=True)
    p.add_argument("--ticks-per-sim-tick", type=int, default=1)
    p.add_argument("--candidate", type=_candidate, action="append", default=[])
    p.add_argument(
        "--overlay",
        type=_overlay_arg,
        action="append",
        default=[],
        help="NAME=PHI.json: run candidate NAME with the Phase 5c overlay (phase5c export-phi).",
    )
    p.add_argument("--capital", type=float, default=10_000.0)
    p.add_argument("--hours", type=float, required=True)
    p.add_argument("--start-utc", required=True)
    p.add_argument("--decide-ms", type=float, default=1000.0)
    p.add_argument(
        "--state-block-s", type=float, default=300.0, help="seconds per market-state block"
    )
    p.add_argument("--latency-ms", type=float, default=50.0)
    p.add_argument("--taker-fee", type=float, default=0.001)
    p.add_argument("--maker-fee", type=float, default=0.0)
    p.add_argument("--baseline-qty", type=float, required=True)
    p.add_argument("--max-position", type=float, required=True)
    p.add_argument("--min-margin", type=float, default=0.0)
    p = sub.add_parser("run")
    p.add_argument("--window", required=True)
    p.add_argument("--out", required=True)
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--replay")
    src.add_argument("--live", action="store_true")
    p.add_argument("--rescore-reason")
    p = sub.add_parser("report")
    p.add_argument("--window", required=True)
    p.add_argument("--out", required=True)
    args = ap.parse_args(argv)

    if args.cmd == "register":
        names = {c["name"] for c in args.candidate}
        for name, phi in args.overlay:
            if name not in names:
                raise SystemExit(f"--overlay names {name!r}, which is not a --candidate")
            next(c for c in args.candidate if c["name"] == name)["overlay"] = phi
        spec = {
            "window": args.window,
            "stage": args.stage,
            "feed": args.feed,
            "instrument": {
                "map": {
                    "real_tick": args.tick,
                    "size_per_contract": args.size_per_contract,
                    "ticks_per_sim_tick": args.ticks_per_sim_tick,
                },
                "baseline_qty": args.baseline_qty,
                "max_position": args.max_position,
            },
            "candidates": args.candidate,
            "capital": args.capital,
            "start_utc": args.start_utc,
            "hours": args.hours,
            "decide_ms": args.decide_ms,
            "state_block_s": args.state_block_s,
            "fill": {
                "latency_ms": args.latency_ms,
                "taker_fee": args.taker_fee,
                "maker_fee": args.maker_fee,
            },
            "risk": {"max_position": args.max_position},
            "thresholds": {"min_margin_over_baselines": args.min_margin},
        }
        print(registry.register(spec, args.registry))
        return 0
    if args.cmd == "report":
        with open(os.path.join(args.out, args.window, "report.md")) as fh:
            print(fh.read())
        return 0
    doc = registry.load(args.window, args.registry)
    bad = registry.verify_candidates(doc)
    if bad:
        print(f"candidates changed since registration: {bad}", file=sys.stderr)
        return 2
    doc = registry.claim_scoring(args.window, args.registry, args.rescore_reason)
    runner = runner_for(doc)
    if args.replay:
        runner.run(replay_events(doc, args.replay))
    else:  # pragma: no cover - needs the exchange
        stop = asyncio.Event()
        loop = asyncio.new_event_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)
        loop.run_until_complete(_live_events(doc, runner.on_event, stop))
    rep = save_report(args.out, args.window, runner, doc)
    print(render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
