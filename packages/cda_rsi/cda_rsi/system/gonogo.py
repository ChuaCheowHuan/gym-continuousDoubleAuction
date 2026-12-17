"""The go/no-go write-up: `go_no_go_template.md` filled from a run's state directory.

The measured parts come from the service's logs (`status.json`, `navs.jsonl`, `alerts.jsonl`,
`service.jsonl`) and the promotion record; the decision and the incident explanations are left
for a person. `auto_verdict` is NO-GO when any automatic check fails, so a person sees what
to explain before signing.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List

from cda_rsi.live import metrics

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "go_no_go_template.md")


def _jsonl(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    out = []
    with open(path) as fh:
        for line in fh:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except json.JSONDecodeError:
                    pass  # a line cut by a crash
    return out


def _utc(t: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(t))


def _f(v, spec=".4%"):
    return "-" if v is None else format(v, spec)


def facts(state_dir: str) -> Dict[str, Any]:
    status = {}
    sp = os.path.join(state_dir, "status.json")
    if os.path.exists(sp):
        with open(sp) as fh:
            status = json.load(fh)
    navs = _jsonl(os.path.join(state_dir, "navs.jsonl"))
    alerts = _jsonl(os.path.join(state_dir, "alerts.jsonl"))
    log = _jsonl(os.path.join(state_dir, "service.jsonl"))
    promos = _jsonl(os.path.join(state_dir, "promotions.jsonl"))
    active = {}
    ap = os.path.join(state_dir, "active.json")
    if os.path.exists(ap):
        with open(ap) as fh:
            active = json.load(fh)
    mon = status.get("monitor", {})
    counts = status.get("counts", {})
    series = [(r["t_ns"], r["nav"]) for r in navs]
    daily = metrics.daily_pnl(series)
    capital = (series[0][1] if series else None) or 1.0
    kills = [a for a in alerts if a["kind"] == "kill_switch"]
    crit = [a for a in alerts if a["level"] == "critical"]
    breaks = [a for a in alerts if a["kind"] == "position_break"]
    conduct_flags = (status.get("conduct") or {}).get("flags") or []
    reasons = []
    if kills:
        reasons.append(f"{len(kills)} kill-switch trip(s)")
    if breaks:
        reasons.append(f"{len(breaks)} position break(s)")
    if conduct_flags:
        reasons.append(f"conduct flags {conduct_flags}")
    if counts.get("unknown_cancelled"):
        reasons.append("orders unknown to the service were found at the broker")
    if not navs:
        reasons.append("no decisions logged")
    evidence = promos[-1]["decision"]["evidence"] if promos else []
    ev_lines = [
        "| Window | Stage | Start | Passed | Return (conservative) | Running agent |",
        "|---|---|---|---|---|---|",
    ]
    for r in evidence:
        ev_lines.append(
            f"| {r['window']} | {r['stage']} | {r['start_utc']} | {r['passed']} | "
            f"{_f(r.get('return'))} | {_f(r.get('running_return'))} |"
        )
    if not evidence:
        ev_lines = ["No promotion record: this agent was not promoted through the gate."]
    rets = [v / capital for v in daily.values()]
    mk = mon.get("markouts") or {}
    return {
        "strategy": status.get("strategy", "?"),
        "account": status.get("account") or "?",
        "generated_utc": _utc(time.time()),
        "agent": active.get("name", status.get("strategy", "?")),
        "sha256": active.get("sha256", "-"),
        "promoted_utc": active.get("promoted_utc", "-"),
        "approved_by": active.get("approved_by", "-"),
        "first_utc": _utc(navs[0]["t_ns"] / 1e9) if navs else "-",
        "last_utc": _utc(navs[-1]["t_ns"] / 1e9) if navs else "-",
        "days": len(daily),
        "decisions": len(navs),
        "evidence": "\n".join(ev_lines),
        "return": _f(mon.get("return")),
        "max_drawdown": _f(metrics.max_drawdown([v for _, v in series]) if series else None),
        "days_up": sum(v > 0 for v in daily.values()),
        "days_down": sum(v < 0 for v in daily.values()),
        "sharpe": _f(metrics.sharpe(rets), ".2f"),
        "fills": mon.get("fills", 0),
        "markouts": " / ".join(_f(mk.get(k), ".4g") for k in ("1s", "10s", "60s")),
        "position": mon.get("position", "-"),
        "kills": len(kills),
        "risk_hits": json.dumps(mon.get("risk_hits", {})),
        "broker_errors": counts.get("broker_errors", 0),
        "reconnects": counts.get("reconnects", 0),
        "unknown_cancelled": counts.get("unknown_cancelled", 0),
        "position_breaks": len(breaks),
        "conduct_flags": ", ".join(conduct_flags) or "none",
        "gaps": counts.get("gaps", 0),
        "drift": _f((mon.get("drift") or {}).get("share"), ".0%"),
        "critical_alerts": len(crit),
        "auto_verdict": "NO-GO" if reasons else "no automatic objection",
        "auto_reasons": ("(" + "; ".join(reasons) + ")") if reasons else "",
        "incidents": "\n".join(
            f"- {_utc(a['t'])} **{a['kind']}**: {a['message']}. Explanation: ______" for a in crit
        )
        or "None recorded.",
        "_log_lines": len(log),
    }


def render(state_dir: str, template: str = TEMPLATE) -> str:
    with open(template) as fh:
        text = fh.read()
    for k, v in facts(state_dir).items():
        text = text.replace("{{" + k + "}}", str(v))
    return text
