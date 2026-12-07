"""Transcripts: every LLM answer stored under sha256(model digest, prompt version, prompt).

GPU inference is not bit-exact even at temperature 0, so a score is made reproducible by its
transcript, not by the model. The simulator is deterministic given the actions, so replaying a
transcript reproduces a score exactly, and a candidate's identity is its model digest, prompt
version and transcript hash.

- `record`: a prompt already in the transcript takes its stored answer (a cache: mode 2's
  prompts repeat); a new one is asked and stored, timeouts included, as the fallback the seat
  applied.
- `replay`: every prompt must be in the transcript; a miss raises `TranscriptMiss` and the run
  stops. No model is started.
- `off`: nothing is stored or read.

A file is JSON lines: a header `{"transcript": 1, "model_digest", "prompt_version", "mode"}`, then
one `{"key", "answer", "fallback"}` per call. `answer` is the model's raw text (None after a
timeout); `fallback` names why the seat did not use it, or is None.
"""

from __future__ import annotations

import hashlib
import json
import os
from typing import Any, Dict, Optional

MODES = ("off", "record", "replay")


class TranscriptMiss(LookupError):
    """A replay asked a prompt its transcript does not hold."""


class TranscriptMismatch(ValueError):
    """The transcript belongs to another model digest, prompt version or mode."""


def key(model_digest: str, prompt_version: str, system: str, prompt: str) -> str:
    blob = json.dumps([model_digest, prompt_version, system, prompt], ensure_ascii=True)
    return hashlib.sha256(blob.encode()).hexdigest()


class Transcript:
    def __init__(
        self,
        path: Optional[str],
        mode: str,
        prompt_version: str,
        llm_mode: str,
        model_digest: Optional[str] = None,
    ):
        if mode not in MODES:
            raise ValueError(f"transcript mode must be one of {MODES}, got {mode!r}")
        if mode != "off" and not path:
            raise ValueError(f"transcript mode {mode!r} needs a path")
        self.path = path
        self.mode = mode
        self.prompt_version = prompt_version
        self.llm_mode = llm_mode
        self.model_digest = model_digest
        self.entries: Dict[str, Dict[str, Any]] = {}
        self.hits = 0
        self.misses = 0
        if mode == "off":
            return
        if os.path.exists(path):
            self._load()
        elif mode == "replay":
            raise FileNotFoundError(f"replay transcript {path} does not exist")

    def _load(self) -> None:
        with open(self.path) as fh:
            lines = [json.loads(line) for line in fh if line.strip()]
        if not lines or lines[0].get("transcript") != 1:
            raise TranscriptMismatch(f"{self.path} has no transcript header")
        head = lines[0]
        if head["prompt_version"] != self.prompt_version or head["mode"] != self.llm_mode:
            raise TranscriptMismatch(
                f"{self.path} is a {head['mode']} transcript of prompt version "
                f"{head['prompt_version']}, not {self.llm_mode} / {self.prompt_version}"
            )
        if self.model_digest and head["model_digest"] != self.model_digest:
            raise TranscriptMismatch(
                f"{self.path} was recorded with model {head['model_digest']}, "
                f"not {self.model_digest}"
            )
        self.model_digest = head["model_digest"]
        for e in lines[1:]:
            self.entries[e["key"]] = e

    def bind(self, model_digest: str) -> None:
        """Fix the model digest (record mode, once the model server has named it)."""
        if self.model_digest and self.model_digest != model_digest:
            raise TranscriptMismatch(
                f"{self.path} was recorded with model {self.model_digest}, not {model_digest}"
            )
        self.model_digest = model_digest
        if self.mode == "record" and not os.path.exists(self.path):
            folder = os.path.dirname(os.path.abspath(self.path))
            os.makedirs(folder, exist_ok=True)
            with open(self.path, "w") as fh:
                head = {
                    "transcript": 1,
                    "model_digest": model_digest,
                    "prompt_version": self.prompt_version,
                    "mode": self.llm_mode,
                }
                fh.write(json.dumps(head, sort_keys=True) + "\n")

    def key(self, system: str, prompt: str) -> str:
        if not self.model_digest:
            raise TranscriptMismatch("the transcript has no model digest yet")
        return key(self.model_digest, self.prompt_version, system, prompt)

    def get(self, k: str) -> Optional[Dict[str, Any]]:
        if self.mode == "off":
            return None
        e = self.entries.get(k)
        if e is None:
            self.misses += 1
            if self.mode == "replay":
                raise TranscriptMiss(f"prompt {k[:12]} is not in {self.path}")
        else:
            self.hits += 1
        return e

    def put(self, k: str, answer: Optional[str], fallback: Optional[str]) -> None:
        if self.mode != "record":
            return
        e = {"key": k, "answer": answer, "fallback": fallback}
        self.entries[k] = e
        with open(self.path, "a") as fh:
            fh.write(json.dumps(e, sort_keys=True) + "\n")

    def digest(self) -> str:
        """sha256 over the entries in key order: the transcript part of a candidate's identity."""
        h = hashlib.sha256()
        for k in sorted(self.entries):
            e = self.entries[k]
            h.update(json.dumps([k, e["answer"], e["fallback"]]).encode())
        return h.hexdigest()

    def identity(self) -> Dict[str, Any]:
        return {
            "model_digest": self.model_digest,
            "prompt_version": self.prompt_version,
            "transcript_sha256": self.digest() if self.mode != "off" else None,
            "transcript_mode": self.mode,
        }
