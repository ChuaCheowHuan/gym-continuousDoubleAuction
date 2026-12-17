# cda_rsi: history

`cda_rsi` was a separate repository, [ChuaCheowHuan/cda_rsi](https://github.com/ChuaCheowHuan/cda_rsi), until it was
merged into this one under `packages/cda_rsi/` with its full commit history.

- `commit-map.csv`: every original commit ID and the ID it has here (git filter-repo).
  Commit messages had `#N` rewritten to `cda_rsi#N`, which refers to the files below.
- One file per issue (`ISSUE-N.md`) and pull request (`PR-N.md`), exported with `gh` on 2026-12-17:
  description, comments, reviews and inline review comments. Links to other issues, PRs and commits
  of the merged repositories point at the exported files and the rewritten commit IDs.

| Item | State | Title |
|---|---|---|
| [PR 1](PR-1.md) | merged | Add the RSI research plan |
| [PR 2](PR-2.md) | merged | Plan: test research results on live trading data |
| [PR 3](PR-3.md) | merged | Plan: algorithm choice at L0, compute options, LLMs, IBKR and the trading-system goal |
| [PR 4](PR-4.md) | merged | Phase 0: frozen evaluator, seed noise floor, live recorder |
| [PR 5](PR-5.md) | merged | Evaluator: charge the taker fee on a short's close, and re-freeze |
| [PR 6](PR-6.md) | merged | Phase 1: replay converters, bundled BTC sample, and the gate |
| [PR 7](PR-7.md) | merged | Evaluator: add the exogenous market (panel v2, re-frozen) |
| [PR 8](PR-8.md) | merged | Docs: noise-floor re-measure cancelled; Phase 0 figure as stand-in |
| [PR 9](PR-9.md) | merged | Phase 2: PSRO league and regime curriculum |
| [Issue 10](ISSUE-10.md) | closed (completed) | Phase 2 report: min_detectable gets the comparison count as alpha |
| [PR 11](PR-11.md) | merged | Phase 3: L2 learner loop for method selection at equal compute |
| [PR 12](PR-12.md) | merged | Phase 3 docs, and where the smoke run stopped |
| [PR 13](PR-13.md) | merged | RSI Phases 4 to 7 (build only) |
| [PR 14](PR-14.md) | merged | Phase 2 report fix (#10); Phase 3: flag untrained runs, add a SAC arm |
| [PR 15](PR-15.md) | merged | Docs: README's Phase 3 names the SAC arm and untrained-run rule |
| [PR 16](PR-16.md) | merged | Plan: add five RSI loops (architecture search, calibration, evaluator hardening, live feedback, risk and execution) |
| [PR 17](PR-17.md) | merged | Phase 1b: calibrate the simulator to recorded books |
| [PR 18](PR-18.md) | merged | Phase 5b: evaluator hardening loop (plan 7.1.3) |
| [PR 19](PR-19.md) | merged | Phase 3b: architecture search inside PBT's budget |
| [PR 20](PR-20.md) | merged | Phase 5c: risk and execution overlay, tuned with the alpha frozen |
| [PR 21](PR-21.md) | merged | Evaluator: seat the Phase 5c overlay (re-frozen) |
| [PR 22](PR-22.md) | merged | Phase 6b: live feedback into the curriculum (build only), and a docs audit |
| [Issue 23](ISSUE-23.md) | open | Phase 4: candidate guard bypasses let a candidate read and write any file, the evaluator included |
| [Issue 24](ISSUE-24.md) | closed (completed) | Guard: refuse the bypasses found (torch.os, from-imports, file readers, dunder defs) and add them to the red team |
| [Issue 25](ISSUE-25.md) | closed (completed) | Sandbox: allowlist the child's environment and pin the evaluator digest at loop start |
| [Issue 26](ISSUE-26.md) | open | Decide the OS-level isolation for Phase 4 candidate runs |
| [Issue 27](ISSUE-27.md) | closed (completed) | Risk manager: a modify skips the order-size, position and rate limits |
| [Issue 28](ISSUE-28.md) | closed (completed) | Ledger drops a second identical partial fill, leaving cash wrong |
| [Issue 29](ISSUE-29.md) | closed (completed) | Architect prompt passed on the command line crashes the Phase 4 loop past 128 KiB |
| [Issue 30](ISSUE-30.md) | closed (completed) | Phase 2 and 4 reports still use the placeholder noise floor; the exogenous re-measure is done |
| [Issue 31](ISSUE-31.md) | closed (completed) | Decide which noise floor the Phase 2 report uses, and when |
| [Issue 32](ISSUE-32.md) | closed (completed) | Read the noise floor from a report file in Phase 2 and 4, and record the re-measure |
| [Issue 33](ISSUE-33.md) | closed (completed) | gym-CDA requirement resolves from PyPI, where the name is unregistered |
| [PR 34](PR-34.md) | merged | Review cleanup: trim duplicated tests, record the noise floor, update docs |
| [Issue 35](ISSUE-35.md) | closed (completed) | Evaluator patch diffs use backslash paths on Windows, so git apply rejects them |
| [Issue 36](ISSUE-36.md) | closed (completed) | Phase 4 sandbox runs without its limits on Windows (preexec_fn unsupported) |
| [PR 37](PR-37.md) | merged | docs: noise floor under digest 7aae8b36 and the partial Phase 2 run |
| [PR 38](PR-38.md) | merged | Plan: diagram of how the levels and loops fit together |
| [PR 39](PR-39.md) | merged | Plan: mark the five loops in the levels-and-loops diagram |
| [PR 40](PR-40.md) | merged | docs: record the PC measurement runs (Phase 2, 5b, 5c, 3b) |
| [PR 41](PR-41.md) | merged | Evaluator: score lstm modules (Module seat keeps recurrent state), re-freeze 88bf31f6 |
| [PR 42](PR-42.md) | merged | Sanity gate: no loop above L0 until an agent beats passive and random |
| [PR 43](PR-43.md) | merged | Priorities plan code: baselines, L0 arms, warm start, mispricing head, seed plan (no runs) |
| [PR 44](PR-44.md) | merged | Evaluator: training order sizes and a trade tape (Approvals 2, 3) |
| [PR 45](PR-45.md) | merged | Evaluator: baselines are official seats (Approval 1) |
| [PR 46](PR-46.md) | merged | Watchdog and resumable runner for long runs; Windows fixes (#35, #36) |
| [PR 47](PR-47.md) | merged | Record PC measurements: speed bench, P1 baselines, L0 arms (all fail look 1) |
| [PR 48](PR-48.md) | merged | Panel v4 (edge and no-harm markets), calibrated gate, L0 arms A3/A4 |
| [PR 49](PR-49.md) | merged | Fix the guard bypasses, sandbox env, risk modify, ledger dedup and architect prompt (#24 #25 #27 #28 #29) |
| [PR 50](PR-50.md) | merged | Record L0 arms A3 and A4 under panel v4 (both fail look 1) |
| [PR 51](PR-51.md) | merged | L0 arms A5 and A5n: charge the position against the book every step |
| [PR 52](PR-52.md) | merged | Record L0 arm A5 under panel v4 |
| [PR 53](PR-53.md) | merged | Point at gym-CDA's repository through a gymcda extra, not its PyPI name (#33) |
| [PR 54](PR-54.md) | merged | Evaluator: seats share the final book pro rata; re-freeze (gym-CDA #394) |
| [PR 55](PR-55.md) | merged | A5 + 20-lot cap passes seed-plan look 2 |
| [PR 56](PR-56.md) | merged | A5 + 20-lot cap fails the sealed test split |
| [PR 57](PR-57.md) | merged | Panel v5: dial markets, fresh test split with roles, dial-market L0 arms |
| [PR 58](PR-58.md) | merged | L0 results report: seed plan and gate for D0/D1/D2 |
| [PR 59](PR-59.md) | merged | Read the noise floor from a report file (#32) |
| [PR 60](PR-60.md) | merged | D0, D1, D2 under panel version 5: results |
| [PR 61](PR-61.md) | merged | D3 and D3s: fine-tuning anchored to the cloned predictor (rsi_anchor) |
| [PR 62](PR-62.md) | merged | D4: anchor to the clone only in markets with information |
| [PR 63](PR-63.md) | merged | D5: charge inventory held near the end of no-information markets (rsi_flatten) |
| [PR 64](PR-64.md) | merged | L0 arm D6: pure RL with a book-only self-supervised head (+ D6-noaux) |
| [PR 65](PR-65.md) | merged | Lock Phase 4 to scripted LLMs until candidate isolation exists |
| [PR 66](PR-66.md) | merged | Recorder: Binance gap resync, Kraken depth fix, disk guard, any-venue converter, Windows runbook |
| [PR 67](PR-67.md) | merged | LLM agents M1+M2: external seat, transcripts, 21 Claude-written bots |
| [PR 68](PR-68.md) | merged | D7: market activity from the tape as a policy input (rsi_activity), D7q fallback |
| [PR 69](PR-69.md) | merged | Noise floor from an L0 arm's seeds (from-curve, #30) |
| [PR 70](PR-70.md) | merged | Record the D arms' noise floor (closes #30) |
| [PR 71](PR-71.md) | merged | Arms ledger and a fresh-seed replication before the sealed test |
| [PR 72](PR-72.md) | merged | Results: L0 arms D3, D4, D5 and D7 under panel v5 |
| [PR 73](PR-73.md) | merged | D8: order-flow features with a 16-step memory in the module |
| [PR 74](PR-74.md) | merged | Results: L0 arms D6, D6-noaux and D7q (all fail look 1) |
| [PR 75](PR-75.md) | merged | Arm D9: the panel's bots in the no-information markets |
| [PR 76](PR-76.md) | merged | Arms ledger: add D8/D9 from their l0 reports, and a scoring runbook |
| [Issue 77](ISSUE-77.md) | closed (completed) | Phase 4 sandbox: the default file-size cap kills Ray at startup, so every candidate run fails |
| [PR 78](PR-78.md) | merged | OS-level isolation for LLM-written code (bwrap, WSL2, Docker); fix Ray vs the file cap |
| [PR 79](PR-79.md) | merged | Results: L0 arm D8 and its ledger entry |
| [PR 80](PR-80.md) | merged | Results: L0 arm D9 and its ledger entry |
| [PR 81](PR-81.md) | merged | Results: D8's per-cell table and curve |
| [PR 82](PR-82.md) | merged | Results: D9's no-harm diagnostic |
| [PR 83](PR-83.md) | merged | Arm D10: D9 with a ten-times end charge in the no-information markets |
| [PR 84](PR-84.md) | merged | Results: L0 arm D10 and its ledger entry |
| [PR 85](PR-85.md) | merged | Results: D10 with the 20- and 50-lot position caps |
| [PR 86](PR-86.md) | merged | Add the L2 search from D9 (50-lot cap, gate-shaped fitness, privileged critic) |
| [PR 87](PR-87.md) | merged | Record L2 search S1; continue it as S2 |
| [PR 88](PR-88.md) | merged | Record L2 search S2 (no candidate; RL-only stop rule reached) |
| [PR 89](PR-89.md) | merged | L2 search S3: a fitness that does not reward going flat |
| [PR 90](PR-90.md) | merged | Record L2 search S3 (no candidate; third RL-only miss) |
| [PR 91](PR-91.md) | merged | L2 search from D5: anchor off with a strict check, plus a from-scratch twin (S4, S4c) |
| [PR 92](PR-92.md) | merged | L2 search: fix the state write racing the training threads |
| [PR 93](PR-93.md) | merged | Results: L2 searches S4 and S4c |
| [PR 94](PR-94.md) | merged | The gated predictor seat (re-freeze) and its CMA-ES search, G1 pre-registered |
| [PR 95](PR-95.md) | merged | G1: widen the position-cap range to 5-200 (Huan's choice), re-plan |
| [PR 96](PR-96.md) | merged | Commit the RSI experiment skills (docs only) |
| [PR 97](PR-97.md) | merged | Results: G1, the gated predictor's search (no candidate, no-harm 0.0011% short) |
| [PR 98](PR-98.md) | merged | Results: the 7 Dec hand gate replicates on fresh seeds (4 of 5), ledger ready |
| [PR 99](PR-99.md) | merged | Results: the 7 Dec hand gate passes the sealed test split |
| [PR 100](PR-100.md) | merged | Results: stress test of the 7 Dec hand gate |
| [PR 101](PR-101.md) | merged | Results: a size-free predictor behind the hand gate |
| [PR 102](PR-102.md) | merged | Panel v6: equal-size informed orders, size-free flow features, fresh sealed test |
| [PR 103](PR-103.md) | merged | Pin the gymcda extra to gym-CDA with size_mode (PR 417) |
| [PR 104](PR-104.md) | merged | Results: panel v6 baselines and size-free candidates C1, C2 |
| [PR 105](PR-105.md) | merged | G2: gate search for the size-free C1 model (pre-registered) |
| [PR 106](PR-106.md) | merged | Results: G2 passes panel v6 validation and replicates 5 of 5 |
| [PR 107](PR-107.md) | merged | Results: stress test of G2 (validation only) |
| [PR 108](PR-108.md) | merged | G3: gate search that aims inside the no-harm margin (tune_sets, fitness_margin) |
| [PR 109](PR-109.md) | merged | Results: G3 holdout passes but does not replicate (1 of 5) |
| [PR 110](PR-110.md) | merged | Signal-aware unwind for gated_predictor (re-freeze) + pre-registered U1 |
| [PR 111](PR-111.md) | merged | Results: U1 fails replication 4/5 (no-harm fixed, edge thin) |
| [PR 112](PR-112.md) | merged | Docs: where the work stands (2026-12-13) |
| [PR 113](PR-113.md) | merged | Docs: add what the design docs held that the repo did not |
| [PR 114](PR-114.md) | merged | Phase A and stage 1 of the pure-RL roadmap (built, not run) |
| [PR 115](PR-115.md) | open | docs: record the stage 1 result (did not pass) |
