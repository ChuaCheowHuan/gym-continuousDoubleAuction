"""Phase 7 command line: the trading system on the IBKR paper account (docs/phase7.md, the
runbook in docs/runbook.md).

    python -m cda_rsi.phase7 run --config system.json                     # paper account, live feed
    python -m cda_rsi.phase7 run --config system.json --replay data/rec   # dry run on a recording
    python -m cda_rsi.phase7 status --state-dir runs/p7
    python -m cda_rsi.phase7 kill --state-dir runs/p7 --reason "manual"
    python -m cda_rsi.phase7 reset-kill --state-dir runs/p7 --confirm
    python -m cda_rsi.phase7 drift-ref --out runs/p7/reference.json
    python -m cda_rsi.phase7 promote check --name b --checkpoint CK --module policy_0 \\
        --trained-utc 2026-12-01T00:00:00Z --reports runs/p6 --state-dir runs/p7
    python -m cda_rsi.phase7 retrain-plan --name b --out runs/retrain --feed binance:BTCUSDT \\
        --start-utc 2026-12-14T00:00:00Z
    python -m cda_rsi.phase7 gonogo --state-dir runs/p7 --out runs/p7/go_no_go.md

The config file (JSON):

    {"state_dir": "runs/p7", "feed": "binance:BTCUSDT", "capital": 10000,
     "instrument": {"map": {"real_tick": 0.01, "size_per_contract": 0.0001},
                    "baseline_qty": 0.001, "max_position": 0.01},
     "risk": {"max_position": 0.01, "max_daily_loss": 0.02},
     "service": {"decide_ms": 1000}, "monitor": {"drawdown_alert": 0.01},
     "reference": "runs/p7/reference.json",
     "broker": {"kind": "ibkr", "contract": {"secType": "CRYPTO", "symbol": "BTC",
                "exchange": "PAXOS", "currency": "USD"}, "port": 4002, "client_id": 7},
     "alert_command": ["notify-send", "cda-rsi"]}

The agent is the state directory's `active.json` (set by `promote`); `--baseline NAME` runs a
scripted baseline instead, for plumbing tests.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sys
from typing import Any, Dict, Iterable, Optional

from cda_rsi.live import registry
from cda_rsi.live.book import MarketEvent, parser_for
from cda_rsi.live.risk import RiskManager
from cda_rsi.system import gonogo, promotion
from cda_rsi.system.monitor import Monitor, command_sink, reference_from_sim, stderr_sink
from cda_rsi.system.service import Service

KILL_FILE = "KILL"
RISK_STATE = "risk.json"


def load_config(path: str) -> Dict[str, Any]:
    with open(path) as fh:
        cfg = json.load(fh)
    for k in ("state_dir", "feed", "capital", "instrument", "broker"):
        if k not in cfg:
            raise KeyError(f"config is missing {k!r}")
    return cfg


def make_strategy(cfg: Dict[str, Any], baseline: Optional[str] = None, act_fn=None):
    from cda_rsi.live.adapter import InstrumentMap, MirrorAdapter
    from cda_rsi.live.strategies import AgentStrategy, baselines, module_act_fn

    inst = cfg["instrument"]
    if baseline:
        for b in baselines(inst["map"]["real_tick"], inst["baseline_qty"], inst["max_position"]):
            if b.name == baseline:
                return b
        raise SystemExit(f"unknown baseline {baseline!r}")
    agent = promotion.active(cfg["state_dir"])
    if agent is None:
        raise SystemExit("no active agent: promote one first (or use --baseline)")
    if act_fn is None:
        if registry.module_hash(agent["checkpoint"], agent["module_id"]) != agent["sha256"]:
            raise SystemExit("the active agent's files changed since promotion: refusing")
        act_fn = module_act_fn(agent["checkpoint"], agent["module_id"], deterministic=True)
    adapter = MirrorAdapter(InstrumentMap(**inst["map"]), inst.get("env"))
    return AgentStrategy(agent["name"], adapter, act_fn, overlay=agent.get("overlay"))


def make_broker(cfg: Dict[str, Any], dry_run: bool):
    b = cfg["broker"]
    if dry_run or b.get("kind") == "sim":
        from cda_rsi.live.shadow import FillModel
        from cda_rsi.system.simbroker import SimBroker

        f = cfg.get("fill", {})
        return SimBroker(
            float(cfg["capital"]),
            FillModel(
                True, f.get("latency_ms", 50.0), f.get("taker_fee", 0.001), f.get("maker_fee", 0.0)
            ),
        )
    if b.get("kind") != "ibkr":
        raise SystemExit(f"unknown broker kind {b.get('kind')!r}")
    from cda_rsi.live.ibkr import IBKRBroker  # pragma: no cover - needs IB Gateway

    return IBKRBroker(
        b["contract"],
        b.get("host", "127.0.0.1"),
        int(b.get("port", 4002)),
        int(b.get("client_id", 7)),
    )


def make_service(cfg: Dict[str, Any], strategy, broker, sinks=None) -> Service:
    sd = cfg["state_dir"]
    os.makedirs(sd, exist_ok=True)
    limits = cfg.get("risk")
    overlay = getattr(strategy, "overlay", None)
    if overlay is not None:
        # The agent's Phase 5c limits, as a backstop: the config's or φ's, whichever is tighter.
        from cda_rsi.execution.overlay import risk_limits, tighter
        from cda_rsi.live.adapter import InstrumentMap

        inst = InstrumentMap(**cfg["instrument"]["map"])
        limits = tighter(limits, risk_limits(overlay.phi, inst, float(cfg["capital"])))
    risk = RiskManager(limits, "enforce", os.path.join(sd, KILL_FILE), os.path.join(sd, RISK_STATE))
    ref = None
    if cfg.get("reference"):
        with open(cfg["reference"]) as fh:
            ref = json.load(fh)
    if sinks is None:
        sinks = [stderr_sink] + (
            [command_sink(cfg["alert_command"])] if cfg.get("alert_command") else []
        )
    monitor = Monitor(sd, float(cfg["capital"]), cfg.get("monitor"), ref, sinks)
    return Service(strategy, broker, risk, monitor, float(cfg["capital"]), sd, cfg.get("service"))


def replay(service: Service, broker, cfg: Dict[str, Any], root: str) -> None:
    from cda_rsi.live.sources import ReplaySource, parse_feed

    spec = parse_feed(cfg["feed"])
    events: Iterable[MarketEvent] = parser_for(spec.name).events(
        ReplaySource(root, spec.name).messages()
    )
    for ev in events:
        if hasattr(broker, "on_event"):
            broker.on_event(ev)  # a dry run: the simulated broker sees the same book
        service.on_event(ev)


async def live(
    service: Service, cfg: Dict[str, Any], stop: asyncio.Event
) -> None:  # pragma: no cover
    from cda_rsi.live.sources import WebSocketSource, parse_feed

    spec = parse_feed(cfg["feed"])
    parser = parser_for(spec.name)
    src = WebSocketSource(spec)
    async for msg in src.stream():
        for ev in parser.parse(msg):
            service.on_event(ev)
        if stop.is_set():
            src.stop()
            break


def _candidate(args) -> Dict[str, Any]:
    cand = {
        "name": args.name,
        "checkpoint": os.path.abspath(args.checkpoint),
        "module_id": args.module,
        "sha256": args.sha256 or registry.module_hash(args.checkpoint, args.module),
        "trained_utc": args.trained_utc,
    }
    if getattr(args, "overlay", None):
        from cda_rsi.execution.overlay import validate

        with open(args.overlay) as fh:
            cand["overlay"] = validate(json.load(fh))
    return cand


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="cda_rsi.phase7", description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--config", required=True)
    r.add_argument("--replay", help="a recording directory: a dry run with a simulated broker")
    r.add_argument("--baseline", help="run a scripted baseline instead of the active agent")
    s = sub.add_parser("status")
    s.add_argument("--state-dir", required=True)
    k = sub.add_parser("kill")
    k.add_argument("--state-dir", required=True)
    k.add_argument("--reason", default="manual")
    rk = sub.add_parser("reset-kill")
    rk.add_argument("--state-dir", required=True)
    rk.add_argument("--confirm", action="store_true")
    d = sub.add_parser("drift-ref")
    d.add_argument("--out", required=True)
    d.add_argument("--steps", type=int, default=2000)
    d.add_argument("--seed", type=int, default=0)
    d.add_argument("--env", default="{}", help="gym-CDA env config overrides as JSON")
    pr = sub.add_parser("promote")
    pr.add_argument("action", choices=["check", "apply", "bootstrap"])
    pr.add_argument("--name", required=True)
    pr.add_argument("--checkpoint", required=True)
    pr.add_argument("--module", default="policy_0")
    pr.add_argument("--sha256", help="skip hashing (tests)")
    pr.add_argument("--trained-utc", required=True)
    pr.add_argument("--reports", default="runs/p6")
    pr.add_argument("--registry", default=registry.DEFAULT_DIR)
    pr.add_argument("--state-dir", default="runs/p7")
    pr.add_argument("--approved-by", default="")
    pr.add_argument(
        "--overlay",
        help="the agent's Phase 5c φ (JSON); its windows must have run it with this φ",
    )
    rp = sub.add_parser("retrain-plan")
    rp.add_argument("--name", required=True)
    rp.add_argument("--out", required=True)
    rp.add_argument("--feed", required=True)
    rp.add_argument("--start-utc", required=True)
    g = sub.add_parser("gonogo")
    g.add_argument("--state-dir", required=True)
    g.add_argument("--out")
    args = p.parse_args(argv)

    if args.cmd == "status":
        path = os.path.join(args.state_dir, "status.json")
        if not os.path.exists(path):
            print("no status yet")
            return 1
        with open(path) as fh:
            st = json.load(fh)
        kill = os.path.exists(os.path.join(args.state_dir, KILL_FILE))
        m = st["monitor"]
        print(
            f"strategy {st['strategy']} on {st['account']}: running={st['running']} "
            f"connected={st['connected']} killed={st['killed'] or kill} {st['kill_reason']}"
        )
        print(
            f"nav {m['nav']:.2f} ({m['return']:+.4%}), position {m['position']}, "
            f"drawdown {m['drawdown']:.4%}, fills {m['fills']}, alerts {m['alerts']}"
        )
        print(f"counts {st['counts']}; risk hits {m['risk_hits']}")
        return 0
    if args.cmd == "kill":
        os.makedirs(args.state_dir, exist_ok=True)
        with open(os.path.join(args.state_dir, KILL_FILE), "w") as fh:
            fh.write(args.reason + "\n")
        print("kill file written: the service cancels everything at its next decision")
        return 0
    if args.cmd == "reset-kill":
        if not args.confirm:
            print("pass --confirm after reading the runbook's restart checklist")
            return 2
        kf = os.path.join(args.state_dir, KILL_FILE)
        if os.path.exists(kf):
            os.remove(kf)
        RiskManager({}, "enforce", None, os.path.join(args.state_dir, RISK_STATE)).reset_kill()
        print("kill switch reset; restart the service")
        return 0
    if args.cmd == "drift-ref":
        ref = reference_from_sim(json.loads(args.env), args.steps, args.seed)
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        with open(args.out, "w") as fh:
            json.dump(ref, fh)
        print(f"wrote {args.out}: {ref['n']} observations of {len(ref['mean'])} features")
        return 0
    if args.cmd == "promote":
        cand = _candidate(args)
        if args.action == "check":
            dec = promotion.decide(cand, args.state_dir, args.reports, args.registry)
            print(json.dumps(dec, indent=2))
            return 0 if dec["promote"] else 3
        try:
            if args.action == "bootstrap":
                rec = promotion.bootstrap(
                    cand, args.state_dir, args.approved_by, args.reports, args.registry
                )
            else:
                dec = promotion.decide(cand, args.state_dir, args.reports, args.registry)
                rec = promotion.promote(dec, args.state_dir, args.approved_by)
        except PermissionError as e:
            print(f"refused: {e}", file=sys.stderr)
            return 3
        print(f"active agent is now {rec['name']} ({rec['sha256'][:12]}); restart the service")
        return 0
    if args.cmd == "retrain-plan":
        print("\n".join(promotion.retrain_plan(args.name, args.out, args.feed, args.start_utc)))
        return 0
    if args.cmd == "gonogo":
        text = gonogo.render(args.state_dir)
        if args.out:
            with open(args.out, "w") as fh:
                fh.write(text)
        print(text)
        return 0

    cfg = load_config(args.config)
    strategy = make_strategy(cfg, args.baseline)
    broker = make_broker(cfg, bool(args.replay))
    service = make_service(cfg, strategy, broker)
    service.start()
    try:
        if args.replay:
            replay(service, broker, cfg, args.replay)
        else:  # pragma: no cover - needs the exchange and IB Gateway
            stop = asyncio.Event()
            loop = asyncio.new_event_loop()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.add_signal_handler(sig, stop.set)
            loop.run_until_complete(live(service, cfg, stop))
    finally:
        service.stop("end of run")
    print(json.dumps(service.status()["monitor"], indent=2, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
