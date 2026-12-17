"""The retraining and promotion gate (plan §11.7).

The research loop keeps producing agents in simulation. A new agent replaces the running one
only when:

1. it passed (by the shadow runner's judgement) at least one **V0** and one **V1** window;
2. those windows started after the agent was trained (`trained_utc`): fresh data it could not
   have seen;
3. the evidence comes only from V0 and V1 reports, never from the running system's own P&L
   (a P7 or V2 window is ignored as evidence);
4. the registered module hash in each window matches the agent being promoted;
5. if an agent is running and ran in the same V1 windows, the new one beat it there (conservative
   fills); without a shared V1 window the gate says so and refuses;
6. a person approves (`--approve`).

The running agent is `active.json` in the state directory; every promotion is appended to
`promotions.jsonl`. The service reads `active.json` when it starts, so a promotion takes effect
at the next restart (runbook: stop, promote, start).
"""

from __future__ import annotations

import json
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from cda_rsi.live import registry

EVIDENCE_STAGES = ("V0", "V1")


def _ts(text: str) -> float:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def active_path(state_dir: str) -> str:
    return os.path.join(state_dir, "active.json")


def active(state_dir: str) -> Optional[Dict[str, Any]]:
    p = active_path(state_dir)
    if not os.path.exists(p):
        return None
    with open(p) as fh:
        return json.load(fh)


def windows(reports_dir: str, registry_dir: str) -> List[Dict[str, Any]]:
    """Every scored window: its registration and its report."""
    out = []
    if not os.path.isdir(reports_dir):
        return out
    for w in sorted(os.listdir(reports_dir)):
        rp = os.path.join(reports_dir, w, "report.json")
        if not os.path.exists(rp):
            continue
        try:
            doc = registry.load(w, registry_dir)
        except registry.RegistryError:
            continue  # a report without a registration is not evidence
        with open(rp) as fh:
            out.append({"window": w, "doc": doc, "report": json.load(fh)})
    return out


def _entry(
    win: Dict[str, Any], sha: str, overlay: Optional[Dict[str, Any]] = None
) -> Optional[Dict[str, Any]]:
    """The judgement of the candidate with hash `sha` (and Phase 5c φ `overlay`, if any) in a
    window, with its name. An agent with an overlay is judged only by windows that ran it with
    the same φ: the overlay changes what it trades."""
    for c in win["doc"]["candidates"]:
        if c.get("sha256") == sha and c.get("overlay") == overlay:
            j = win["report"]["judgement"]["candidates"].get(c["name"])
            if j is not None:
                return dict(j, name=c["name"])
    return None


def decide(
    candidate: Dict[str, Any],
    state_dir: str,
    reports_dir: str,
    registry_dir: str = registry.DEFAULT_DIR,
) -> Dict[str, Any]:
    """Whether `candidate` ({name, checkpoint, module_id, sha256, trained_utc}) may replace the
    running agent, with the evidence and the reasons it may not."""
    sha, trained = candidate["sha256"], _ts(candidate["trained_utc"])
    current = active(state_dir)
    evidence, ignored = [], []
    for win in windows(reports_dir, registry_dir):
        stage = win["doc"]["stage"]
        e = _entry(win, sha, candidate.get("overlay"))
        if e is None:
            continue
        row = {
            "window": win["window"],
            "stage": stage,
            "passed": e["passed"],
            "start_utc": win["doc"]["start_utc"],
            "failed_on": e["failed_on"],
            "return": (e.get("conservative") or {}).get("return"),
        }
        if stage not in EVIDENCE_STAGES:
            ignored.append(dict(row, why=f"{stage} is not evidence"))
            continue
        if _ts(win["doc"]["start_utc"]) < trained:
            ignored.append(dict(row, why="window starts before the agent was trained"))
            continue
        if current is not None and stage == "V1":
            cur = _entry(win, current["sha256"], current.get("overlay"))
            row["running_return"] = (
                None if cur is None else (cur.get("conservative") or {}).get("return")
            )
        evidence.append(row)
    reasons = []
    for st in EVIDENCE_STAGES:
        if not any(r["stage"] == st and r["passed"] for r in evidence):
            reasons.append(f"no passed {st} window on fresh data")
    if any(not r["passed"] for r in evidence):
        reasons.append(
            "failed a fresh window: " + ", ".join(r["window"] for r in evidence if not r["passed"])
        )
    if current is not None:
        if current["sha256"] == sha and current.get("overlay") == candidate.get("overlay"):
            reasons.append("already running")
        shared = [r for r in evidence if r["stage"] == "V1" and r.get("running_return") is not None]
        if not shared:
            reasons.append("no V1 window shared with the running agent")
        elif not all(r["return"] is not None and r["return"] > r["running_return"] for r in shared):
            reasons.append("did not beat the running agent in every shared V1 window")
    return {
        "candidate": candidate,
        "running": current,
        "promote": not reasons,
        "reasons": reasons,
        "evidence": evidence,
        "ignored": ignored,
        "decided_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
    }


def promote(decision: Dict[str, Any], state_dir: str, approved_by: str) -> Dict[str, Any]:
    """Make the decided candidate the running agent. Refuses a failed decision and an empty
    approver: a person signs every promotion."""
    if not decision["promote"]:
        raise PermissionError(f"the gate refused: {decision['reasons']}")
    if not approved_by.strip():
        raise PermissionError("a promotion needs a named approver")
    os.makedirs(state_dir, exist_ok=True)
    rec = dict(decision["candidate"], promoted_utc=decision["decided_utc"], approved_by=approved_by)
    with open(os.path.join(state_dir, "promotions.jsonl"), "a") as fh:
        fh.write(json.dumps({"decision": decision, "approved_by": approved_by}, default=str) + "\n")
    tmp = active_path(state_dir) + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(rec, fh, indent=2)
    os.replace(tmp, active_path(state_dir))
    return rec


def bootstrap(
    candidate: Dict[str, Any],
    state_dir: str,
    approved_by: str,
    reports_dir: str,
    registry_dir: str = registry.DEFAULT_DIR,
) -> Dict[str, Any]:
    """The first agent: the same gate without a running agent to beat."""
    if active(state_dir) is not None:
        raise PermissionError("an agent is already running: use promote")
    return promote(decide(candidate, state_dir, reports_dir, registry_dir), state_dir, approved_by)


def retrain_plan(candidate_name: str, out_dir: str, feed: str, start_utc: str) -> List[str]:
    """The commands of one retraining cycle, for a person or a scheduler to run in order.
    Each step's output is the next one's input; nothing is promoted automatically."""
    ck = "CHECKPOINT"  # the final iter_<n> directory the training step prints
    return [
        "# 1. train in simulation (the research loop's best recipe)",
        f"python -m cda_rsi.noise_floor train --seeds 0 --out {out_dir}/{candidate_name} --tier standard",
        "# 2. score with the frozen evaluator (validation split)",
        f"python -m cda_rsi.evaluator.cli score --checkpoint {ck} --module policy_0 --out {out_dir}/{candidate_name}/score.json",
        "# 3. pre-register a V0 window on recordings newer than the checkpoint",
        f"python -m cda_rsi.live.shadow_run register --window {candidate_name}-v0 --stage V0 --feed {feed} ... --candidate {candidate_name}={ck}:policy_0:SIM_SCORE",
        f"python -m cda_rsi.live.shadow_run run --window {candidate_name}-v0 --replay data/recordings --out runs/p6",
        f"# 4. pre-register a V1 window starting {start_utc}, with the running agent as a second candidate",
        f"python -m cda_rsi.live.shadow_run register --window {candidate_name}-v1 --stage V1 --feed {feed} --start-utc {start_utc} ...",
        f"python -m cda_rsi.live.shadow_run run --window {candidate_name}-v1 --live --out runs/p6",
        "# 5. the gate, then a person approves",
        f"python -m cda_rsi.phase7 promote check --name {candidate_name} --checkpoint {ck} --module policy_0 --trained-utc TRAINED_UTC",
        f"python -m cda_rsi.phase7 promote apply --name {candidate_name} --checkpoint {ck} --module policy_0 --trained-utc TRAINED_UTC --approved-by NAME",
    ]
