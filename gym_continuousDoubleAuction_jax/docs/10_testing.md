# Testing

How the JAX package is shown to behave like gym-CDA, and what is in the suite. The method is the plan's
([parity_plan.md](../../packages/cda_selfplay/docs/parity_plan.md) section 4); each phase's document says what it checked and how.

```bash
python -m pytest gym_continuousDoubleAuction_jax/test -q      # 954 tests, about 30 minutes on CPU
python -m pytest gym_continuousDoubleAuction_jax/test/test_money.py -q
```

## The four kinds of check

1. **Differential tests.** The same seeded inputs, and the same explicit random draws, go to gym-CDA's code and the JAX code, and the
   outputs must be equal: the order book on thousands of seeded operations, the ledger over random action streams, a whole episode
   step by step, the PPO loss and every gradient against RLlib's own learner, the league against gym-CDA's `League`, the checkpoint
   and recorder functions on identical trees, the probe's targets, scores and report. Money is integer, so "equal" means equal.
2. **Golden fixtures** (`test/golden/`, 450 of the tests): outputs of gym-CDA generated once and stored, so a test does not need to
   run gym-CDA's side. `python gym_continuousDoubleAuction_jax/test/golden/generate.py` regenerates them, on purpose only.
3. **Mutation checks.** After the tests pass, bugs are planted one at a time (a dropped term, an off-by-one, a swapped sign) and the
   tests must fail. A survivor is either an equivalent change (documented in the phase's text) or a missing test (added). The count
   of each phase is in its `phase*.md`.
4. **Invariants.** Money is conserved (`sum(NAV) + fees` is the starting cash, exactly) after every episode of every rollout, and the
   run stops on a violation ([phase5.md](phase5.md), 5f).

A test that needs a second implementation says so by importing gym-CDA's module, so the package's CI job installs gym-CDA. Tests
that need pyarrow or matplotlib use `importorskip` or the job installs the extra (`.[plot]`).

## The inventory (954 tests)

| File | Tests | What it covers |
| --- | ---: | --- |
| `test_golden_fixtures.py` | 450 | stored gym-CDA outputs: order book streams, batch scenarios, fees |
| `test_money.py` | 35 | the integer money scale, fee rates, limits |
| `test_account.py` | 35 | the ledger against gym-CDA's `Account`; on initial margin, exact and field for field the old ledger at 1.0 |
| `test_place_order.py` | 24 | placing and settling orders |
| `test_orderbook.py`, `test_orderbook_batch.py` | 21, 4 | the book and batch clearing |
| `test_trader.py` | 16 | trader decisions; the cash check on margin |
| `test_action_helper.py` | 9 | action decoding |
| `test_state_helper.py` | 14 | the observation: public, private, tape, bounds |
| `test_reward_and_done.py`, `test_terminal_value.py` | 9, 18 | reward, bankruptcy, terminal valuation |
| `test_liquidation_helper.py` | 17 | margin, book close-out, ADL, gradual mode; liquidations on initial margin with money conserved exactly |
| `test_info_helper.py`, `test_exogenous.py` | 4, 14 | the info record (a full book side's visible rejection), the background market |
| `test_exchg_helper.py`, `test_batch_flow.py` | 7, 14 | the step, whole episodes against gym-CDA |
| `test_market_variety.py` | 23 | `market_variety`: gym-CDA's refusals, `step_clearing` refused, the uniform and independent draw on every account, a seeded reset repeating its market, and an episode under a drawn market equal to one configured with it |
| `test_env.py` | 11 | `reset`, `step_auto`, batching, `CDA_rand`, the layout stamp |
| `test_policy.py` | 12 | the network, the action distribution and mask against an RLlib module; the Beta size head against scipy, the log mapping, the size-distribution guard |
| `test_ppo.py` | 8 | GAE, the loss, the gradients and Adam steps against RLlib's learner |
| `test_rollout.py` | 16 | collection, per-episode GAE, the minibatch stream, the horizon as a true end |
| `test_league.py` | 19 | promotion, eviction, the sidecar, the opponent pool; the head-to-head gate, fixed-seat evaluation, the payoff matrix and Elo |
| `test_checkpoint.py` | 7 | saves, retention, restore checks, the layout stamp |
| `test_episode_record.py` | 7 | the recorder against gym-CDA's Parquet output |
| `test_run_driver.py` | 30 | statistics, the NAV audit and the capacity guard, the run loop, restore, evaluation, the CLI, the market presets, the staggered start, the league's gate and measures, the batch under a random horizon |
| `test_visualize.py` | 5 | every chart from a JAX run's own files |
| `test_probe.py` | 8 | the probe against gym-CDA's |
| `test_instruments.py` | 9 | the research instruments that read arrays (7g-i): stylized facts and their bands, ridge probes, lean-move and position gap, plasticity monitors and alarms, the census pass and attribution alarms, against `cda_selfplay.instruments` on recorded inputs (`golden/instruments.json`), and by hand |
| `test_research_record.py`, `test_known_truth.py` | 6, 6 | the exchange's record of an episode and the census, accounting and attribution over it, and the told-value market of K1, against recorded `cda_selfplay` episodes (`golden/research_record.json`), the alarms by hand, a batch snapshot and the refusals |
| `test_k1.py` | 6 | the K1 runner (7h-i): the research PPO settings on the trainer, the told overlay at every reset, the verdict by hand and a two-iteration run end to end |
| `test_stage2.py` | 26 | the Stage 2 runner (7h-ii): the plan and curriculum against `cda_selfplay`'s, the judge against its fixture (`golden/stage2_judge.json`), the market each phase builds, the shared network's batch, the schedule and the checkpoints (training stubbed), and a small seed through the real trainer |
| `test_research_value.py`, `test_research_signals.py`, `test_research_need.py`, `test_research_reward.py`, `test_research_action.py`, `test_research_ranges.py`, `test_research_fees.py`, `test_research_seats.py` | 7, 8, 7, 10, 8, 10, 7, 7 | the research layer's hidden value, signals, need traits, settlement, three-head action, per-episode ranges, fees, matching, random seats and sitting out against `cda_selfplay` (golden fixture, regenerated and compared), and the overlay's wiring |

`worldkit.py` is the shared harness (a gym-CDA world and a JAX world fed the same events). When a test file is added, this table, the
total above and the README's phase list move together ([AGENTS.md](../../AGENTS.md) rule 7).

## CI

The `jax-port` job of `.github/workflows/tests.yml` installs gym-CDA with CPU torch, the `plot` extra, CPU JAX and optax, and runs the suite with `JAX_PLATFORMS=cpu`. The suite
is about 78 minutes on one CPU and the job once ran 57 minutes against its 60-minute limit, so it runs in **four shards**, one matrix job each
(time limit 60 minutes each), split by measured time (issue #526): `core` (every file not listed below, by construction, so a new test file
cannot be left out; 15.7 minutes on one CPU), `train` (the training stack's files, `TRAIN` in `tools/jax_test_shards.py`; 19.2), `research`
(the `test_research_*.py` files not in `RUNNERS`; 20.3) and `runners` (the K1 and Stage 2 runners, the told-value market, the instruments
and three of the research layer's slower files, `RUNNERS`; 22.4). With three shards `core` held the runners by their names alone and
took 29.5 minutes, beside `research`'s 29.0. `test_jax_shards.py` (in gym-CDA's suite) checks that the shards partition the files and that
the workflow's matrix is the shards. To run one locally: `python -m pytest $(python tools/jax_test_shards.py research) -q`. No test needs a GPU; GPU speed is measured by `bench/` on the author's PC and
reported in [phase4.md](phase4.md).
