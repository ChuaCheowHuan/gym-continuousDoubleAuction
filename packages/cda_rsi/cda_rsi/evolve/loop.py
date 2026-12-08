"""The L3 loop: islands of candidates, LLM proposals, sandboxed evaluation, self-editing.

One call to `generation` does, in order:

1. for every island, `children_per_island` times: pick the proposer version (`meta.choose`),
   a parent (`islands.select_parent`, by that proposer's selection settings) and an operator,
   build the prompt (parent + inspirations + scores), call the operator's LLM, check the
   answer (`guard`), and archive the child as `pending`, `rejected` or `failed`;
2. evaluate the pending children at the screen tier (`evaluate_fn`, by default
   `sandbox.evaluate`: train in the sandbox, score with the frozen evaluator);
3. successive halving: the generation's best `promote_top` are scored again at the standard
   tier on more seeds, which is the fitness a report trusts;
4. every `migrate_every` generations migrate, every `reset_every` reset the worse islands;
5. in the `self_edit` arm, every `self_edit_every` generations ask the architect for a new
   proposer version (`proposer.self_edit_prompt`), checked by `proposer.validate`.

**Pausing.** When the architect raises `QuotaPaused` (the Claude Pro limit), architect work stops
until `pause_retry_s` has passed. With `mutator_during_pause` the generation goes on with
mutator operators only; otherwise `run` saves the state and returns `"paused"`. Nothing ever
falls back to a paid API. The DeepSeek spend cap is per generation: when it is reached no more
children are proposed in that generation.

Everything is resumable: the state is saved after every step, and a child whose evaluation
was interrupted is evaluated again on the next `run`.
"""

from __future__ import annotations

import copy
import os
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Mapping, Optional

import numpy as np

from cda_rsi import isolation
from cda_rsi.evolve import guard, islands, llm, meta
from cda_rsi.evolve import proposer as proposer_mod
from cda_rsi.evolve.archive import Archive
from cda_rsi.evaluator import freeze
from cda_rsi.learner import common

HERE = os.path.dirname(os.path.abspath(__file__))
SEED_FILE = os.path.join(HERE, "seeds", "baseline.py")

ARMS = ("fixed", "self_edit")

DEFAULTS: Dict[str, Any] = {
    "islands": 4,
    "children_per_island": 2,
    "screen_seeds": [0],
    "standard_seeds": [0, 1, 2],
    "screen_tier": "screen",
    "standard_tier": "standard",
    "promote_top": 2,
    "migrate_every": 3,
    "reset_every": 8,
    "self_edit_every": 4,
    "history": 24,
    "mutator_cap_usd": 1.0,
    "mutator_during_pause": True,
    "pause_retry_s": 3600.0,
    "parallel": 1,
    "workers": 1,
    "trained_agents": 2,
    "base_seed": 0,
    "mutator": {"driver": "api", "api": {}},
    "architect": {"driver": "claude_code"},
    "limits": {},
}


def settings(overrides: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    out = copy.deepcopy(DEFAULTS)
    for k, v in (overrides or {}).items():
        if k not in DEFAULTS:
            raise KeyError(f"unknown Phase 4 setting {k!r}; known: {sorted(DEFAULTS)}")
        out[k] = v
    if int(out["islands"]) < 1 or int(out["children_per_island"]) < 1:
        raise ValueError("islands and children_per_island must be >= 1")
    return out


def _now() -> float:
    return time.time()


class Loop:
    """The loop over one archive. `backends` maps role -> `llm.Backend`; `evaluate_fn` is
    `(source_path, run_dir, seeds, tier_name) -> record` (see `sandbox.evaluate`)."""

    def __init__(
        self,
        root: str,
        backends: Optional[Dict[str, llm.Backend]] = None,
        evaluate_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        meter: Optional[llm.SpendMeter] = None,
        clock: Callable[[], float] = _now,
        use_git: Optional[bool] = None,
    ):
        self.archive = Archive(root, use_git=use_git)
        self.state = self.archive.load()
        if self.state is None:
            raise FileNotFoundError(f"{root}: no Phase 4 state; run `init` first")
        cfg = self.state["settings"]
        self.meter = meter or llm.SpendMeter(cfg["mutator_cap_usd"])
        if backends is None:
            backends = {
                "mutator": llm.build("mutator", cfg["mutator"], self.meter),
                "architect": llm.build("architect", cfg["architect"], self.meter),
            }
            # Reached only once the lock is lifted: a real LLM's candidates never run
            # without OS-level isolation (#26), whatever the lock says.
            real = [r for r, b in backends.items() if not isinstance(b, llm.ScriptedLLM)]
            if real and evaluate_fn is None:
                try:
                    isolation.require_isolated(
                        (cfg.get("limits") or {}).get("isolation"),
                        f"Phase 4 with a real {' and '.join(real)}",
                    )
                except isolation.NotIsolated as exc:
                    raise llm.IsolationRequired(str(exc)) from None
        self.backends = backends
        self.evaluate_fn = evaluate_fn or self._default_evaluate
        self.clock = clock

    # -- setup ---------------------------------------------------------------------------

    @staticmethod
    def init(
        root: str,
        arm: str,
        overrides: Optional[Mapping[str, Any]] = None,
        seed_source: Optional[str] = None,
        proposer_doc: Optional[Mapping[str, Any]] = None,
        use_git: Optional[bool] = None,
    ) -> Dict[str, Any]:
        if arm not in ARMS:
            raise ValueError(f"arm must be one of {ARMS}")
        arc = Archive(root, use_git=use_git)
        if arc.load() is not None:
            raise FileExistsError(f"{root} already holds a Phase 4 state")
        cfg = settings(overrides)
        if seed_source is None:
            with open(SEED_FILE) as fh:
                seed_source = fh.read()
        guard.literal_overrides(guard.check_source(seed_source))
        doc = proposer_mod.validate(dict(proposer_doc or proposer_mod.default()))
        pid = "p0000"
        state = {
            "version": 1,
            "arm": arm,
            "settings": cfg,
            "generation": 0,
            "next_id": 1,
            "next_proposer": 1,
            "candidates": {},
            "islands": [["c0000"] for _ in range(int(cfg["islands"]))],
            "proposers": {pid: {"id": pid, "parent": None, "generation": 0, "valid": True}},
            "root_proposer": pid,
            "architect_paused_until": None,
            "events": [],
            "spend": [],
            "self_edits": [],
            # The evaluator's digest when the loop began. `verify()` compares the files with
            # FROZEN.sha256 beside them, so a candidate that rewrote both would still pass it;
            # this copy lives in the archive, outside the evaluator's directory (#25).
            "evaluator_digest": freeze.verify(),
        }
        seed = {
            "id": "c0000",
            "parent": None,
            "island": None,
            "generation": 0,
            "operator": None,
            "role": None,
            "proposer": pid,
            "idea": "seed: gym-CDA's training unchanged",
            "status": "pending",
            "fitness": None,
            "fitness_standard": None,
        }
        state["candidates"]["c0000"] = seed
        arc.write_proposer(pid, doc, None)
        arc.write_candidate(seed, seed_source)
        arc.save(state)
        return state

    # -- helpers -------------------------------------------------------------------------

    @property
    def cfg(self) -> Dict[str, Any]:
        return self.state["settings"]

    def save(self) -> None:
        self.archive.save(self.state)

    def event(self, kind: str, **data: Any) -> None:
        self.state["events"].append(
            {"t": self.clock(), "generation": self.state["generation"], "kind": kind, **data}
        )

    def _rng(self, *parts: Any) -> np.random.Generator:
        return common.rng(int(self.cfg["base_seed"]), self.state["generation"], *parts)

    def _new_id(self) -> str:
        n = self.state["next_id"]
        self.state["next_id"] = n + 1
        return f"c{n:04d}"

    def architect_available(self) -> bool:
        until = self.state.get("architect_paused_until")
        return until is None or self.clock() >= float(until)

    def _pause_architect(self, why: str) -> None:
        self.state["architect_paused_until"] = self.clock() + float(self.cfg["pause_retry_s"])
        self.event("architect_paused", reason=why[-200:])

    def _default_evaluate(self, source_path, run_dir, seeds, tier_name):
        from cda_rsi.evolve import sandbox

        return sandbox.evaluate(
            source_path,
            run_dir,
            seeds,
            tier_name,
            workers=int(self.cfg["workers"]),
            limits=self.cfg["limits"],
            trained=int(self.cfg["trained_agents"]),
        )

    # -- proposing -----------------------------------------------------------------------

    def propose(self, island: int, slot: int) -> Optional[Dict[str, Any]]:
        """One child on `island`; None when nothing can be proposed now (paused, or the cap)."""
        rng = self._rng("child", island, slot, self.state["next_id"])
        pid = meta.choose(self.state, rng, self.state["arm"] == "self_edit")
        doc = self.archive.read_proposer(pid)
        parent = islands.select_parent(islands.members(self.state, island), doc["selection"], rng)
        if parent is None:
            return None
        roles = ["mutator"] + (["architect"] if self.architect_available() else [])
        if "architect" not in roles and not self.cfg["mutator_during_pause"]:
            return None
        op = proposer_mod.pick_operator(doc, rng, roles)
        if op is None:
            return None
        insp = islands.inspirations(
            islands.members(self.state, island), parent["id"], doc["selection"]["inspirations"]
        )
        prompt = proposer_mod.mutation_prompt(
            doc,
            op,
            parent,
            self.archive.read_source(parent["id"]),
            [(c, self.archive.read_source(c["id"])) for c in insp],
        )
        rec = {
            "id": None,
            "parent": parent["id"],
            "island": island,
            "generation": self.state["generation"],
            "operator": op["name"],
            "role": op["role"],
            "proposer": pid,
            "idea": "",
            "status": "pending",
            "fitness": None,
            "fitness_standard": None,
            "cost_usd": 0.0,
        }
        backend = self.backends[op["role"]]
        try:
            comp = backend.complete(prompt, doc["system"])
        except llm.QuotaPaused as exc:
            self._pause_architect(str(exc))
            return self.propose(island, slot) if self.cfg["mutator_during_pause"] else None
        except llm.BudgetExhausted as exc:
            self.event("mutator_cap", reason=str(exc))
            return None
        except llm.LLMError as exc:
            rec.update(id=self._new_id(), status="failed", reason=f"llm: {exc}")
            self._record(rec, None, prompt, "")
            return rec
        rec["id"] = self._new_id()
        rec["cost_usd"] = comp.cost_usd
        rec["model"] = comp.model
        rec["idea"] = llm.extract_idea(comp.text)
        source = None
        try:
            source = llm.extract_code(comp.text)
            guard.literal_overrides(guard.check_source(source))
        except (llm.LLMError, guard.GuardRejected) as exc:
            rec.update(status="rejected", reason=str(exc))
        self._record(rec, source if rec["status"] == "pending" else None, prompt, comp.text)
        return rec

    def _record(self, rec, source, prompt, response) -> None:
        self.state["candidates"][rec["id"]] = rec
        if rec["status"] == "pending":
            self.state["islands"][rec["island"]].append(rec["id"])
        self.archive.write_candidate(rec, source, prompt, response)
        self.save()

    # -- evaluating ----------------------------------------------------------------------

    def check_evaluator(self) -> str:
        """Raise `freeze.EvaluatorChanged` unless the evaluator still has the digest pinned
        when the loop began. A state from before the pin is pinned now."""
        now = freeze.verify()
        pinned = self.state.get("evaluator_digest")
        if pinned is None:
            self.state["evaluator_digest"] = now
        elif now != pinned:
            raise freeze.EvaluatorChanged(
                f"the evaluator digest is {now[:8]}, not the {pinned[:8]} pinned when this "
                "loop began: something re-froze it during the run. The loop stops; a person "
                "reviews the change."
            )
        return now

    def _evaluate(self, cid: str, tier_key: str) -> None:
        tier = self.cfg[f"{tier_key}_tier"]
        seeds = self.cfg[f"{tier_key}_seeds"]
        self.check_evaluator()
        res = self.evaluate_fn(
            self.archive.source_path(cid),
            os.path.join(self.archive.root, "runs", cid),
            list(seeds),
            tier,
        )
        # Checked again before the score is recorded: the run may have changed the files.
        self.check_evaluator()
        rec = self.state["candidates"][cid]
        field = "fitness" if tier_key == "screen" else "fitness_standard"
        rec[field] = res.get("fitness")
        rec[f"{tier_key}_per_seed"] = res.get("per_seed")
        if tier_key == "screen":
            rec["status"] = res.get(
                "status", "scored" if res.get("fitness") is not None else "failed"
            )
            if res.get("reason"):
                rec["reason"] = res["reason"]

    def evaluate_pending(self) -> List[str]:
        pending = [c["id"] for c in self.state["candidates"].values() if c["status"] == "pending"]
        if not pending:
            return []
        par = max(1, int(self.cfg["parallel"]))
        if par == 1:
            for cid in pending:
                self._evaluate(cid, "screen")
                self.save()
        else:
            with ThreadPoolExecutor(max_workers=par) as pool:
                list(pool.map(lambda c: self._evaluate(c, "screen"), pending))
            self.save()
        return pending

    def promote(self) -> List[str]:
        """Score this generation's best (and the seed, once) at the standard tier."""
        g = self.state["generation"]
        gen = [
            c
            for c in self.state["candidates"].values()
            if c["generation"] == g and c["status"] == "scored" and c["fitness_standard"] is None
        ]
        gen.sort(key=lambda c: (-c["fitness"], c["id"]))
        chosen = [c["id"] for c in gen[: int(self.cfg["promote_top"])]]
        seed = self.state["candidates"]["c0000"]
        if (
            seed["status"] == "scored"
            and seed["fitness_standard"] is None
            and "c0000" not in chosen
        ):
            chosen.append("c0000")
        for cid in chosen:
            self._evaluate(cid, "standard")
            self.save()
        return chosen

    # -- self-editing --------------------------------------------------------------------

    def self_edit(self) -> Optional[str]:
        if not self.architect_available():
            self.event("self_edit_skipped", reason="architect paused")
            return None
        rng = self._rng("self_edit")
        pid = meta.pick_to_edit(self.state, rng)
        doc = self.archive.read_proposer(pid)
        hist = sorted(
            (
                c
                for c in self.state["candidates"].values()
                if c.get("proposer") in meta.clade(self.state, pid)
            ),
            key=lambda c: c["id"],
        )[-int(self.cfg["history"]) :]
        prompt = proposer_mod.self_edit_prompt(doc, meta.operator_stats(self.state, pid), hist)
        attempt = {"generation": self.state["generation"], "parent": pid, "status": None}
        try:
            comp = self.backends["architect"].complete(prompt, "")
            new = proposer_mod.validate(llm.extract_json(comp.text))
        except llm.QuotaPaused as exc:
            self._pause_architect(str(exc))
            attempt["status"] = "paused"
            self.state["self_edits"].append(attempt)
            return None
        except (llm.LLMError, proposer_mod.InvalidProposer) as exc:
            attempt.update(status="invalid", reason=str(exc))
            self.state["self_edits"].append(attempt)
            self.save()
            return None
        n = self.state["next_proposer"]
        self.state["next_proposer"] = n + 1
        new_id = f"p{n:04d}"
        self.state["proposers"][new_id] = {
            "id": new_id,
            "parent": pid,
            "generation": self.state["generation"],
            "valid": True,
            "idea": llm.extract_idea(comp.text),
        }
        self.archive.write_proposer(new_id, new, pid)
        attempt.update(status="accepted", id=new_id)
        self.state["self_edits"].append(attempt)
        self.save()
        return new_id

    # -- one generation and the run ------------------------------------------------------

    def generation(self) -> str:
        """Run one generation; returns 'done' or 'paused'."""
        cfg = self.cfg
        g = self.state["generation"]
        if g == 0 and self.state["candidates"]["c0000"]["status"] == "pending":
            self.evaluate_pending()
            self.promote()
        self.meter.reset()
        stopped = False
        for island in range(int(cfg["islands"])):
            for slot in range(int(cfg["children_per_island"])):
                if self.propose(island, slot) is None:
                    if not self.architect_available() and not cfg["mutator_during_pause"]:
                        stopped = True
                        break
            if stopped:
                break
        self.state["spend"].append({"generation": g, "usd": self.meter.spent_usd})
        self.evaluate_pending()
        self.promote()
        if stopped:
            self.save()
            return "paused"
        gen_no = g + 1
        if cfg["migrate_every"] and gen_no % int(cfg["migrate_every"]) == 0:
            self.event("migrate", moves=islands.migrate(self.state))
        if cfg["reset_every"] and gen_no % int(cfg["reset_every"]) == 0:
            self.event("reset", islands=islands.reset(self.state, self._rng("reset")))
        if self.state["arm"] == "self_edit" and gen_no % int(cfg["self_edit_every"]) == 0:
            self.self_edit()
        self.state["generation"] = gen_no
        self.save()
        return "done"

    def run(self, generations: int) -> str:
        # A child left pending by an interrupted run is evaluated first.
        self.evaluate_pending()
        for _ in range(int(generations)):
            status = self.generation()
            if status != "done":
                return status
        return "done"


# --------------------------------------------------------------------------- summaries


def best_so_far(state: Mapping[str, Any], field: str = "fitness_standard") -> List[Optional[float]]:
    """Best `field` among candidates created up to each generation."""
    out: List[Optional[float]] = []
    best: Optional[float] = None
    for g in range(int(state["generation"]) + 1):
        for c in state["candidates"].values():
            if c["generation"] == g and c.get(field) is not None:
                best = c[field] if best is None else max(best, c[field])
        out.append(best)
    return out


def summary(state: Mapping[str, Any]) -> Dict[str, Any]:
    cands = list(state["candidates"].values())
    by_status: Dict[str, int] = {}
    for c in cands:
        by_status[c["status"]] = by_status.get(c["status"], 0) + 1
    std = [c for c in cands if c.get("fitness_standard") is not None]
    best = max(std, key=lambda c: c["fitness_standard"]) if std else None
    seed = state["candidates"].get("c0000", {})
    return {
        "arm": state["arm"],
        "generation": state["generation"],
        "candidates": len(cands),
        "by_status": by_status,
        "proposers": len(state["proposers"]),
        "self_edits": {
            s: sum(1 for e in state.get("self_edits", []) if e["status"] == s)
            for s in ("accepted", "invalid", "paused")
        },
        "spend_usd": float(sum(s["usd"] for s in state.get("spend", []))),
        "seed_standard": seed.get("fitness_standard"),
        "best": None
        if best is None
        else {
            "id": best["id"],
            "fitness_standard": best["fitness_standard"],
            "per_seed": best.get("standard_per_seed"),
            "idea": best.get("idea"),
        },
        "best_so_far": best_so_far(state),
        "architect_paused_until": state.get("architect_paused_until"),
    }
