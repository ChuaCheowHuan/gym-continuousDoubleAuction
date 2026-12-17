"""The archive: every candidate and every proposer version, kept (plan §5, DGM's stepping stones).

Layout of an archive directory:

    state.json                     the loop's state: candidates, proposers, islands, generation
    candidates/<id>/candidate.py   the candidate's source
    candidates/<id>/prompt.txt     the prompt that produced it, and response.txt the answer
    proposers/<id>.json            every proposer version

`state.json` holds one record per candidate: id, parent, island, generation, operator, role,
proposer id, idea, status (`pending`, `scored`, `rejected`, `failed`), the reason of a
rejection or failure, its fitness per tier, and the cost of the call that produced it.

When `git` is available the archive is a git repository and every candidate and proposer is
one commit naming its parent, so the lineage is also in `git log` (plan §9).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import Any, Dict, List, Optional

from cda_rsi.learner import common

STATE = "state.json"


class Archive:
    def __init__(self, root: str, use_git: Optional[bool] = None):
        self.root = os.path.abspath(root)
        os.makedirs(os.path.join(self.root, "candidates"), exist_ok=True)
        os.makedirs(os.path.join(self.root, "proposers"), exist_ok=True)
        self.use_git = shutil.which("git") is not None if use_git is None else use_git
        if self.use_git and not os.path.isdir(os.path.join(self.root, ".git")):
            self._git("init", "-q")
            self._git("config", "user.email", "cda-rsi@localhost")
            self._git("config", "user.name", "cda-rsi archive")

    # -- git ----------------------------------------------------------------------------

    def _git(self, *args: str) -> str:
        proc = subprocess.run(
            ["git", "-C", self.root, *args], capture_output=True, text=True, check=False
        )
        if proc.returncode != 0 and args[0] not in ("commit",):
            raise RuntimeError(f"git {' '.join(args)}: {proc.stderr.strip()}")
        return proc.stdout

    def commit(self, message: str, paths: List[str]) -> None:
        if not self.use_git:
            return
        self._git("add", "--", *[os.path.relpath(p, self.root) for p in paths])
        self._git("commit", "-q", "--allow-empty", "-m", message)

    def commits(self) -> int:
        if not self.use_git:
            return 0
        out = subprocess.run(
            ["git", "-C", self.root, "rev-list", "--count", "HEAD"], capture_output=True, text=True
        )
        return int(out.stdout.strip() or 0) if out.returncode == 0 else 0

    # -- state --------------------------------------------------------------------------

    @property
    def state_path(self) -> str:
        return os.path.join(self.root, STATE)

    def load(self) -> Optional[Dict[str, Any]]:
        return common.read_json(self.state_path)

    def save(self, state: Dict[str, Any]) -> None:
        common.write_json(state, self.state_path)

    # -- files --------------------------------------------------------------------------

    def candidate_dir(self, cid: str) -> str:
        return os.path.join(self.root, "candidates", cid)

    def source_path(self, cid: str) -> str:
        return os.path.join(self.candidate_dir(cid), "candidate.py")

    def read_source(self, cid: str) -> str:
        with open(self.source_path(cid)) as fh:
            return fh.read()

    def write_candidate(
        self, record: Dict[str, Any], source: Optional[str], prompt: str = "", response: str = ""
    ) -> List[str]:
        d = self.candidate_dir(record["id"])
        os.makedirs(d, exist_ok=True)
        paths = []
        for name, text in (
            ("candidate.py", source),
            ("prompt.txt", prompt),
            ("response.txt", response),
        ):
            if text:
                path = os.path.join(d, name)
                with open(path, "w") as fh:
                    fh.write(text)
                paths.append(path)
        self.commit(
            f"{record['id']}: {record.get('operator') or 'seed'} from {record.get('parent')} "
            f"[{record.get('status')}] {record.get('idea') or ''}".strip(),
            paths or [d],
        )
        return paths

    def proposer_path(self, pid: str) -> str:
        return os.path.join(self.root, "proposers", f"{pid}.json")

    def write_proposer(self, pid: str, doc: Dict[str, Any], parent: Optional[str]) -> str:
        path = self.proposer_path(pid)
        common.write_json(doc, path)
        self.commit(f"proposer {pid} from {parent}", [path])
        return path

    def read_proposer(self, pid: str) -> Dict[str, Any]:
        return common.read_json(self.proposer_path(pid))
