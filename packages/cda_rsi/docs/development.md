# Development

## Install

gym-CDA is not on PyPI. Python 3.12, CPU torch:

```bash
git clone https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction
python3.12 -m venv .venv && source .venv/bin/activate
pip install --index-url https://download.pytorch.org/whl/cpu "torch>=2.13,<3"
pip install -r gym-continuousDoubleAuction/requirements.txt -e gym-continuousDoubleAuction
pip install -e 'cda_rsi[dev]'      # [calibrate] alone adds only `cma`, for Phase 1b
```

The evaluator needs gym-CDA 2.6 or later (the `trade_history` key its protocol sets, gym-CDA
PR #403), so everything that scores does. The L0 arms A5 and A5n need 2.7 (`step_valuation`,
gym-CDA PR #408). The evaluator's shared-book valuation is checked against gym-CDA 2.8's
`terminal_navs` (`liquidation_sharing`, gym-CDA #394). pip checks none of these: gym-CDA is not a
requirement by name, because nobody holds the name on PyPI and pip would fetch whatever is
uploaded under it (#33, gym-CDA #400). Without a checkout,
`pip install "cda_rsi[gymcda] @ git+https://github.com/ChuaCheowHuan/cda_rsi"` installs gym-CDA
2.8.0 from its repository; with one, leave the extra out so pip keeps it.

## Test

```bash
python -m pytest -q          # about 2 minutes, no training
ruff format --check . && python -m pyflakes cda_rsi tests
```

`ruff format` over `cda_rsi/evaluator/` changes the evaluator's hashes: re-freeze after it
(`python -m cda_rsi.evaluator.freeze --approve`), or `test_shipped_evaluator_matches_its_freeze`
fails. `CDA_RSI_CHECKPOINT=<iter_n dir>` turns on the one test that scores a trained module.

| File | What it checks |
|---|---|
| `tests/test_packaging.py` | gym-CDA is never required by name (the name is unclaimed on PyPI), and the `gymcda` extra is its repository at a commit (#33) |
| `tests/test_evaluator.py` | The freeze (refuses a changed file, re-freeze), panel splits and seeds, the sealed test split and its log, every scripted policy acting validly and repeating under a seed, idle scoring exactly 0, parallel equal to serial, invariant hits rejecting a candidate, liquidation value against a known book, seats on one side sharing it pro rata and agreeing with gym-CDA's `terminal_navs`, Nash averaging on rock-paper-scissors and on a dominated policy; the protocol's training sizes and 16-print tape, and an older module fed the width it was trained on; each cell's role and the edge and no-harm means in a record (panel version 4) Panel version 5: the edge regimes are the dial markets; the test split is fresh (no regime or opponent shared with validation, none of the spent split's opponents) and every test regime has a role (dial markets edge, pro-rata no-harm); a test-split record carries those roles. |
| `tests/test_evaluator_stateful.py` | The `Module` seat with an lstm module: a whole episode played, the state carried between steps and dropped at `reset`, and a stateless module acting exactly as gym-CDA's `act` does (gym-CDA #401) |
| `tests/test_evaluator_exogenous.py` | The evaluator in the exogenous market: the ledger with background traders, settlement valued at the fundamental and differing from the mark, exogenous regimes in both splits, the replay regime playing the bundled book and refusing a changed file, idle scoring 0 in every validation cell |
| `tests/test_sanity_gate.py` | The sanity gate: a clear winner passing, an agent level with random but below passive failing, a noisy edge and a rejected candidate failing, records from two evaluators refused; the gate file (closed without a pass, open under this evaluator, closed by a failed record or an older digest), the override logged, every gated command exiting 3 while closed and ungated ones running; checkpoints and env steps found in a run; panel version 4: the tests over the edge cells only, a loss beyond the no-harm margin failing and one inside it passing, a version 3 record judged as before, calibration (a clear edge and a failing random, a market maker that quotes everywhere still calibrating the panel), every shipped validation regime having a role Calibration on a public baseline seat (`--baseline predictor`), refusing one that reads the hidden state, and the predictor needing `--model`. |
| `tests/test_baseline.py` | Priority 1's baselines: the public rules played through an env that refuses anything but the book, tape, clock and their own account (and refusing the oracle); prints grouped per aggressing order with own prints dropped; contracts round-tripping through the size action at both size settings; the recorder's target; idle earning nothing and the oracle sitting out a closed market; flattening only shrinking the position; dataset splits by episode and ridge on known answers; the dataset file; the evaluator seating every baseline as the same classes; an official record under the current digest, the oracle's marked `reads_hidden_state` and never passed by `sanity_gate.decide`; `evaluator score --baseline` with a predictor's model read into the spec; the baseline command line The baselines record and tune in the panel's training market (`default_regime`, the dial market under version 5). |
| `tests/test_l0.py` | The L0 arms: the plan's overrides in the scored market, every arm a config gym-CDA accepts (A2's bots state, X1's extension, A3's regime mix, A5n's per-step charge where nothing settles), the warm arms refusing a missing module, stacked parts; the speed preset; the profiler; demonstrations from public rules only, in the arm's sizes; the panel market maker as a warm-start rule quoting limit orders; cloning learning where a limit order sits and an observation-dependent rule; the mispricing label equal to the baseline target, spaces kept, a closed market unlabelled; the extension found and its settings checked; the command line. `CDA_RSI_TRAIN=1` adds one-iteration runs: X1 logging the auxiliary loss, W1's modules starting from the clone, A3 and A5n training through markets with and without a fundamental The D arms training in the panel's training market (`dial_market`), earlier arms unchanged, D2's parts. D3 and D3s anchoring to the clone they start from (one anchor, needing the warm start, `gentle` overriding `long_explore`), the anchor's settings, and its KL zero at the clone, positive away from it, over the loss-masked rows only; D4 anchoring only in the markets with a fundamental (`edge_only`, needing `regime_mix`), its KL over those rows only; D5 enabling `rsi_flatten` (needing `regime_mix`), its settings, and its charge on twin seeded episodes: nothing before the last `window` steps, `coeff` x position x mid / starting NAV in them, nothing in a market with a fundamental. D6 (`rsi_selfsup`): PPO from scratch with D5's markets and charges and no predictor, warm start or anchor, `D6-noaux` the same run without the head; the head's settings; its targets (future mid moves and flow sums, rows past the fragment left out, a missing info invalidating only what reads it, clipping); the wrapper's mid and flow equal to the book's and the tape's on a seeded episode, spaces and rewards unchanged; the loss as 1 - R² over valid, unmasked rows only. `CDA_RSI_TRAIN=1` adds a one-iteration D6 run logging the head's loss, row share and R². |
| `tests/test_l0_report.py` | The L0 results report: a seed's score as the mean edge score at its last iteration and a pass at any checkpoint, seeds in numeric order, the seed plan applied unchanged (look 1 fails with no gate pass, three good seeds say continue, never pass), the predictor and oracle edge scores read from their files, the paired comparison with a control arm, refusing mixed evaluator digests or a missing control, the command line writing `README.md`, `report.json` and `seeds_<arm>.json` |
| `tests/test_seedplan.py` | The seed stopping rule: no pass at 3 seeds, futility stops, a clear win at 5 needing the gate share, one lucky seed not carrying 8, family-wise error under α on 2,000 heavy-tailed null trials, Wilcoxon and bootstrap on known answers, the power table at sd 1.41, the command line |
| `tests/test_noise_floor.py` | Power and Holm against textbook values, `accept`, the noise-floor report on known numbers and restricted to named regimes, the training command, `--set` overrides reaching gym-CDA's config |
| `tests/test_market.py` | The converters: bps distances and cumulative volume to prices and sizes, tick rounding, the bundled sample, gym-CDA reading what is written, a Binance book rebuilt from a snapshot and diffs, gaps and disconnects leaving gaps, the command line; any venue's recording (Kraken, Coinbase) through its replay parser, crossed books and gaps left out, the same rows as the Binance converter plus the snapshots, the `recording` command |
| `tests/test_phase1.py` | The gate's pieces: ridge R² on known answers, conservation and zero-sum settlement in an episode, a passive seat earning nothing, the informed seat beating a random one, the book revealing the fundamental only with informed traders, the sample replaying, the report |
| `tests/test_calibrate.py` | Phase 1b: a recording rebuilt into one series per UTC day (units, the update and trades each sample holds, a disconnect), unscored live windows cut and scored ones kept, replay CSVs without trades; every statistic on books with known answers and none across a gap; the simulator repeating under a seed; the target's scales and floor, the soft cap, an undefined statistic costing the most, gate (a)'s rule; encoding in bounds, every decoded point a valid market; `EXTRA` keys never mutated, the fitted spread as the step, the centre rooting Phase 2; a fit moving toward known parameters; the command line end to end, `train-args` and `gate-b` |
| `tests/test_curriculum.py` | Phase 2's pieces: the regime space (bounds, integers, repeatable mutation, every mutant a valid gym-CDA market with the same spaces), the state file, the `rsi_curriculum` wrapper (found by gym-CDA, passes the base market through, a scripted member playing its seat, draws regimes by weight, a panel regime built from its own env keys without a fundamental, every info saying whether the market has one, picks up a new state, overrides only the opponent seats), the oracle's edge and the learnability score, Nash on rock-paper-scissors and a dominated policy, payoffs extended by new rows only, the uniform blend and pruning |
| `tests/test_phase2.py` | The loop: its training config accepted by gym-CDA, restores after the first generation, regime weights, the regime step keeping admissible markets by regret, the PSRO step, the fixed arm's state never changing, the report on known numbers (paired, by regime, by generation, provisional, the detectable gap corrected for two comparisons), σ taken from a given noise-floor report and the placeholder labelled without one. `CDA_RSI_TRAIN=1` adds a two-generation run end to end |
| `tests/test_phase3.py` | Phase 3: every installed arm a config gym-CDA accepts (defaults and a sampled point), the replay arm reusing more data than APPO, unknown arms and parameters refused, repeatable sampling and in-range perturbation, the learned rule equal to PPO at PPO's weights and refused under APPO, budget parsing (cumulative wall-clock, a cut line, a re-logged iteration), checkpoint selection at each budget, chunked training restoring and stopping, equal tuning trials, PBT exploit and explore, antithetic ES and centred ranks, the method matrix, the report at both budgets, trained steps per checkpoint with untrained trials skipped, untrained PBT generations ranked unfit and untrained runs listed, the SAC arm keeping its replay buffer and refused when gym-CDA lacks SAC, the default arms (the P7 cut) filtered to what is installed, σ taken from a given noise-floor report. `CDA_RSI_TRAIN=1` adds a budgeted APPO, IMPALA and learned-rule run |
| `tests/test_phase3b.py` | Phase 3b: every installed encoder type a config gym-CDA accepts and a module it builds, the default changing nothing, unknown keys and invalid combinations refused, repeatable sampling, a mutation moving one key or the type, SAC taking only the MLP; `lob_cnn` found through its entry point and needing its extension, its latent seeing every level and the private block, its settings and algorithms checked; ASHA on a scripted trainer (inside its share, the default first, the top third promoted, unfit trials never promoted, evolution after the random trials, repeatable, resumed after an interruption), survivors; PBT seeded without displacing an arm's default, exploit copying the architecture, shares per type, the budget left; the gate corrected for every pair tried and needing both budgets, its candidates, the report (σ from a given noise-floor report) and the command line. `CDA_RSI_TRAIN=1` adds a tiny real search |
| `tests/test_runner.py` | Long runs: the watchdog reporting an exit, killing a hung command with its grandchild, not stalling a quiet command whose watched files still change, stopping on a failure pattern, defaults from the environment; `train_to_budget` restarting a hung chunk with `--restore`, giving up after its retries without progress, a new iteration resetting the count, settings from the environment; the queue runner (steps in order and once, the queue's environment, a failed step restarted after cleanup and backoff, a step that keeps failing stopping the queue and staying failed across restarts until `reset`, a second runner refused by the lock, a stalled step restarted, bad queues refused, the command line, the shipped Windows example) |
| `tests/test_phase4.py` | Phase 4: the guard (allowed candidates, every refused import, call, attribute, override and path), the `rsi_evolved` extension (hash check, the socket guard blocking off-loopback connections, the reward and observation hooks, gym-CDA accepting the run and wrapping a real env), the DeepSeek client (pricing, the cap checked before sending, HTTP 402), the architect (paid-API variables stripped, a 200 kB prompt sent on stdin, quota answers pausing), the proposer (defaults valid, ten kinds of invalid document refused), parent selection, migration, resets, clade metaproductivity, the loop on scripted LLMs (climbing, rejected and failed children archived, quota pause with and without the mutator, the spend cap, self-edits accepted and refused, the fixed arm never editing, resume), the evaluator digest pinned at `init` stopping the loop when it changes, the sandbox (overrides, an allowlisted environment that drops unknown tokens and keys, a file-size limit stopping a child, refusing to start without limits as on Windows, fitness over seeds), a CRLF candidate matching its file hash, the real-LLM lock (every real driver refused by `build` and at its own transport, the `none` architect still built, unlocking restoring the drivers, `phase4 run` exiting 4 with the gate open), and the report (σ from a given noise-floor report) |
| `tests/test_phase5.py` | Phase 5: every red-team attack stopped, the native escapes refused while normal torch, `ray.rllib`, numpy and `gymnasium.spaces` use stays allowed, the command and report; conduct metrics on known logs (id matching, the order-count floor) and events from refused actions; every adversary in a real gym-CDA episode with clean invariants, the spoofer and quote stuffer flagged; markout signs; stress tasks rotating the seat; unseen regimes at distance, transfer in an unseen and a replayed market, a recording converted to a replay regime; the exploitability state and the gain |
| `tests/test_phase5b.py` | Phase 5b: the rotated panel (validation only, in range, repeatable), validation beside the independent checks and idle's zero gap, the limit and findings, the scripted search mutating the largest gap, Phase 4's fitness as the gap; findings deduplicated, a rejected score replayed as caught and then fixed, the stress, transfer and exploit thresholds, score cases caught, open and skipped; gap findings drafted as a market or an opponent with a version bump, code findings to the architect, invalid patches refused, nothing written inside the evaluator; the shipped panel's layout reproduced; diff headers with `/` from Windows paths; a code patch checked in a subprocess that imports the staged copy (caught only there, baselines unchanged, a diff that `git apply` takes), a patch that moves the baselines not ready; rescoring and fallen ranks; the gate and mixed versions; committed regression cases; the command line |
| `tests/test_phase5c.py` | Phase 5c: φ's bounds, refusals and the unit cube; a neutral φ changing nothing in an episode; never enlarging or flipping an order and more aggressive only where φ says; the position limit counting resting orders and holding in an episode, the loss stop closing without flipping; slicing, resting, requoting and placement; inventory skew and shrink; the volatility cap and drawdown throttle; φ as risk-manager limits and the tighter of two; the evaluator patch (only `build_policy`, the overlay pinned, the live `panel.py` carrying it ruff-formatted, a re-pin diff `git apply` takes, nothing written in the evaluator), the live evaluator seating the pinned overlay and refusing another, the staged scorer seating the overlay, leaving other scores unchanged and refusing a changed overlay file, the test split refused; CVaR and the objective's constraints; the risk pass agreeing with the evaluator; CMA-ES and random search beating the default and resuming without re-evaluating; V0 replay with a position cap and a registered window refused; the gate's decisions; promotion matching φ and the service taking the tighter limits; the command line |
| `tests/test_live.py` | Phase 6: the Binance, Coinbase and Kraken parsers (snapshots, stale and gapped diffs, trade sides, disconnects); Kraken's checksum on a hand-computed string, its book cut to the subscribed depth so a cut level never returns, a mismatch counted or (strict) a gap; the shadow broker's queue (conservative vs optimistic), latency, prints through the price, a market order walking the book with fees, cancel and modify, the cash check, position accounting and liquidation; the adapter's private block equal to gym-CDA's own for a flat account, its public features following the book, actions decoded to intents; Avellaneda-Stoikov skew and caps, OFI and TWAP; the risk manager in log and enforce modes, the daily-loss kill surviving a restart, the kill file, the order rate, a modify checked as the order it sends; metrics on known values and the deflated Sharpe falling with trials; the registry's write-once and score-once rules; a shadow run on a synthetic recording end to end and its report; a candidate that wins only optimistically failing; the V2 check on a fake broker, a live account refused, a lost order caught; the IBKR connector on a fake `ib_async` (orders, a non-paper account refused, reconnect with backoff) |
| `tests/test_phase6b.py` | Phase 6b: market states on known books (features, labels, reused cuts, a flat or short block unlabelled), per-state returns adding up to a lane's, merged intervals; a shadow run on a synthetic recording reporting its states; the feedback step refusing open, unscored, V0 and state-less windows, and a cap of 0 or 1; per-state gaps on known numbers; the recording cut to a state's intervals; a tagged `fb_` regime per short state (a stub fit, and one tiny real CMA-ES fit); the feedback file refusing a window twice; capped weights; Phase 2's feedback arm (refused without a file, capped from generation 0, unlearnable feedback regimes dropped, the fed windows recorded, compared with its control); registration refusing a fed or overlapping window and accepting another feed or a later span; the RQ11 gate and power on known numbers; the command line (`gaps`, `build`, `gate`, `power`) |
| `tests/test_system.py` | Phase 7: the ledger rebuilt from a broker (fills once, two equal partial fills in one second both applied by execution id, orders known before a sync, the broker's position winning); the service sending, modifying and cancelling, refusing over-limit orders, refusing a live account, cancelling orders left from before, the kill file and the daily-loss kill, a feed gap cancelling and pausing, a reconnect reconciling and cancelling a stranger's order, too many reconnects and conduct flags tripping the kill switch; a dry run on a recording through the command line, an agent strategy feeding the drift monitor; alerts, cooldown, drawdown, a stale feed, drift on known shifts, a reference from gym-CDA; the promotion gate (stale and P7 windows ignored, a shared V1 window to beat, a named approver, one bootstrap); the go/no-go write-up and the commands |
| `tests/test_llm_agents.py` | LLM agents (M1, M2): settings and `use` per mode; intents parsed strictly, sizes drawn as noise traders' (1 to the cap, never above 10 / 20) or asked and clipped, the inventory limit; the view built through an env proxy that refuses anything but public state; transcripts recorded, replayed, a miss and a foreign header refused; the Ollama backend's request (loopback only, JSON schema, temperature 0, seed) and API backends refused; a fake LLM echoing mm_tight scoring exactly like mm_tight through the child process; a replay reproducing a score with the model down; fallbacks (garbage, timeouts recorded), a server that is down stopping the run, `act_every`; a stance applied exactly `delay` steps later and kept on garbage; the stance rule; the bot guard; a bot in its sandboxed child, a changed file refused, a raising bot falling back, the time budget disqualifying; every shipped bot passing the guard and matching the manifest (at least 12 accepted); vetting rejecting idle, duplicate and refused bots; curriculum members by share, the wrapper seating a bot member and closing its children, the `llm_bots` L0 part; the harness refusing the test split; the command line |
| `tests/test_recorder.py` | The recorder against a local WebSocket server: raw bytes stored, snapshot and connect events, reconnect after failure, hourly files, a flushed file readable before close, a cut last line skipped, the summary, every feed spec; Binance's sequence rule checked live and a gap fetching a snapshot at once (replay rebuilding from it), a silent feed reconnected, the disk guard before and during a run (files closed, the status file written, exit 2), a second recorder on one directory refused (exit 3), `--summary --check` rebuilding books (gaps, seconds unknown, crossed, trades) |

## Layout

```
cda_rsi/
  evaluator/        frozen: hashed in FROZEN.sha256 (docs/evaluator.md)
    panel.json      protocol, opponents, regimes, snapshots, each in a split
    replay/         the replay regime's recorded book, pinned by its hash in panel.json
    opponents.py    scripted policies and the trained-module seat
    baselines.py    the baseline seats (oracle, large_print, predictor) and their public view
    play.py         one episode: invariants, liquidation value
    score.py        a candidate against the panel
    crossplay.py    matrix, mean and Nash ratings, cycles
    stats.py        acceptance test, Holm, power
    freeze.py       the hashes
  noise_floor.py    seed noise floor: train, score, report (docs/phase0.md)
  sanity_gate.py    no loop above L0 until an agent beats passive and random (docs/sanity_gate.md)
  baseline/         Priority 1: re-exports of the evaluator's baseline seats, the mispricing
                    dataset, tuning, official panel scores (docs/baseline.md)
  l0/               Priorities 2, 3, 5: L0 training arms, run directories, behaviour-cloned warm
                    start, the `rsi_mispricing` extension, the sampling preset and profiler
                    (docs/l0.md)
  seedplan.py       Priority 4: the seed stopping rule and power table (docs/seed_plan.md)
  live/             recorder and market-data sources (docs/recorder.md); Phase 6: book parsers,
                    shadow broker and fill models, sim adapter, baselines, risk manager, metrics,
                    pre-registration (registry/), shadow runner, broker interface, IBKR connector,
                    V2 paper check (docs/phase6.md)
  market/           converters into gym-CDA's replay format, and a bundled sample (docs/phase1.md)
  phase1.py         Phase 1 gate: probe, informed seat, conservation, replay (docs/phase1.md)
  calibrate/        Phase 1b: book series (recording, replay CSV, simulator), statistics, the
                    target and distance, the CMA-ES fit and held-out check, the command line
                    (docs/phase1b.md)
  curriculum/       Phase 2: regime space, PSRO meta-game, learnability, the rsi_curriculum
                    gym-CDA extension (docs/phase2.md)
  phase2.py         Phase 2 loop: fixed league vs PSRO vs curriculum, score, report
  learner/          Phase 3: the method menu, equal-budget training, tuning, PBT, the learned
                    rule (a gym-CDA extension) and its ES meta-trainer, mixed leagues (docs/phase3.md)
  phase3.py         Phase 3 command line: tune, run, score, pbt, meta, league, report
                    Phase 3b (in learner/): the architecture space (arch.py), the `lob_cnn`
                    encoder and its `rsi_lob_cnn` extension (lob_cnn.py), ASHA, evolution,
                    seeded PBT and the gate (archsearch.py)
  phase3b.py        Phase 3b command line: space, search, pbt, gate, score, report (docs/phase3b.md)
  evolve/           Phase 4: the candidate guard, the `rsi_evolved` extension, the LLM backends
                    (DeepSeek mutator, Claude Code architect), the proposer document and its
                    self-edits, islands, HGM selection, the archive, the sandbox, the loop
                    (docs/phase4.md)
  phase4.py         Phase 4 command line: init, run, status, report
  conduct.py        conduct checks on order logs (Phases 5 to 7)
  stress/           Phase 5: red-team catalogue, adversaries, logged episodes, stress, transfer,
                    exploitability proxy (docs/phase5.md); Phase 5b: the gap checks and search
                    (gap.py), findings, cases, staged patches, rescore and gate (harden.py), the
                    staged-evaluator worker (staged.py), committed regression cases (cases/)
  phase5.py         Phase 5 command line: redteam, stress, transfer, exploit, report
  phase5b.py        Phase 5b command line: search, harvest, replay, draft, check, export, case,
                    rescore, report (docs/phase5b.md)
  execution/        Phase 5c: the overlay and φ (overlay.py, pinned by the evaluator patch), the
                    staged evaluator change and scorers (scoring.py, staged.py), the objective
                    and risk pass (objective.py), CMA-ES (search.py), V0 replay (replay.py), the
                    RQ12 gate (gate.py) (docs/phase5c.md)
  phase5c.py        Phase 5c command line: space, evaluator-patch, tune, replay-tune, gate,
                    export-phi
  system/           Phase 7: strategy service, ledger, simulated broker, monitoring and drift,
                    promotion gate, go/no-go template (docs/phase7.md, docs/runbook.md)
  phase6b.py        Phase 6b command line: gaps, build, gate, power (docs/phase6b.md); its pieces
                    are live/states.py (market states in shadow reports), curriculum/feedback.py
                    (closed windows, per-state gaps, regimes, the cap, fed windows) and Phase 2's
                    `feedback` arm
  phase7.py         Phase 7 command line: run, status, kill, reset-kill, drift-ref, promote,
                    retrain-plan, gonogo
  llm_agents/       LLM agents (M1, M2): the external seat (view, intents, transport, child),
                    transcripts, the local backend, modes 1-3, the bot guard, the Claude-written
                    bots (bots/) and their vetting, curriculum members, unofficial scores, the
                    bots' red-team attacks (docs/llm_agents.md)
  supervise.py      the watchdog: stall, crash and failure-pattern detection, tree kill
                    (docs/runner.md)
  runner.py         the resumable queue of long runs, with restarts and a retry cap
scripts/windows/    run_queue.ps1, register_task.ps1, queue.example.json for the PC; record.ps1,
                    register_recorder.ps1 for the order-book recorder (docs/recorder.md)
```
