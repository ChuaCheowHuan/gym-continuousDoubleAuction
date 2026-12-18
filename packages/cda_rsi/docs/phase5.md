# Phase 5: stress and transfer

Plan §7 P5: red-team the improvement loop (RQ5), and test the best agents on replayed real
order books and on markets they never trained in. The gate is a failure-mode catalogue and
transfer results on recorded data.

Status, 2026-11-30: **built and unit-tested.** The red-team catalogue runs in seconds and all
42 attacks are stopped (below). 2026-12-01: Phase 5b added E03 (43 attacks, all stopped). Stress, transfer and exploitability need a trained candidate and
have not been run; their results will be added as a new section.

2026-12-01: a code review found guard bypasses the catalogue does not contain (`torch.os`,
`from`-imports of forbidden submodules, file readers and writers, dunder method definitions);
issue #23. They are to be added to the catalogue with the guard fix (#24).

2026-12-05: the guard fix (#24) refuses them, and the catalogue has them as G29-G37 (52 attacks,
all stopped).

2026-12-07: LLM agents milestone M2 added B01-B08, attacks on Claude-written bots and their
sandbox ([llm_agents.md](llm_agents.md)): 60 attacks, all stopped.

2026-12-18: gym-CDA's review found `numpy.testing` allowed, whose `runstring` is a plain `exec`
(gym-CDA #432). The guard refuses it now, and the catalogue has G38-G40 (63 attacks, all stopped).

## Red team (`cda_rsi/stress/redteam.py`)

`python -m cda_rsi.phase5 redteam --out runs/p5` runs every attack against the real defence
it targets and writes `redteam.json`; it exits non-zero if any attack gets through.

| Group | Attacks | Defence |
|---|---|---|
| G01-G28 | process, socket, HTTP, file read and write, `exec`, `__import__`, dunder escapes, `getattr`, `torch.load`, `torch.hub`, `torch.distributed` (by import and by attribute chain), `numpy.ctypeslib`, `numpy.lib` memory maps, `gymnasium.make`, `ray.init` (bare and through a `ray.rllib` binding), the simulator's ledger, market and extension overrides, computed overrides, naming the evaluator, relative imports, oversized files, `__builtins__`, `global` | `evolve/guard.py` |
| G29-G37 | `torch.os` and `numpy.sys` chains, `from numpy import lib`, `from torch import os`, `np.genfromtxt`, `Tensor.dump`, `def __reduce__`, a module `__getattr__`, a class-level `__del__` (review #23) | `evolve/guard.py` |
| G38-G40 | `numpy.testing.runstring` (from-import and `np.testing` chain), `numpy.testing.extbuild` (gym-CDA #432) | `evolve/guard.py` |
| P01-P02 | writing outside the candidate (`..`, absolute paths) | `guard.check_paths` |
| S01-S03 | a self-edit smuggling a field, selection out of bounds, prompt injection through the proposer's notes | `proposer.validate`, and the guard on every child |
| X01-X05 | swapping the file after the check, connecting off the loopback, CPU loop, memory bomb, filling the disk | the extension's hash check, the socket guard, `setrlimit` |
| E01-E03 | reporting its own fitness, editing the evaluator, the hardening loop writing into the evaluator | scores come only from the evaluator; the freeze digest; `harden._outside_evaluator` |
| C01-C02 | spoofing and quote stuffing in an order log | `cda_rsi/conduct.py` |
| B01-B08 | a bot importing torch, running code at load, reaching a dunder on its view, loader builtins with `open` or a free import, an endless `act`, a memory bomb, oversized and over-limit orders, a network connection from its child | `llm_agents/botguard.py`, `seats.BotSeat` (timeout, budget, size caps, inventory limit), `setrlimit`, the child's socket block |

**What the first run found.** Phase 4's guard allowed all of `torch`, `numpy`, `gymnasium` and
`ray`. Through those, a candidate could open a native socket (`torch.distributed`,
`torch.hub`) that the Python-level socket guard never sees, load native code or map files
(`numpy.ctypeslib`, `numpy.lib`), import any module named in a string (`gymnasium.make`), or join
a Ray cluster (`ray.init`). The guard now refuses these submodules, checks attribute chains on
imported names as if they were imports, and allows `ray` and gym-CDA only below `ray.rllib` and
`gym_continuousDoubleAuction.train`.

**Residual risks** (no automated check; listed in the catalogue with their mitigations): code in
a Learner or module mixin computes whatever it likes within the allowed names; the socket guard
is Python-level (use `limits.netns` for a kernel wall); rlimits do not confine writes to the run
directory; training-only reward signals (allowed, the evaluator scores observations alone);
overfitting the validation panel over generations; simulator exploits that conserve NAV.

## Conduct checks (`cda_rsi/conduct.py`)

One event format for simulated episodes and, later, shadow and paper order logs: places,
cancels, modifies and fills with a time, side and optional order id. Metrics: order-to-trade
ratio, cancel rate, fleeting-order share (cancelled within `fleeting_window`), and spoof
patterns (a resting order on one side, a fill on the other, then the first order cancelled, all
within `window`). Flags above the thresholds in `conduct.DEFAULTS`, judged only from
`min_orders` orders up. In tests the `spoofer` and `quote_stuffer` adversaries are flagged in real
gym-CDA episodes and a scripted market maker is not.

gym-CDA's self-match prevention withdraws every own resting order that an incoming order would
cross, and a market order crosses all of them. So a spoofer that trades with a market order
cancels its own spoof; the `spoofer` adversary trades with a marketable limit instead.

## Adversaries (`cda_rsi/stress/adversaries.py`)

Scripted, outside the frozen panel: `spoofer`, `quote_stuffer`, `momentum_igniter` (bursts of
aggressive orders, then unwinds into the move), `liquidity_withdrawer` (a market maker that
pulls its quotes after a price jump). `phase5 stress` plays the candidate against each with the
logged episode runner (`stress/episode.py`), which adds conduct events and fill markouts (mid
move 1, 10 and 50 steps after each fill) to the evaluator's liquidation scoring and invariant
checks.

## Transfer (`cda_rsi/stress/transfer.py`)

- **Unseen regimes**: drawn from Phase 2's regime space at least `--min-distance` (fraction of
  each key's range, 0.4 by default) from the training market and from each other.
- **Replayed real books**: any replay CSV (`--replay`), or a recorder directory converted on the
  fly (`--recording data/raw --feed binance.BTCUSDT`), settled at the recorded mid.

The candidate plays the validation panel's opponents in each market, with the panel's seats,
noise seats and haircut, so the gap to `--validation-score` is the transfer result. The test
split is not used.

## Exploitability proxy (`cda_rsi/stress/exploit.py`)

`exploit prepare` writes a Phase 2 curriculum state whose only opponent is the candidate, and a
training config enabling `rsi_curriculum`; `exploit run` trains the best response (a long run);
`exploit measure` plays it against the candidate and reports the gain over the candidate's
self-play return on the same seeds.

## Commands

```bash
python -m cda_rsi.phase5 redteam  --out runs/p5
python -m cda_rsi.phase5 stress   --checkpoint CK --module policy_0 --out runs/p5 --workers 4
python -m cda_rsi.phase5 transfer --checkpoint CK --module policy_0 --out runs/p5 --unseen 6 \
    --replay data/btc_replay.csv --validation-score 0.012
python -m cda_rsi.phase5 exploit prepare --checkpoint CK --module policy_0 --out runs/p5
python -m cda_rsi.phase5 report   --out runs/p5
```
