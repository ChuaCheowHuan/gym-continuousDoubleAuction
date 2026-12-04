"""Scoring a candidate with its overlay: the evaluator change, staged until a person approves it.

The frozen evaluator seats a candidate as `{"kind": "module", ...}` and knows nothing of an
overlay. Plan §7.1.5 asks for one change, made once, reviewed and re-frozen: a candidate spec may
carry `"overlay": φ`, and `panel.build_policy` then wraps the seat in `execution.overlay.Overlaid`.
The overlay's code is pinned by its SHA-256 in `panel.py` (`OVERLAY_SHA256`), so the evaluator
scores only the reviewed overlay; φ is the candidate's data and `overlay.validate` bounds it.

The change was applied and re-frozen on 2026-12-01 (Huan's approval). `export` now drafts a
re-pin when `overlay.py` changes. This module never writes to `cda_rsi/evaluator/`. It:

- writes the patched `panel.py` source (`patched_panel_source`);
- stages a copy of the package with that patch (`stage`) and exports `evaluator.diff` and
  `review.md` for the person who approves it (`export`), who applies the diff with `git apply`
  and runs `python -m cda_rsi.evaluator.freeze --approve`;
- scores candidates either on the live evaluator, once it carries the patch (`LiveScorer`,
  which refuses before), or on the staged copy in a subprocess (`StagedScorer`). A staged
  score is unfrozen, so its records are marked `provisional` and the gate refuses them unless
  told otherwise (for a smoke run).

A score request is `{"candidate": spec, "split": "validation", "workers": n, "panel": {...}}`,
where `panel` narrows the panel: `protocol` overrides (`stress.gap.with_protocol`), and optional
`opponents` and `regimes` name lists from the validation split. The test split stays sealed:
nothing here unseals it.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Sequence

from cda_rsi.evaluator import freeze
from cda_rsi.evaluator import panel as panel_mod
from cda_rsi.learner import common
from cda_rsi.stress import gap as gap_mod

HERE = os.path.dirname(os.path.abspath(__file__))
OVERLAY_FILE = os.path.join(HERE, "overlay.py")
EVALUATOR_DIR = os.path.dirname(os.path.abspath(freeze.__file__))
PACKAGE_DIR = os.path.dirname(EVALUATOR_DIR)


class AlreadyPinned(ValueError):
    """The evaluator already pins the current overlay.py."""


class EvaluatorNotPatched(RuntimeError):
    """The live evaluator cannot seat an overlay yet (or pins another overlay)."""


def overlay_sha256(path: str = OVERLAY_FILE) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


# --------------------------------------------------------------------------- the patch

_PIN = re.compile(r'^OVERLAY_SHA256 = "([0-9a-f]{64})"$', re.M)
_BUILD = re.compile(r"\ndef build_policy\(.*?\n(?=\n\n)", re.S)

_NEW_BUILD = '''
#: SHA-256 of `cda_rsi/execution/overlay.py`: the only overlay a candidate's spec may name
#: (plan section 7.1.5). Its code is part of what the evaluator trusts, so a changed file is
#: refused until a person re-pins it here and re-freezes; phi, the overlay's settings, is the
#: candidate's and travels in its spec.
OVERLAY_SHA256 = "{sha}"


def _overlaid(policy: opponents.Policy, phi: Dict[str, Any]) -> opponents.Policy:
    from cda_rsi.execution import overlay as overlay_mod

    with open(overlay_mod.__file__, "rb") as fh:
        got = hashlib.sha256(fh.read()).hexdigest()
    if got != OVERLAY_SHA256:
        raise ValueError(
            f"{{overlay_mod.__file__}} does not match the overlay hash the evaluator pinned"
        )
    return overlay_mod.Overlaid(policy, phi)


def build_policy(spec: Dict[str, Any], deterministic: bool) -> opponents.Policy:
    """The seat a spec names; with `overlay` (phi), wrapped in the pinned overlay."""
    if spec["kind"] != "module":
        policy = opponents.scripted(spec["kind"], spec.get("params"))
    else:
        key = (os.path.abspath(spec["checkpoint"]), spec["module_id"])
        if key not in _MODULE_CACHE:
            if spec.get("sha256") and module_hash(*key) != spec["sha256"]:
                raise ValueError(
                    f"snapshot {{spec.get('name')!r}}: module files at {{key}} do not "
                    "match the hash the panel recorded"
                )
            from gym_continuousDoubleAuction.train.probe.features import load_module

            _MODULE_CACHE[key] = load_module(*key)
        policy = opponents.Module(_MODULE_CACHE[key], deterministic=deterministic)
        policy.kind = spec.get("name", spec["module_id"])
    if spec.get("overlay") is not None:
        policy = _overlaid(policy, spec["overlay"])
    return policy
'''


def patched_panel_source(source: Optional[str] = None, sha: Optional[str] = None) -> str:
    """`evaluator/panel.py` with the overlay seat: `build_policy` replaced, nothing else.

    On a `panel.py` that already has the seat, only the pin moves to `sha` (a re-pin after a
    reviewed change to `overlay.py`); a pin that already matches is refused, as there is
    nothing to change."""
    if source is None:
        with open(os.path.join(EVALUATOR_DIR, "panel.py")) as fh:
            source = fh.read()
    sha = sha or overlay_sha256()
    pinned = _PIN.findall(source)
    if pinned:
        if pinned == [sha]:
            raise AlreadyPinned("panel.py already pins this overlay.py: nothing to change")
        return _PIN.sub(f'OVERLAY_SHA256 = "{sha}"', source, count=1)
    found = _BUILD.findall(source)
    if len(found) != 1:
        raise ValueError("could not find exactly one build_policy in panel.py to patch")
    return _BUILD.sub(lambda _m: _NEW_BUILD.format(sha=sha), source, count=1)


def live_pin() -> Optional[str]:
    return getattr(panel_mod, "OVERLAY_SHA256", None)


def live_supports_overlay() -> bool:
    return live_pin() == overlay_sha256()


def stage(root: str) -> str:
    """Copy the package to `root/staging/cda_rsi` with the patch applied; return the staging
    root (what goes on PYTHONPATH)."""
    staging = os.path.realpath(os.path.join(root, "staging"))
    if staging.startswith(os.path.realpath(PACKAGE_DIR) + os.sep):
        raise ValueError("stage outside the cda_rsi package: it copies the package")
    if os.path.isdir(staging):
        shutil.rmtree(staging)
    shutil.copytree(
        PACKAGE_DIR,
        os.path.join(staging, "cda_rsi"),
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    path = os.path.join(staging, "cda_rsi", "evaluator", "panel.py")
    with open(path) as fh:
        src = fh.read()
    try:
        src = patched_panel_source(src)
    except AlreadyPinned:
        pass  # the live evaluator already seats this overlay: stage it unchanged
    with open(path, "w") as fh:
        fh.write(src)
    return staging


def export(root: str) -> Dict[str, str]:
    """Stage the patch and write `evaluator.diff` and `review.md` under `root`."""
    from cda_rsi.stress import harden

    patched_panel_source()  # AlreadyPinned when there is nothing to change
    staging = stage(root)
    diff = harden.evaluator_diff(staging)
    digest = harden.staged_digest(staging)
    os.makedirs(root, exist_ok=True)
    paths = {
        "diff": os.path.join(root, "evaluator.diff"),
        "review": os.path.join(root, "review.md"),
    }
    with open(paths["diff"], "w", newline="\n") as fh:  # LF on Windows too, for git apply
        fh.write(diff)
    with open(paths["review"], "w") as fh:
        fh.write(review_text(digest))
    return paths


def review_text(digest: str) -> str:
    return "\n".join(
        [
            "# Evaluator change: the overlay seat (plan section 7.1.5, Phase 5c)",
            "",
            "**What it changes.** `evaluator/panel.py` `build_policy` only. A candidate spec "
            "may carry `overlay` (phi); the seat is then wrapped in "
            "`cda_rsi.execution.overlay.Overlaid`. A spec without `overlay` builds exactly the "
            "policy it built before, so every existing score, baseline and snapshot is unchanged.",
            "",
            f"**What it pins.** `OVERLAY_SHA256 = {overlay_sha256()}`, the SHA-256 of "
            "`cda_rsi/execution/overlay.py`. The evaluator refuses an overlay whose file differs. "
            "A later change to the overlay's code needs a new pin and a re-freeze, like any "
            "evaluator change; a change to phi does not.",
            "",
            "**What to check.** The overlay sees only `overlay.View` (its own account, resting "
            "orders, the reference price, the env's action scales), never other traders. It can "
            "shrink, delay, slice, reprice or drop an order, never enlarge it or flip its side. "
            "`tests/test_phase5c.py` checks both, and that a neutral phi changes no action.",
            "",
            "**To apply** (from the repository root):",
            "",
            "```bash",
            "git apply runs/p5c/evaluator-patch/evaluator.diff   # or wherever export wrote it",
            "python -m cda_rsi.evaluator.freeze --approve",
            "python -m pytest -q",
            "```",
            "",
            f"The evaluator's digest after the re-freeze will be `{digest}`.",
            "",
        ]
    )


# --------------------------------------------------------------------------- score requests


def panel_for(request_panel: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
    """The live panel narrowed by a request: protocol overrides, opponent and regime names."""
    req = dict(request_panel or {})
    panel = gap_mod.with_protocol(panel_mod.load_panel(), req.get("protocol") or {})
    for group, key in (("opponents", "opponents"), ("regimes", "regimes")):
        names = req.get(key)
        if names:
            known = {e["name"] for e in panel[group] if e["split"] == "validation"}
            bad = set(names) - known
            if bad:
                raise ValueError(f"no validation {group} named {sorted(bad)}")
            panel[group] = [
                e for e in panel[group] if e["name"] in names or e["split"] != "validation"
            ]
    return panel


def score_here(request: Mapping[str, Any], check_freeze: bool = True) -> Dict[str, Any]:
    """One score with whichever evaluator is importable (live here, staged in `staged`)."""
    from cda_rsi.evaluator import score as score_mod

    split = request.get("split", "validation")
    if split != "validation":
        raise PermissionError("Phase 5c tunes and gates on the validation split only")
    rec = score_mod.score(
        dict(request["candidate"]),
        split,
        int(request.get("workers", 1)),
        panel=panel_for(request.get("panel")),
        check_freeze=check_freeze,
    )
    return rec


class LiveScorer:
    """The frozen evaluator, once it carries the overlay patch."""

    provisional = False

    def __init__(self):
        pin = live_pin()
        if pin is None:
            raise EvaluatorNotPatched(
                "the live evaluator has no overlay seat yet: export the patch "
                "(python -m cda_rsi.phase5c evaluator-patch --out DIR), have it reviewed and "
                "re-frozen, or score on the staged copy with --scorer staged (provisional)"
            )
        if pin != overlay_sha256():
            raise EvaluatorNotPatched(
                "the evaluator pins another overlay.py: re-pin and re-freeze after review"
            )

    def score(self, requests: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        return [score_here(r) for r in requests]


class StagedScorer:
    """The evaluator with the patch staged, in a subprocess. Records are provisional."""

    provisional = True

    def __init__(self, root: Optional[str] = None, timeout: float = 24 * 3600):
        self.root = root or tempfile.mkdtemp(prefix="cda-rsi-p5c-")
        self.staging = stage(self.root)
        self.timeout = timeout
        self.calls = 0

    def score(self, requests: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        self.calls += 1
        spec_path = os.path.join(self.root, f"request{self.calls}.json")
        out_path = os.path.join(self.root, f"result{self.calls}.json")
        common.write_json({"requests": list(requests)}, spec_path)
        env = dict(os.environ)
        env["PYTHONPATH"] = self.staging + (
            os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
        )
        proc = subprocess.run(
            [sys.executable, "-m", "cda_rsi.execution.staged", spec_path, out_path],
            cwd=self.staging,
            env=env,
            capture_output=True,
            text=True,
            timeout=self.timeout,
        )
        if proc.returncode != 0:
            raise RuntimeError(f"staged evaluator failed: {proc.stderr[-3000:]}")
        res = common.read_json(out_path)
        want = os.path.realpath(os.path.join(self.staging, "cda_rsi"))
        if os.path.realpath(res["package"]) != want:
            raise RuntimeError(f"the staged run imported {res['package']}, not {want}")
        out = []
        for rec in res["records"]:
            rec["provisional"] = True
            out.append(rec)
        return out


def make_scorer(kind: str, root: Optional[str] = None):
    if kind == "live":
        return LiveScorer()
    if kind == "staged":
        return StagedScorer(root)
    raise ValueError("scorer is 'live' or 'staged'")
