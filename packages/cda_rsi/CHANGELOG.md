# Changelog

What each merged pull request added, in order. The phase pages in `docs/` describe the current
code; this file records when each piece arrived. Results live in the phase pages, as new sections,
never rewritten (CLAUDE.md rule 6).

## Unreleased

- **Local PC run paths moved inside `gym-continuousDoubleAuction/runs`.** The queue example,
  watchdog default and runner instructions follow the relocated folder. The separate historical
  results below record the paths used at that time. Training remains paused.
- **The two cloning tests in `tests/test_l0.py` seed torch before building their module.** Its initial
  weights came from torch's global generator, so they depended on the tests that ran first, and
  `test_cloning_learns_where_a_limit_order_sits` failed about one run in nine (23 of 200 unseeded
  inits ended at or below its 0.9 threshold; CI hit 0.852). Seeded, it scores 0.917 on Linux and
  Windows.
- **pyflakes is pinned (4.1.0)** in the `dev` extra and in CI, as in cda_cbp, so a pyflakes release
  cannot change what lint reports; CI installs torch at the version gym-CDA's lock file pins.
- **docs/runner.md builds the PC's venv with `tools/dev_env.py --torch cu132`** (gym-CDA's
  one-venv script) instead of a twelve-line PowerShell recipe.
- **cda_rsi has CI.** `.github/workflows/cda_rsi.yml` runs the rule-4 checks on Linux against the
  gym-CDA of the commit under test, with cda_jepa, cda_cbp and cda_disco_rl installed from it, when
  this package, one of those, `.gitmodules` or gym-CDA's own code changes. `tests/test_ci.py`
  checks it. Its first run found that `test_bwrap_stops_the_23_escape_end_to_end`
  checked a write inside the sandbox, which succeeds when the mounted sources sit under the home
  directory; it now checks that the host's home and /tmp are untouched.
- **The PC runs from the gym-CDA checkout and its `.venv`.** `rsi_src`, `rsi_venv` and `rsi_runs` are
  retired: `run_queue.ps1`, `register_task.ps1` and `queue.example.json` default to
  `gym-continuousDoubleAuction\.venv` and `packages\cda_rsi`, outputs go to `gym_CDA\runs`, and
  docs/runner.md says how the venv (gym-CDA and all four packages) is built. The run watchdog that
  ran on the PC since 2026-12-10 is `scripts/windows/rsi_watchdog.py` (with
  `register_watchdog.ps1` and `tests/test_watchdog.py`). The development install takes cda_rsi from
  `packages/cda_rsi` and clones with `core.autocrlf=false`, which the evaluator's byte check needs.
- **This package lives in gym-CDA's repository, under `packages/cda_rsi`** (gym-CDA PR 420),
  with its history. The install commands name `git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_rsi`,
  links to the other packages are relative, and the recorder clones gym-CDA and runs from
  `packages/cda_rsi`.
- **Stage 1 result** (2026-12-13, run on the PC): did not pass, 0 of 3 S1 seeds (2 needed),
  0 of 3 S1c. S1 trades and leans the way the mid moves (lean-move 0.22-0.27) but does not hold
  toward the mispricing (pos-gap about 0); evaluation returns -0.002% to -0.091%.
  [docs/stage1.md](docs/stage1.md#results).
- **Phase A and stage 1 of the pure-RL roadmap** (2026-12-13, built, not run). Five gym-CDA
  extensions in `cda_rsi/l0/`: `rsi_fundreward` (reward at the fundamental every step with the
  ramped order charge Huan chose), `rsi_takeonly` (pass / market buy / market sell only),
  `rsi_posscale` (position in lots and time left as inputs), `rsi_mirror` (buy/sell mirror loss)
  and `rsi_headlog` (what the policy leans toward, logged per iteration). `cda_rsi/stage1.py`
  runs the reward check, arms `S1` and control `S1c` in the dial market at lag 16 against idle
  seats, the stop rule, the evaluation and the report; plan and queue in
  `docs/results/stage1_20261213/`. [docs/stage1.md](docs/stage1.md).
- **Docs: what the design docs said that the repo did not** (2026-12-13). Panel version 6's
  unbuilt champion rule and its five decisions in [docs/evaluator.md](docs/evaluator.md); the
  gate design's link and remaining risks in [docs/gate_search.md](docs/gate_search.md); the mode 3
  round rule and the LLM plan's open decisions in [docs/llm_agents.md](docs/llm_agents.md).
- **Docs: where the work stands** (2026-12-13). README "Where it stands", plan §7.3 (results of
  every line of work so far and the open choices) and §12's later decisions; the PPO network
  inspection in [docs/l2_search.md](docs/l2_search.md) and the U2 refit check in
  [docs/gate_search.md](docs/gate_search.md), with their notes under `docs/results/`; the
  recorder's status; CLAUDE.md and the judge skill on panel version 6 (`a3113ee5`). Phase pages'
  "not run yet" lines in the README now say what ran.

- **Results: U1 fails, 4 of 5** (2026-12-12, cloud). Validation passed (+0.0466% / -0.0036%);
  fresh salts 11-15 at alpha 0.01: salt 14 misses (p 0.013). No-harm now held on all five
  (mean -0.0044%); edge on fresh seeds about +0.030%. Ledger `u1_unwind` fail, k = 5 on v6.
  [docs/gate_search.md](docs/gate_search.md).
- **Evaluator `a3113ee5`: `gated_predictor` takes `hold_ticks`**, a signal-aware end-of-episode
  unwind (off by default; existing seats play as before). U1 (G2 + flatten 32 + hold 1) is
  pre-registered for fresh-seed scoring, after a diagnosis that G2's no-harm loss is inventory
  sold at the end. [docs/gate_search.md](docs/gate_search.md).
- **Results: G3 does not replicate** (2026-12-12, Huan's PC). Holdout passed (edge +0.0564%,
  no-harm -0.0066%) but 1 of 5 fresh seed sets pass at alpha 0.0125, each failure on edge vs
  passive. The no-harm buffer worked (fresh-seed mean -0.0050%); the edge got noisier. Ledger:
  `gate_g3` fail, k = 4 on panel v6. [docs/gate_search.md](docs/gate_search.md).


- **`gate_search`: `tune_sets` and `fitness_margin`; G3 pre-registered** (2026-12-12). A point can
  be scored on several tuning seed sets (averaged), and the fitness can aim inside the no-harm
  margin. Earlier plans still check. G3: C1's model, aim -0.005%, 2 tuning sets, penalty 10.
  [docs/gate_search.md](docs/gate_search.md).

- **Results: stress test of G2** (2026-12-12, cloud, validation only). Settings ±25%: 12 of 16
  pass (rule 13); salts 101-105: 1 of 5 (rule 4); 20 bps taker fee passes; sizes 1-15 keep the
  edge (+0.051%) but miss no-harm by 0.0002%. Over 11 seed sets G2's no-harm averages -0.0090%
  (sem 0.0004%): a cost on the margin itself. [docs/gate_search.md](docs/gate_search.md).

- **Results: G2 passes and replicates** (2026-12-12, Huan's PC). C1's size-free model behind a
  CMA-ES-tuned gate: holdout edge +0.0466% (p 6e-4), no-harm -0.0084%; 5 of 5 fresh seed sets
  pass at alpha 0.0167. The first size-free candidate to pass panel v6 validation; `ledger ready
  gate_g2` holds. Sealed test not run. [docs/gate_search.md](docs/gate_search.md).

- **G2 pre-registered** (2026-12-12): the gate search for C1's size-free model on panel v6,
  no-harm penalty 10 (G1: 2), seed 20261214; plan and queue in `docs/results/gate_g2/`. Cloud
  smoke run passed end to end. Runs on the PC on Huan's typed go.
  [docs/gate_search.md](docs/gate_search.md).

- **Results: panel v6 baselines and size-free candidates C1, C2** (2026-12-12, cloud, validation
  only). C1 (size-free ridge behind the hand gate) earns +0.085% edge, +0.144% with equal-size
  informed orders, but fails no-harm (-0.078%, lost in the noise markets); C2 (refitted with noise
  markets) fails worse. The v5 hand gate still passes v6 validation on the tell cells alone. Ledger:
  `v6_c1`, `v6_c2`. The `gymcda` extra pins gym-CDA with PR 417 (PR 103).
  [docs/gate_search.md](docs/gate_search.md).

- **Panel version 6** (2026-12-12, Huan's approval of the design; evaluator re-frozen
  `e3236fbf` -> `57a4355c`, approved by merging). Each dial market also appears with equal-size
  informed orders (`_u`, gym-CDA's `informed_traders.size_mode` `uniform`, PR 417); two noise
  markets with a market maker and no informed trader are no-harm; a fresh sealed test (three
  untrained dial points with sizes 1 to 15, pro-rata with an 8 bps taker fee, a 2-tick noise
  market; three new opponents). `PublicView` adds `count_k` and `flow_norm_k`, which do not scale
  with order size; the predictor reads its model's features by name and `dataset.fit` takes a
  feature subset. Old models score exactly as before. Needs gym-CDA with PR 417.
  [docs/evaluator.md](docs/evaluator.md), [docs/baseline.md](docs/baseline.md).

- **Results: a predictor without the size tell** (2026-12-12, cloud, validation only). A ridge on
  flow and book features (no `large_*`) behind the hand gate passes the no-tell market (+0.213%
  fitted there, +0.147% fitted on both markets) but not panel v5 (+0.001%, +0.068% p 0.088): flow
  sums scale with order size and do not carry across. Panel v6 needs size-free flow features.
  [docs/gate_search.md](docs/gate_search.md).

- **Results: stress test of the hand gate** (2026-12-11, cloud, validation only). Robust to
  ±25% settings (9 of 10 pass; `min_prints` 0.9 fails no-harm), five more seed sets (5 of 5) and a
  20 bps taker fee; but with equal-size informed orders it never trades (edge 0; at threshold 0.5
  it loses 0.033%): the frozen predictor reads the simulator's size tell. Market orders top out at
  5 contracts at `mkt_max_size` 10. [docs/gate_search.md](docs/gate_search.md).

- **Results: the 2026-12-07 hand gate passes the sealed test split** (2026-12-11, cloud, Huan's
  typed OK). Pre-registered rule (`sanity_gate.decide`, alpha 0.05, no-harm within -0.01%):
  edge +0.0973% vs passive (p 0.017), +0.1303% vs random (p 0.0032), no-harm -0.0021%. Panel
  version 5's test split is spent for this phase.
  [docs/gate_search.md](docs/gate_search.md).

- **Results: the 2026-12-07 hand gate on fresh seeds** (2026-12-11, cloud). Validation gate pass
  under `e3236fbf` (edge +0.1302%, no-harm +0.0048%); on ledger salts 1-5 at alpha 0.003125 four
  pass and one (salt 2, edge +0.068%, p 0.005) does not separate; no-harm positive on all five.
  Ledger: arm `hand_gate_7dec` (pass, threshold picked in-sample) and its five replications;
  `ledger ready` says ready. [docs/gate_search.md](docs/gate_search.md).

- **Results: G1, the gated predictor's search** (2026-12-11, Huan's PC). No candidate: the best
  point's holdout had edge +0.1181% but no-harm -0.0111%, 0.0011% past the margin, so no
  replication ran. The gate cut the point's no-harm loss from -0.244% to -0.011%; the fitness's
  penalty of 2 let the search settle on the margin. Ledger entry `gate_g1` (fail, digest
  `e3236fbf`). [docs/gate_search.md](docs/gate_search.md).

- **Three Claude skills committed** (2026-12-11): `rsi-new-experiment`, `rsi-pc-run` and
  `rsi-judge-and-record` in `.claude/skills/`, copied from the versions Huan saved and corrected
  against the code (report and ledger commands, the runner's restart policy, digest `e3236fbf`).
  The repository copies are the source of truth. Docs only; no code changed.
- **G1's position cap widened to 5-200 contracts** (2026-12-11, Huan's choice after the smoke
  run: a 42-contract cap held the edge to +0.053% where the hand gate at 200 made +0.130%). The
  search starts from the hand gate exactly. G1's plan re-written before it ran.
  [docs/gate_search.md](docs/gate_search.md).

- **The gated predictor and its search** (2026-12-11, Huan's choice after S1-S4c). A new
  evaluator seat, `gated_predictor`: the frozen panel v5 predictor behind a public sit-out gate
  (other traders' aggressing orders per step over a window), a warm-up and a persistence filter;
  open, it plays exactly as `predictor`. Re-frozen: digest `e3236fbf` (existing seats score as
  before). `python -m cda_rsi.gate_search plan|run|report` searches its settings with CMA-ES on
  tuning seeds, scores the best once on the official validation episodes beside three references,
  and replicates a pass on fresh ledger salts. G1 is pre-registered in
  `docs/results/gate_g1/`. [docs/gate_search.md](docs/gate_search.md).

- **Results: L2 searches S4 and S4c** (2026-12-10, Huan's PC). Neither made a candidate. S4, from
  D5's clone, had +0.051-0.062% edge with the anchor on, but failed no-harm, and with the anchor off
  it fell to near-idle (edge at most +0.018%). Its from-scratch twin S4c ended closer to the bar
  than any search so far: +0.0292% edge with no-harm -0.0041%. Reports in
  `docs/results/l2_search_s4/` and `docs/results/l2_search_s4c/`,
  [docs/l2_search.md](docs/l2_search.md).

- **Fix: the L2 search's state write raced its training threads** (2026-12-10, found when S4's
  search process crashed once on the PC with "dictionary changed size during iteration"; the
  runner resumed it). Each worker now trains on its own copy of its member, so the main thread
  never serializes a dict another thread is changing.

- **L2 search from D5, with the anchor turned off and a from-scratch twin** (2026-12-10, Huan's
  choice after S3). New search settings `base_arm` (`"D9"` or `"D5"`), `warm_module`,
  `warm_digest`, `anchor_off_gen` and `paired_with`. From D5, members start from the predictor
  clone, anchored to it in the dial markets, with `anchor_coeff` and `bots_share` searched. The
  clone is pinned by digest, in the plan or at the first start. From `anchor_off_gen` every member
  trains without the anchor, and a candidate needs both full scores from anchor-free generations,
  checked in the run's config and its metrics. S4 (from D5, anchor off from generation 5) and its
  twin S4c (from D9, same settings and seed) are pre-registered in `docs/results/l2_search_s4/` and
  `docs/results/l2_search_s4c/`. [docs/l2_search.md](docs/l2_search.md).

- **Results: L2 search S3** (2026-12-10, Huan's PC). S3 found no candidate, the third RL-only miss in a
  row. The idle penalty kept members trading (11-46 trades per episode). Late members passed
  no-harm (-0.006% to -0.009%), but only with +0.015-0.020% edge; the best edge, +0.028%, failed
  no-harm at -0.027%. The report is in `docs/results/l2_search_s3/`,
  [docs/l2_search.md](docs/l2_search.md).
- **L2 search S3: a fitness that does not reward going flat** (2026-12-10, Huan's choice after S2).
  New search settings `min_trades` and `idle_penalty` (off by default): a module trading less than
  `min_trades` times per episode loses `idle_penalty`. S3's plan uses penalty 2, min_trades 5,
  idle_penalty 0.05%, no archive, starting from S1's final population; the candidate rule is
  unchanged. `docs/results/l2_search_s3/`, [docs/l2_search.md](docs/l2_search.md).
- **Results: L2 search S2** (2026-12-10, Huan's PC). S2 found no candidate: stop-rule miss 2 of 2, so
  the RL-only line ends. Its best full edge was +0.028%, with no-harm -0.022%. After that the
  population stopped trading (about 1 trade per episode) to escape the no-harm penalty. The report
  is in `docs/results/l2_search_s2/`, and there is a results section in
  [docs/l2_search.md](docs/l2_search.md).
- **Results: L2 search S1, and S2 continuing it** (2026-12-09, Huan's PC; Huan chose to continue
  S1). S1 found no candidate in 10 generations. Its best full score had edge +0.014% and no-harm
  -0.006%. The population converged on PPO+CBP and trades per episode fell from about 230 to 50.
  The report is in `docs/results/l2_search_s1/`. New search settings `start_from` and
  `start_sha256` start a search from a finished search's last generation. S2's plan (PPO and
  PPO+CBP, from S1) and its queue are in `docs/results/l2_search_s2/`.
  [docs/l2_search.md](docs/l2_search.md).
- **The L2 search from D9** (2026-12-09, Huan approved the full plan with a 50-lot cap). New
  `python -m cda_rsi.l0.search plan|run|report`: population-based training over D9's recipe
  (method incl. PPO+CBP and PPO+DiscoRL, privileged critic, learning rate, entropy, end charge,
  bots' share, no-information weight), with a gate-shaped fitness (edge minus 10 x the no-harm
  shortfall), two-stage scoring (screen, then full validation for the top 2), a diverse archive
  member, a pre-registered plan, and resume after any interruption. Two new extensions:
  `rsi_poslimit` (the evaluator's overlay as a 50-lot cap in training) and `rsi_privileged` (the
  critic sees the fundamental in training only). Search S1's plan and runner queue are in
  `docs/results/l2_search_s1/`. No evaluator change (digest 25f2d3f7); needs
  `pip install -e .` for the entry points. [docs/l2_search.md](docs/l2_search.md).
- **Results: L0 arm D10 under panel version 5** (2026-12-08, Huan's PC). The report, curve, cells and
  diagnostic are in `docs/results/l0_d10_20261208/`, there is a new section in `docs/l0.md`, and D10
  is in the arms ledger (panel version 5: 14 arms). D10 fails look 1. Its edge is +0.398% (p 0.065),
  but every row fails no-harm, and the stronger charge made positions larger in every market.
- **D10: a stronger end charge in the no-information markets** (2026-12-08, Huan's choice after
  D9's no-harm diagnostic). New L0 part `flatten_strong` (needs `flatten`) sets `rsi_flatten` to
  coeff 0.2 over the last 128 steps (0.02 over 64 before); arm `D10` (D9 + flatten_strong),
  control D9. No evaluator change (digest 25f2d3f7). [docs/l0.md](docs/l0.md).
- **Results: L0 arm D9 under panel version 5** (2026-12-08, Huan's PC). The verbatim report, the
  curve and the best-row cells are in `docs/results/l0_d9_20261208/`, and a new section is in
  `docs/l0.md`. D9 is added to the arms ledger. D9 fails look 1 (+0.016%, p 0.33), with no gain over
  D6-noaux (−0.004%). It stops the over-trading in the no-information markets (19 trades, 12 lots),
  and some of its modules reach +0.335% edge, but none of them also passes no-harm.
- **Results: L0 arm D8 under panel version 5** (2026-12-08, Huan's PC). The verbatim report is in
  `docs/results/l0_d8_20261208/`, and a new section is in `docs/l0.md`. D8 is added to the arms ledger
  (panel version 5: 12 arms). D8 fails look 1 with an edge of −0.147% (p 0.995), 0.167% below D6-noaux.
- **OS-level isolation of LLM-written code** (2026-12-08, #26 option A, #23; Huan: proceed). New
  module `cda_rsi/isolation.py`:
  - Three backends: `bwrap` (Linux), `wsl` (bubblewrap inside WSL2, from Windows) and `docker`
    (`docker/sandbox.Dockerfile`).
  - The walls: repository, evaluator and packages read-only; only the run directory writable;
    no network but a private loopback; the #25 environment; limits applied inside by a shim.
  - `python -m cda_rsi.isolation check` runs the wall tests in the sandbox.
  - Wired in through two settings: Phase 4's `limits.isolation` and the bots' `bot.isolation`.
    The default stays `process`.
  - Once the lock is lifted, `Loop` refuses a real LLM under `process`.
  - **The lock is not lifted.** `REAL_BACKENDS_LOCKED` stays true. No evaluator change (digest
    25f2d3f7).
  - Tested under bubblewrap in the cloud: every wall holds, #23's escape is stopped, and a
    candidate trains one iteration. The WSL2 and Docker routes are unit-tested only.
  - [docs/isolation.md](docs/isolation.md).
- **Fix: the Phase 4 sandbox's file-size cap killed Ray** (#77). Ray backs its object store with
  a file of 30% of RAM in `/dev/shm`. Over the default 2 GB `file_mb` the raylet died, so every
  candidate run failed at `ray.init`. The store is now capped at three quarters of `file_mb`.

- **`ledger add --from-report`** (2026-12-08): an arm's ledger entry is copied from its
  `l0 report` `report.json` (the seed plan's last look: decision, mean edge, seeds; the digest),
  not typed. It refuses a digest other than the panel version's arms', and adds nothing when the
  ledger already holds that arm's judgement at that seed count, so a PC driver can run it again.
  `docs/l0.md` has the runbook for scoring D8 and D9 (curve, report against D6-noaux, ledger add,
  and replicate/ready only on a seed-plan pass). The ledger already held every arm judged under
  panel version 5 (11, with D7q); no entry was added or changed.
- **Results: L0 arms D6, D6-noaux and D7q under panel version 5** (2026-12-07/08, Huan's PC).
  `docs/results/l0_d6_d7q_20261207/` (D6 report, the head's last R², D7q's verdict and cells,
  a cloud check that the quiet charge fires) and a new section in `docs/l0.md`; D7q added to the
  arms ledger. All three fail look 1: no edge from scratch, the head adds nothing measurable, and
  D7q trades and holds more in the no-information markets than D7.
- **Results: L0 arms D3, D4, D5 and D7 under panel version 5** (2026-12-06/07, Huan's PC, Huan:
  record them). `docs/results/l0_d3_d7_20261207/` (reports, curves, seed plans, the D3 20-lot
  overlay check, best-row cell tables, PC drivers) and a new section in `docs/l0.md`. All four
  fail look 1, 0 of 18 checkpoints each: D3-D5 keep about +0.09% edge but fail no-harm in the
  no-fundamental markets; D7 finds no edge (-0.001%) and trades more where there is nothing to
  predict.

- **Arms ledger and a fresh-seed replication before the sealed test** (2026-12-08, suggestion 4
  of the 7 Dec triage, Huan: proceed with the recommendations). `cda_rsi/ledger.py` records every
  L0 arm judged on a panel's validation split (`docs/results/arms_ledger.json`, history from A1 to
  D7 reconstructed), and `ledger replicate` re-runs the sanity gate with fresh episode seeds at
  alpha 0.05 / k (k = arms tried on that panel; 10 on version 5). `ledger ready` must say READY
  before `--unseal-test`. No evaluator change (digest 25f2d3f7).
  [docs/seed_plan.md](docs/seed_plan.md).

- **Noise floor from an L0 arm's curve** (2026-12-07, #30 option C1, Huan: go with the
  recommendations). `noise_floor from-curve <arm>/curve --out <dir>` builds the noise-floor report
  from the seeds of the arm carried forward (each seed's last checkpoint, as `l0 curve` scored it),
  so `--noise-floor` describes the agents being compared instead of a separate 16-seed run of
  others. Measured with it: D4 sd across 3 seeds 0.0071%, D5 0.0154% (each checkpoint's evaluation
  sem about 0.015%), against Phase 0's placeholder of 2.1 points.
  D6 (2026-12-07): sd 0.1198%, evaluation sem 0.0306%, recorded in
  `docs/results/noise_floor_D6/` and `docs/phase2.md`; closes #30.

- **D9: the panel's bots in the no-information markets** (2026-12-08, Huan: "build an arm that
  trains the no-information markets against the panel's bots"). `rsi_curriculum` 0.3.0: a regime
  may carry its own `opponent_mix`. New L0 part `bots_no_info` (needs `regime_mix`, excludes
  `panel_bots`); arm `D9` (D6-noaux + bots_no_info), control D6-noaux. Why: D6-D7q trained the
  markets without a fundamental only against copies of themselves and lost 0.3-1% there against
  the panel's bots. No evaluator change (digest 25f2d3f7). [docs/l0.md](docs/l0.md).
- **D8: order flow with a 16-step memory** (2026-12-08, Huan: "module with memory"). New gym-CDA
  extension `rsi_flow` (`cda_rsi/l0/flow.py`, module mixin): the predictor's signed flow over 1,
  4 and 16 steps and since the start, touch and depth imbalance and the mid's move, computed from
  the newest book frame with the last 16 steps' signed volume kept as the module's recurrent
  state, added to the inputs of `pi` and `vf` through zero-initialised maps; no observation or
  evaluator change. New L0 part `flow`; arm `D8` (D6-noaux + flow). Why: the predictor's largest
  weight is 16-step flow, which the observation (4 frames, 16 prints) cannot show.
  [docs/l0.md](docs/l0.md).
- **D7: market activity as an input** (2026-12-07, Huan: pure RL, the input feature, the
  stay-flat charge as fallback). New gym-CDA extensions `rsi_activity` (`cda_rsi/l0/activity.py`,
  module mixin: prints per step and two shares from the observation's recent-trade block, added
  to the inputs of `pi` and `vf` through zero-initialised maps; no observation or evaluator change)
  and `rsi_quiet` (`cda_rsi/l0/quiet.py`, env wrapper: a training-only charge on positions held
  while the agent's own tape reads under 2 prints per step). New L0 parts `activity`, `quiet`;
  arms `D7` (D6 + activity) and `D7q` (D7 + quiet). Why: D3-D5 could not tell the no-information
  markets apart; a public sit-out rule on this reading passed the sanity gate (unofficial).
  [docs/l0.md](docs/l0.md).
- **Recorder hardened for long runs on the PC** (2026-12-07, Huan: record public crypto order
  books). Binance's diff-depth sequence is checked live (`BinanceResync`): a gap records a
  `resync` and fetches a snapshot within 5 s instead of leaving the book unknown up to 10 minutes.
  A feed silent for 60 s is reconnected. Kraken's replay parser now cuts the book to the
  subscribed depth after every update (Kraken sends no delete for levels pushed out; before, those
  levels could resurface as stale quotes) and checks the CRC32 checksum (counted by default,
  `strict` makes a mismatch a gap). The recorder stops at `--min-free-gb` (default 20, exit 2),
  refuses a second copy on one directory (exit 3), and rewrites `_status.json` every minute;
  `--summary --check` rebuilds every book. New `binance_vision:` feeds (market-data-only hosts).
  `convert recording` turns any Binance, Coinbase or Kraken recording into a replay CSV.
  `scripts/windows/record.ps1` and `register_recorder.ps1` run it for weeks on Windows at
  below-normal priority, from its own clone and venv. Not yet run against the real exchanges
  (the cloud cannot reach them). [docs/recorder.md](docs/recorder.md).
- **Phase 4 locked to scripted LLMs until isolation exists** (2026-12-07, option B1 of the
  7 Dec triage; #23, #26 stay open). `llm.REAL_BACKENDS_LOCKED` (true) makes `llm.build` and
  the DeepSeek, dsh and Claude Code backends' real transports raise `IsolationRequired`, with
  the reason and how to unlock; `phase4 run` and `phase5b draft --architect` exit 4. Scripted
  backends and injected test transports are unchanged. No evaluator change.
  [docs/phase4.md](docs/phase4.md).
- **LLM agents, milestones M1 and M2** (2026-12-07, Huan: "all" of the cloud-buildable items).
  New package `cda_rsi/llm_agents/`: one external seat for three modes (a child process spoken to
  by JSON lines, seeing only its own public view; intents validated by the seat, which draws order
  sizes as noise traders do and enforces the inventory limit); mode 1 `llm_step`, mode 2
  `llm_stance` (stance applied a fixed 8 steps later, a market-making rule trading on it), mode 3
  `llm_bot`; transcripts (record, replay) for reproducible LLM scores; a local Ollama backend on
  the loopback, API backends refused without `allow_api`; settings `use` (eval, train, both) and
  `train_share` per mode; unofficial validation scores through the evaluator's own play loop.
  Mode 3: a tighter bot guard, a sandboxed child with a per-step budget, 21 bots written by a
  Claude Code thread in 7 families, vetted by behaviour fingerprints (21 of 21 accepted,
  `bots/manifest.json`), and red-team attacks B01-B08 (60 attacks, all stopped). `rsi_curriculum`
  0.2.0 seats the three kinds as training members; new L0 part `llm_bots`. Command `cda-rsi-llm`.
  No evaluator or panel change (digest `25f2d3f7`). [docs/llm_agents.md](docs/llm_agents.md).
- **D6: RL only, a book-only self-supervised head** (2026-12-07, Huan: "RL without predictor",
  every signal from the order book). New gym-CDA extension `rsi_selfsup`
  (`cda_rsi/l0/selfsup.py`): a training-only linear head on the actor embedding predicts the
  mid's move over the next 4 and 16 steps and the signed tape flow over the next 4, its targets
  computed from the episode's own book and tape afterwards (never the hidden fundamental); loss
  `cost` (0.1) x mean(1 - R²). New L0 part `book_aux`, arm `D6` (PPO from scratch: D5's markets,
  `step_charge` and `flatten`, no warm start or anchor, plus the head) and its ablation
  `D6-noaux`. No evaluator change. [docs/l0.md](docs/l0.md).
- **D5: flatten before the end** (2026-12-06, Huan chose "Build D5"). New gym-CDA extension
  `rsi_flatten` (`cda_rsi/l0/flatten.py`, env wrapper): in training only, on an episode's last
  `window` (64) steps in markets without a fundamental, each reward loses `coeff` (0.02) x
  |position| x mid / starting NAV. New L0 part `flatten` (needs `regime_mix`) and arm `D5` (D4 plus
  it). Why: D4 halved D3's no-harm losses but ended those episodes about 10 lots open and lost
  about 0.04% selling them (0 of 18 gate passes). No evaluator change. [docs/l0.md](docs/l0.md).
- **D4: the anchor only where the predictor has an edge** (2026-12-06, Huan chose "cap check +
  build D4"). `rsi_anchor` 0.2.0 gains `edge_only`: the KL counts only on rows from markets with a
  hidden fundamental, logged share `rsi_anchor_rows`. `rsi_curriculum` 0.1.1 writes
  `rsi_regime_fundamental` into every agent's info. New L0 part `anchor_edge` (needs
  `regime_mix`) and arm `D4` (D3 with it). Why: D3 kept the edge (+0.098%) but lost 0.07-0.10% in
  every no-information market, 0 of 18 gate passes. No evaluator change. [docs/l0.md](docs/l0.md).
- **D3 and D3s: fine-tuning anchored to the clone** (2026-12-06, Huan chose "D3 first"). New
  gym-CDA extension `rsi_anchor` (`cda_rsi/l0/anchor.py`): PPO's loss plus `coeff` x mean
  KL(clone || policy), the reference the frozen warm-start module, logged as `rsi_anchor_kl`.
  New L0 parts `anchor` (0.2), `anchor_strong` (1.0) and `gentle` (lr 2e-5, entropy 0.003 to
  0.001), and arms `D3` and `D3s` (D2 plus each). Why: the clone alone scored +0.081% on the edge
  cells, every fine-tuned D1/D2 module less. No evaluator change. [docs/l0.md](docs/l0.md).
- **Results: L0 arms D0, D1 and D2 under panel version 5** (2026-12-06, Huan's PC). D0 fails look
  1; D1 (+0.0045%, 5 of 18 rows) and D2 (+0.024%, 4 of 18 rows, a pass on every seed) continue to
  5 seeds. All trail the dial-market predictor (+0.135%). The cloned predictor alone scores
  +0.081% edge: fine-tuning loses most of it. Results only.
  [docs/l0.md](docs/l0.md), [docs/results/l0_arms_v5_20261206/](docs/results/l0_arms_v5_20261206/).
- **The reports read σ from a noise-floor report** (2026-12-06, issues #30, #32). Phase 2, 3, 3b
  and 4 `report` take `--noise-floor <noise_floor.json>` and quote its `sigma_seed` and
  recommended seeds (`noise_floor.floor_from`). Without it they quote Phase 0's 2.1 points,
  labelled provisional, as before. Huan chose to re-measure σ under the current evaluator
  (`25f2d3f7…`) after the D-arm runs before any report uses it. [docs/phase1.md](docs/phase1.md).
- **L0 results report** (2026-12-06). `python -m cda_rsi.l0 report` reads each arm's
  `sanity_gate curve` output, applies the seed plan unchanged and writes the results page
  (`README.md`, `report.json`, `seeds_<arm>.json`), with the arms compared against the public
  dial-market predictor, the oracle and a control arm (reported, not deciding). Written for D0, D1
  and D2; no evaluator or panel change. [docs/l0.md](docs/l0.md).
- **Panel version 5: the dial markets and a fresh test split** (2026-12-06, approved by Huan).
  The edge regimes are now `dial_settlement`, `dial_batch`, `dial_taker_10bps` and
  `dial_high_price`: the exogenous market with the fundamental moving four times as far and the
  informed traders 4 steps late, where the oracle's ceiling is about +0.22% (version 4: about
  +0.01%) and a public ridge predictor earns about half of it. The no-harm regimes are unchanged.
  The test split is new (regimes `dial_holdout`, `dial_lag8_vol3`, `dial_batch_rebate`,
  `pro_rata_taker_5bps`, `pro_rata_batch_rebate`; opponents `mm_mid`, `momentum_mid`,
  `meanrev_mid`) and its regimes carry roles, by Huan's choice: a test pass needs an edge on the
  dial cells and no harm on the pro-rata cells. `sanity_gate calibrate --baseline predictor`
  calibrates on a public baseline seat; version 5 is CALIBRATED on the dial-market predictor.
  Baselines record, tune and clone in the panel's first validation edge regime
  (`episodes.default_regime`). New L0 part `dial_market` and arms `D0`, `D1` (predictor warm
  start) and `D2` (D1 + every validation market + the per-step charge). Re-freeze
  `91dbb076` -> `25f2d3f7`; scores are not comparable with version 4.
  [docs/evaluator.md](docs/evaluator.md), [docs/sanity_gate.md](docs/sanity_gate.md),
  [docs/l0.md](docs/l0.md).
- **A5 + 20-lot cap fails the sealed test split** (2026-12-06). Results only: one approved use
  of the test split, protocol fixed first; all 5 seeds negative (mean -0.0725%, t p 0.999), 0 of 30
  rows pass the gate, losses concentrated in non-exo pro-rata regimes vs `momentum_slow`.
  [docs/l0.md](docs/l0.md).

- **Seats share the final book pro rata (gym-CDA #394).** `play.liquidation_values` closes every
  seat's position against the final book together: the longs into the bids and the shorts into
  the asks, each resting order split between the seats still closing in proportion to what each
  has left, its owner left out. Before, each seat was valued against the whole book, so two longs
  were both credited the same bids. It matches gym-CDA 2.8's `liquidation_sharing: "pro_rata"`
  (a test checks the two agree); gym-CDA must be 2.8 or later, and the `gymcda` extra now points at the 2.8.0 commit. Huan approved the change and the
  re-freeze: digest `c5caa23d` -> `91dbb076`. Scores move only for seats that end on one side
  with another seat in a cell valued at liquidation (the no-harm cells); `sanity_gate calibrate`
  still says CALIBRATED (mm_tight edge +0.024%, p 3e-6; its own no-harm −0.039%, was −0.023%).
  Earlier records cite the old digest and are not compared with new ones.
- **A5 + 20-lot cap passes seed-plan look 2** (2026-12-05). Results only: seeds 3 and 4 were added,
  all 5 seeds pass the gate with the pinned overlay's 20-lot cap, and t p is 0.019 against α
  0.025, on the validation split. Seed 4 `policy_0` also passes uncapped at two checkpoints.
  [docs/l0.md](docs/l0.md).

- **gym-CDA is no longer required by name (#33, gym-CDA #400).** Nobody holds
  `gym_continuousDoubleAuction` on PyPI, so installing cda_rsi without gym-CDA would have fetched
  whatever someone uploaded under it. `dependencies` drops it; the new `gymcda` extra points at
  gym-CDA's repository (2.7.0, pinned by commit). `tests/test_packaging.py` checks both. The
  evaluator is unchanged.
- **L0 arm A5 results** (2026-12-05). Results only: look 1 fails (0 of 18 checkpoints pass), but
  the per-step charge cut the no-harm loss about fourfold (worst −0.23% against A4's −0.94%), and
  the seed mean is positive (+0.004%). What is left is mostly lost against `momentum_fast`.
  [docs/l0.md](docs/l0.md), `docs/results/l0_arms_v4_20261205/A5/`. With the pinned overlay's
  20-lot cap, 7 of 18 checkpoints pass the gate, and the seed plan's look 1 says "more" (5 seeds).

- **L0 arms A5 and A5n: the position charged every step** (2026-12-05). New part `step_charge`:
  in `regime_mix`'s markets without a fundamental, gym-CDA 2.7's `step_valuation:
  "liquidation"`, so a position the book cannot absorb is charged while it is held. A5 is A4 with
  it, A5n A3 with it. Needs gym-CDA 2.7 (gym-CDA PR #408); the pin is now `>=2.7,<3`. The
  diagnostic that motivated it (end positions, and a position cap's effect) is in
  [docs/l0.md](docs/l0.md).

- **L0 arms A3 and A4 under panel v4** (2026-12-05). Results only: both fail the seed plan's
  first look (0 of 18 checkpoints each). Both find an edge on the edge cells (A4: 11 of 18 rows
  beat passive at p < 0.05) and lose 0.02-1.1% on the no-harm cells. Files under
  `docs/results/l0_arms_v4_20261205/`; [docs/l0.md](docs/l0.md).

- **Architect prompt on stdin** (#29). `ClaudeCodeArchitect` sends the prompt on stdin instead
  of as one argument (capped at 128 KiB on Linux), and an `OSError` starting the process is an
  `LLMError`, so the loop records a failed child instead of stopping.
- **Ledger de-duplicates fills on the execution id** (#28). `BrokerFill` carries `exec_id`
  (IBKR's `execId`, a counter in the fake and simulated brokers), and `Ledger.sync` keys on it,
  so two equal partial fills of one order in one second are both applied.
- **Risk manager checks a modify** (#27). A modify is sent as a cancel and a new order, so
  `RiskManager.check` now applies the order-size, position and notional limits to its new
  quantity, net of the order it replaces, and counts it against the order rate.
- **Sandbox environment allowlist and evaluator digest pin** (#25). A candidate's training run
  inherits only allowlisted variables (`sandbox.child_env`), so a `GH_TOKEN` or cloud key in the
  parent never reaches it. `phase4 init` records the evaluator digest in the loop state, and the
  loop refuses to record a score once `freeze.verify()` returns a different one.
- **Guard closes the #23 bypasses** (#24). `check_source` refuses `from`-imports of forbidden
  submodules for every package, attribute chains through re-exported modules (`torch.os`,
  `numpy.sys`: `FORBIDDEN_MODULE_ATTRS`), numpy's and torch's file readers and writers
  (`genfromtxt`, `fromregex`, `from_file`, `dump`, `dumps`, `DataSource`), and every dunder
  definition or binding except `__init__`. Red-team cases G29-G37 (52 attacks, all stopped).
- **Panel version 4: edge and no-harm markets** (2026-12-05, approved by Huan). The 2026-12-05
  review found the sanity gate unpassable even by the oracle: its edge sat in 3 of 20 cells.
  Validation regimes now carry a `role`: four exogenous edge markets (`exo_settlement`,
  `exo_batch`, `exo_taker_10bps`, `exo_high_price`) and four no-harm markets (`base`,
  `batch_clearing`, `taker_10bps`, `exo_replay_btc`); 8 episodes a cell; `no_harm_margin`
  0.01%. Records carry each cell's role, `edge_score`, `no_harm_score` and the margin. The gate
  tests the edge cells and checks that the no-harm mean is within the margin of passive;
  `sanity_gate calibrate` checks the panel can pass a public rule. Calibrated: the market maker
  beats passive on the edge cells at p 3e-6. Re-frozen (digest `c5caa23d`).
  [docs/evaluator.md](docs/evaluator.md), [docs/sanity_gate.md](docs/sanity_gate.md).
- **L0 arms A3 and A4** (2026-12-05). `regime_mix` trains across every validation market type
  through the `rsi_curriculum` wrapper, which now builds a regime from its own `env` keys; A4
  starts from the cloned panel market maker (`warmstart --rule market_maker`). Cloning fits the
  limit-price heads on limit-order steps and runs on the module's device (it failed with CUDA
  visible). [docs/l0.md](docs/l0.md).

- **PC measurements: speed, P1 baselines, L0 arms** (2026-12-05). Results only, no code: the
  speed bench (`docs/l0.md`), the three baselines scored official under `4b997b77`
  (`docs/baseline.md`), and the five L0 arms (A1, trade_tape, A2, X1, W1; 3 seeds, 1M steps),
  all failing the seed plan's first look. Files under `docs/results/`.
- **Long runs survive hangs, crashes and restarts** (2026-12-04). `cda_rsi.supervise` kills a
  command whose log and watched files stop changing, or whose output matches a failure pattern,
  with its whole process tree. `train_to_budget` runs each chunk under it and restarts a hung or
  crashed chunk from its checkpoint (`CDA_RSI_STALL_S`, `CDA_RSI_CHUNK_RETRIES`).
  `cda_rsi.runner` runs a JSON queue of steps, resumable after a restart, with per-step retries,
  backoff, cleanup and a lock; `scripts/windows/` registers it as a logon task on the PC.
  [docs/runner.md](docs/runner.md).
- **Windows fixes** (#35, #36). Evaluator patch diffs use `/` in their headers and are written
  with LF. The Phase 4 sandbox refuses to start where it has no resource limits (Windows), and
  the red team counts that as stopped. A candidate's hash is taken over its bytes, so a file with
  CRLF line endings matches `sha256_file` (the third Windows failure in #36).
- **Evaluator: the baselines are official seats** (2026-12-04, Approval 1). `oracle`,
  `large_print` and `predictor` move into `cda_rsi/evaluator/baselines.py`;
  `evaluator score --baseline KIND --params JSON` scores one, and `baseline score` now returns
  the evaluator's own record (no `unofficial` flag). The oracle's record says
  `reads_hidden_state` and `sanity_gate.decide` never passes it. Re-frozen (digest
  `4b997b77`); the panel and episodes are unchanged, so existing candidates score the same, but
  passive and random records are re-made under the new digest. [docs/baseline.md](docs/baseline.md).
- **Evaluator: training order sizes and a trade tape** (2026-12-04, Approvals 2 and 3). Panel
  version 3: every seat at `mkt_max_size` 10 and `limit_size_multiple` 2, and a 16-print
  recent-trade block in the observation (gym-CDA 2.6 `trade_history`, a plain tape). Modules
  trained with fewer prints or none are fed the width they know, so the league snapshots still
  play. The L0 arms read both from the panel; A1, A2, W1 and X1 add the tape, and `trade_tape`
  is a single-change arm. Re-frozen (digest `eb53188c`). Scores under earlier digests are not
  comparable; baselines are re-scored when run. Needs gym-CDA >= 2.6.
  [docs/evaluator.md](docs/evaluator.md), [docs/l0.md](docs/l0.md).
- **The priorities plan's code, no runs** (2026-12-04). Non-RL baselines with unofficial
  scores: the oracle ceiling, a large-print follower and a ridge mispricing rule that read only
  public data, the mispricing dataset ([docs/baseline.md](docs/baseline.md)). L0 arms in the
  scored market (smaller orders, longer exploration, the panel's bots as scripted curriculum
  members, a behaviour-cloned warm start, the `rsi_mispricing` auxiliary head), a sampling
  preset and an env profiler ([docs/l0.md](docs/l0.md)). A seed stopping rule over 3, 5 and 8
  seeds ([docs/seed_plan.md](docs/seed_plan.md)). Plan §7.2: the current order of work; P3b,
  P6b and P5b folded into other work; Phase 3's default arms cut to `ppo`, `ppo_cbp`,
  `ppo_discorl` and `sac`. No evaluator change.
- **Sanity gate** (2026-12-03). Phase 2 `run`, Phase 3 `tune|run|pbt|meta|league`, Phase 3b
  `search|pbt|gate`, Phase 4 `run`, Phase 5c `tune|replay-tune` and Phase 6b `build` refuse to
  start (exit 3) until an L0 agent beats both the passive and the random seat under the current
  frozen evaluator, paired by cell with Holm's correction. `sanity_gate curve` scores a long run's
  checkpoints against both. An override for pipeline checks is logged.
  [docs/sanity_gate.md](docs/sanity_gate.md).
- **Evaluator: lstm modules can be scored** (#41). The `Module` seat keeps the recurrent state
  between steps (gym-CDA #401, needs gym-CDA with PR #402); stateless modules play exactly as
  before. Re-frozen (digest `88bf31f6`). [docs/evaluator.md](docs/evaluator.md).
- Results of the PC measurement runs (#40): Phase 2's full comparison, Phase 5b's first round,
  Phase 5c's first tuning and Phase 3b without lstm, as new sections in the phase pages and
  reports under `docs/results/`.
- Plan §2.3 diagram: the five loops grouped and numbered "Loop 1" to "Loop 5", with colours for
  levels, loops and scoring, and a key.
- Plan §2.3: one diagram of how the four levels and the five loops fit together
  ([docs/RSI_RESEARCH_PLAN.md](docs/RSI_RESEARCH_PLAN.md)).
- Review cleanup (2026-12-01): 15 tests that repeated the red-team catalogue or checked nothing
  removed; the exogenous noise floor (σ 1.41 points) recorded in [docs/phase1.md](docs/phase1.md);
  review findings filed as issues #23 to #32 and noted where the docs described the guard and
  sandbox as closed.
- **Phase 6b: live feedback into the curriculum** (#22, plan §7.1.4, RQ11). Market states in
  shadow reports (`live/states.py`); feedback regimes from closed, scored V1 windows
  (`curriculum/feedback.py`, `phase6b gaps|build`); Phase 2's `feedback` arm with a capped share
  and `curriculum` as its control; registration refusing a candidate in a window it was fed or one
  overlapping it; the RQ11 gate and a power estimate (`phase6b gate|power`). Built and tested on
  synthetic shadow data. [docs/phase6b.md](docs/phase6b.md).
- Docs audit: README sections in phase order, the evaluator's freeze history, the Binance replay
  converter's command, console scripts for Phases 3, 5b, 5c and 6b, and this changelog.

## 2026-12-01

- **Evaluator: the Phase 5c overlay seat** (#21). Approved by Huan and re-frozen (digest
  `7aae8b36`). [docs/evaluator.md](docs/evaluator.md).
- **Phase 5c: risk and execution** (#20, §7.1.5, RQ12). The overlay and φ, CMA-ES with the alpha
  frozen, V0 replay, the gate. [docs/phase5c.md](docs/phase5c.md).
- **Phase 3b: architecture search** (#19, §7.1.1, RQ8). The space, the `lob_cnn` encoder, ASHA
  and seeded PBT inside Phase 3's budget. [docs/phase3b.md](docs/phase3b.md).
- **Phase 5b: evaluator hardening** (#18, §7.1.3, RQ10). Gap search, findings, cases, staged
  patches for a person to approve, rescoring. [docs/phase5b.md](docs/phase5b.md).
- **Phase 1b: simulator calibration** (#17, §7.1.2, RQ9). Book series, statistics, CMA-ES fit,
  held-out check, a calibrated centre for Phase 2. [docs/phase1b.md](docs/phase1b.md).
- **Plan: five more loops** (#16). [docs/RSI_RESEARCH_PLAN.md](docs/RSI_RESEARCH_PLAN.md) §7.1.
- README's Phase 3 names the SAC arm and the untrained-run rule (#15).
- Phase 2's report fixed (issue #10); Phase 3 flags untrained runs and adds a SAC arm (#14).

## 2026-11-30

- **Phases 4 to 7, build only** (#13): code evolution, stress and red team, shadow trading and the
  IBKR paper connector, the trading system. [docs/phase4.md](docs/phase4.md),
  [phase5.md](docs/phase5.md), [phase6.md](docs/phase6.md), [phase7.md](docs/phase7.md),
  [runbook.md](docs/runbook.md).
- Phase 3 docs and where the smoke run stopped (#12).
- **Phase 3: the L2 learner** (#11). Method menu at equal compute, tuning, PBT, the learned rule,
  mixed leagues. [docs/phase3.md](docs/phase3.md).
- **Phase 2: PSRO league and regime curriculum** (#9). [docs/phase2.md](docs/phase2.md).
- The noise-floor re-measure cancelled; Phase 0's figure stands in (#8).
- **Evaluator: the exogenous market** (#7). Panel version 2, re-frozen (digest `4b7f2bf4`).
- **Phase 1: an informative book** (#6). Replay converters, a bundled BTC sample, the gate.
  [docs/phase1.md](docs/phase1.md).
- Evaluator: the taker fee on a short's close-out, re-frozen (digest `7cda33b8`) (#5).
- **Phase 0: foundations** (#4). The frozen evaluator, the seed noise floor, the live recorder.
  [docs/phase0.md](docs/phase0.md), [evaluator.md](docs/evaluator.md),
  [recorder.md](docs/recorder.md).
- The research plan and its revisions (#1, #2, #3).

gym-CDA changes made for this work: `terminal_valuation` (#381, #382), the `exogenous` market
(#383, #384), the `algorithm` key with APPO and IMPALA (#385), hybrid-action SAC (#387, #388).
