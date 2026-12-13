# LLM agents in the market (milestones M1 and M2)

LLM agents get one seat protocol that serves all three modes, so they can sit beside RL agents
and scripted bots as training opponents, and be scored as candidates. Code: `cda_rsi/llm_agents/`.
Plan: the LLM agents plan (2026-12-07) and the project guide; Huan's decisions: modes 1 and 2
run on a local model, each configurable for evaluation, training or both; mode 3 bots are written
only by Claude Code threads, never by a local model; no API call without Huan's OK.

Nothing here changed the frozen evaluator (digest `25f2d3f7` when M1 and M2 were built; the
digest has since moved for other reasons, now `a3113ee5`) or the panel. Training opponents
need no evaluator change; official candidate scores wait for milestone M6 (the evaluator learns
the external seat kind, one re-freeze Huan approves). Until then candidates get **unofficial**
scores (`harness.py`), never used to accept anything.

## The seat

```
evaluator play loop / rsi_curriculum wrapper
        │ act(env, index, obs)
        ▼
  ExternalSeat ── public view (book, tape, clock, own account) ──► child process (JSON lines)
        ▲                                                         │  bot: Bot.act(view)
        └── intent {"action", "order", "ticks", "offset", "size"} ◄┘  llm: local model
  seat validates the intent, draws the size, enforces the inventory limit -> gym-CDA action
```

| Mode | Kind | The agent | Calls per 512-step episode | Fallback |
|---|---|---|---|---|
| 1 | `llm_step` (`StepSeat`) | a local LLM picks an intent every `act_every` steps | 512 / `act_every` | pass |
| 2 | `llm_stance` (`StanceSeat`) | a local LLM sets `{"bias", "half_spread", "max_inventory"}` every `every` (64) steps; it takes effect `delay` (8) steps later, always; `stance.StanceRule` trades on it | 8 | keep the last stance |
| 3 | `llm_bot` (`BotSeat`) | a Python bot written by a Claude Code thread | 0 | pass |

- **The view** (`view.py`): book levels and own orders in ticks from the mid, the newest 16
  prints (signed size, distance, age, own), position, cash, steps left, the seat's limits. It is
  built in the seat's process from public parts of the env only; `tests/test_llm_agents.py`
  builds it through an env proxy that raises on anything else. The agent never holds the env,
  so it cannot read the hidden fundamental the way the panel's scripted seats can.
- **Sizes** (`intents.to_action`): every training opponent and every bot has its contracts drawn
  uniformly from 1 to the cap, as gym-CDA's noise traders draw theirs (1 to 10); a candidate
  (`sizes: "asked"`) has its asked size clipped to the cap. The cap is the seat's largest order,
  never above the noise traders' 10 (market) and 20 (limit): 5 and 11 at the panel's sizes. No
  LLM opponent adds a size tell.
- **Inventory**: an order past `max_position` (60) is cut to the room left or becomes a pass.
- **Fallbacks**: a timeout (mode 1: 2 s, mode 2: 10 s), an answer that is not a valid intent or
  stance, or a bot error. A run with more than 5% fallbacks says `invalid`. A model server that
  cannot be reached raises `BackendDown` and the run stops.

## Reproducibility: transcripts

Every LLM answer is stored under sha256(model digest, prompt version, prompt) (`transcript.py`).
`record` asks the model for new prompts and reuses stored answers; `replay` must find every
prompt (a miss stops the run) and starts no model at all. The simulator is deterministic given
the actions, so a replay reproduces the score exactly. A candidate's identity is the model
digest, `prompts.PROMPT_VERSION` and the transcript hash. Training records transcripts for audit
and never replays them.

## Backends

`backends.py`: `ollama` on the loopback only (`/api/chat`, the answer constrained to the JSON
schema, temperature 0, a fixed seed); any other host is refused. `fake` backends (`FAKES`) for
tests. `deepseek`, `claude` and `openai` are refused unless `allow_api` is set, and are not wired
even then.

## Mode 3: the bots

A bot is one module with `class Bot` (`reset(seed)`, `act(view) -> intent`). Two walls:

1. **The guard** (`botguard.py`): Phase 4's checks (calls, attributes, dunders, names) plus a
   tighter import list (math, numpy, collections, dataclasses, typing) and a top level of only
   imports, classes, functions and constants. It loads with reduced builtins (no `open`, `exec`,
   `getattr`, `print`) and an import that admits only those modules.
2. **The child** (`seats.BotSeat`, `child.py`): no network (not even the loopback), POSIX
   resource limits (2 GB of memory, a 1 MB file cap), the allowlisted environment of #25, a
   per-step budget of 1 ms on average and 50 ms at most. An over-budget step passes; 10 of them,
   a timeout or a crash disqualify the bot for the run. With the `process` backend the seat refuses to
   start a bot on Windows (no resource limits). The setting `bot.isolation` (2026-12-08,
   [docs/isolation.md](isolation.md)) runs the child under bubblewrap, bubblewrap in WSL2, or
   Docker instead. There the bot file is read-only, nothing is writable but a private `/tmp`,
   there is no network, and the limits are applied inside, so bots can play on a Windows PC.

Phase 5's red team has eight new attacks on these walls (B01-B08 in
`cda_rsi/llm_agents/redteam.py`, part of `stress/redteam.ATTACKS`); all are stopped.

### The first batch (2026-12-07)

21 bots in `cda_rsi/llm_agents/bots/`, written by a Claude Code thread, in 7 families:
market making (`mm_skew`, `mm_touch`, `mm_imbalance`, `mm_ladder`, `mm_fade_flow`,
`stale_requoter`), trend (`trend_ema`, `trend_breakout`, `trend_flow`, `trend_upticks`), mean
reversion (`revert_zscore`, `revert_burst`, `revert_tape`), book (`book_taker`, `book_thin_side`,
`book_small_queue`, `book_spread_improver`), inventory (`inv_accumulate`, `inv_target`), tape
(`tape_burst_follow`) and noise (`noise_mixed`). None reads print sizes, so none follows the
informed trader's large prints.

### Vetting (`fingerprint.py`)

Each bot plays 8 seeded episodes in the panel's training market (the dial market) in seat 0,
beside `mm_tight`, `momentum_fast`, a random seat and the two noise seats. Its fingerprint: trade
rate, maker share, the shares of pass, market, limit and cancel steps, mean |position| as a share
of its limit, and the correlation of its traded side with the mid's move 4 and 16 steps later. A
bot is rejected when the guard refuses it, it is disqualified or falls back on more than 5% of
steps, it never trades, it loses more than twice the random seat (or 0.2%), or its fingerprint is
within 0.05 (root-mean-square) of a bot accepted before it.

Result of the first batch: **21 of 21 accepted** (M2's go check: at least 12 of 20), in
`bots/manifest.json` with each bot's sha256, family, fingerprint and returns. Mean returns ran
from -0.18% to +0.02% per episode against a random seat's -0.04% to -0.07%; these are fingerprint
runs, not scores.

```bash
python -m cda_rsi.llm_agents check-bot path/to/bot.py   # the guard only
python -m cda_rsi.llm_agents vet                        # all bots -> bots/manifest.json (~3 min)
python -m cda_rsi.llm_agents score --spec spec.json --opponents mm_tight --regimes base --episodes 1
```

## Training and evaluation settings (`config.py`)

| Setting | Default | Meaning |
|---|---|---|
| `step.use`, `stance.use`, `bot.use` | `both` | `eval`, `train` or `both`: where the mode may play |
| `step.train_share` | 0.02 | mode 1's share of opponent-seat draws in a curriculum state |
| `stance.train_share` | 0.25 | mode 2's share |
| `bot.train_share` | 0.5 | the bots' share (the `llm_bots` L0 part) |
| `step.act_every` | 1 | mode 1 decides every this many steps and repeats its intent between |
| `stance.every`, `stance.delay` | 64, 8 | mode 2's call interval and fixed delay |
| `*.timeout_s` | 2, 10, 2 | per-call timeout of modes 1, 2 and 3 |
| `*.max_fallback_share` | 0.05 | above it a run is `invalid` |
| `bot.budget_mean_ms`, `bot.budget_max_ms`, `bot.max_overruns` | 1, 50, 10 | a bot's time budget |
| `bot.limits` | 4 h CPU, 2 GB, 1 MB | the bot child's resource limits |
| `bot.isolation` | `{"backend": "process"}` | the bot child's OS-level isolation (`cda_rsi.isolation` settings; [docs/isolation.md](isolation.md)) |
| `max_position` | 60 | every seat's hard inventory limit |
| `backend` | `ollama` on 127.0.0.1:11434, `allow_api` false | the model server |

In training, external seats are `rsi_curriculum` members (`curriculum.add_members`, kinds
`llm_bot`, `llm_step`, `llm_stance`): the wrapper keeps one seat (one child) per opponent seat and
member for the run. The L0 part `llm_bots` (`--add llm_bots`) puts the vetted bots in half of the
opponent seats of any arm, for milestone M3 (an arm with the bots against the same arm without).

## What is next

M0 (benchmark a 4B and an 8B local model) needs the PC's GPU after D5; M3 (a D arm trained
with the bots against the same arm without, and unofficial scores of each bot) needs PC runs; M4
and M5 run modes 2 and 1 on the local model; M6 is the evaluator change.

**Mode 3 rounds** (Huan approved, 2026-12-07). Bots are written only in a Claude Code thread,
never on a timer. The first batch was made once (21 bots, vetted); a D arm trained against them
must improve no-harm before any further round. Later rounds run only on a trigger (a new
candidate passes the gate, or a new panel version), about once per training round, and each
round needs Huan's OK first.

**Still open for Huan** (the plan's recommendations in brackets): the OS isolation backend for
bot seats on the PC [WSL2, else Docker; `docs/isolation.md`]; the local model for overnight
mode 1 [a 4B model]; the size-tell ablation with the informed trader's `max_size` 10 [report
only]; when M6 re-freezes the evaluator [only after a bot or LLM seat passes on unofficial
scores]; LLM bots in a panel [a later panel version: version 6 went live on 2026-12-12 without
them]. Phase 4 (real LLMs as the improver) stays locked until L0 to L2 are done and Huan
approves.
