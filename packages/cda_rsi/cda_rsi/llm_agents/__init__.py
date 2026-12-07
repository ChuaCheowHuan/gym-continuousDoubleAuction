"""LLM trading agents in the market (the LLM agents plan, milestones M1 and M2).

One seat protocol serves the three modes. A seat is an evaluator-style policy (`reset(seed)`,
`act(env, index, obs)`), so it plays in the evaluator's play loop and in the `rsi_curriculum`
wrapper's opponent seats, but the agent behind it never holds the env:

- the seat builds a **public view** of the market for its own seat (`view.py`): the book, the
  tape, the clock and its own account, never the hidden fundamental or another trader;
- the agent answers with an **intent** (`intents.py`), a small JSON object the seat validates
  and turns into a gym-CDA action, drawing the order size itself and enforcing a hard
  inventory limit;
- the agent runs in a **child process** spoken to by JSON lines (`transport.py`, `child.py`).

The modes:

1. `llm_step` (`seats.StepSeat`): a local LLM picks an intent every `act_every` steps.
2. `llm_stance` (`seats.StanceSeat`): a local LLM sets a stance every `every` steps; it takes
   effect `delay` steps later, always, and a fast rule (`stance.StanceRule`) trades on it.
3. `llm_bot` (`seats.BotSeat`): a Python bot written by a Claude Code thread (never by a local
   model), checked by a tighter guard (`botguard.py`) and run in a sandboxed child with a
   per-step time budget. The first batch is in `bots/`, vetted into `bots/manifest.json` by
   `fingerprint.py`.

Reproducibility of modes 1 and 2 comes from transcripts (`transcript.py`), not from the model:
every answer is stored under sha256(model digest, prompt version, prompt), and a replay run
must find every prompt there. The local backend is Ollama on the loopback (`backends.py`);
API backends are refused unless `allow_api` is set, and even then they are not wired.

Nothing here changes the frozen evaluator. `harness.py` scores an external seat through the
evaluator's own play loop, and its records say `official: false`.
"""
