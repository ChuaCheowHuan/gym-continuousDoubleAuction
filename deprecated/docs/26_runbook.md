# 26. Runbook

> **Deprecated.** This is the RLlib implementation's version of this document, kept as it was when the RLlib implementation was deprecated ([MOVED.md](../MOVED.md)). The current gym-CDA is the JAX implementation, and its version is [docs/26_runbook.md](../../docs/26_runbook.md).

The operator's page. Every command in the order you will need it, where each output lands, what
to watch while a run is going, and what to do when it goes wrong. Each command below was run on
the tree this document ships with; the output tree in §26.5 is copied from a real two-iteration
run, not typed from memory.

The detail behind each step lives elsewhere and is linked; this page is the path through it.

Related: [18](18_configuration.md) (every value and where it lives), [19](19_docker.md) (the GPU
image), [20](20_colab.md) (Colab), [11](11_logging_and_observability.md) (what a run records),
[10](10_testing.md) (the suite), [08](08_self_play_league.md) (the league).

---

## 26.0 The loop at a glance

```mermaid
flowchart LR
    I["26.1 Install<br/>venv, requirements, pip -e"] --> C["26.2 Check<br/>pytest, CDA_rand"]
    C --> K["26.3 Configure<br/>config/*.json or --flags"]
    K --> T["26.4 Train<br/>train.train"]
    T --> O["26.5 Outputs<br/>runs/results/&lt;run_id&gt;, chkpt/, runs/episode_data/"]
    O --> W["26.6 Watch<br/>run.log, progress.jsonl"]
    W -->|"disconnect, collapse"| R["26.7 Resume<br/>--restore / --from-checkpoint"]
    R --> T
    O --> V["26.8 Inspect<br/>visualize.run_all"]
    O --> P["26.9 Reward-free tools<br/>probe, compare"]
    P --> K
```

### 26.0.1 Pick a command by goal

Every entry point, by what you want out of it. Each module runs as
`python -m gym_continuousDoubleAuction.<module>`, and the section named on each command box has the
full invocation.

```mermaid
flowchart LR
    G(("What do you<br/>want to do?"))

    G --> S["See the exchange work,<br/>no learning"]
    S --> S1["CDA_rand --steps 200 --agents 4<br/>add --render for every step · 26.2"]

    G --> V["Check the install"]
    V --> V1["pytest deprecated/gym_continuousDoubleAuction/test<br/>then test/integration · 26.2"]

    G --> T["Train a league"]
    T --> T1["train.train<br/>--config, --iters, --seed · 26.4"]
    T --> T2["train.train --restore<br/>or --from-checkpoint · 26.7"]
    T --> T3["CDA_train.ipynb<br/>Colab or docker · 20, 19"]

    G --> I["Read a finished run"]
    I --> I1["visualize.run_all<br/>every chart · 26.8"]
    I --> I2["train.evaluate --checkpoint<br/>roll episodes, no learning · 26.9.1"]
    I --> I3["train.export --checkpoint<br/>weights out as a torch file · 26.9.2"]

    G --> E["Study encoders<br/>without the reward"]
    E --> E1["train.probe --encoders<br/>microstructure targets · 26.9"]
    E --> E2["cda_jepa.pretrain --out<br/>JEPA on observations alone (cda-jepa) · 26.9"]
    E --> E3["train.compare --encoders --seeds<br/>multi-seed protocol, --set FIELD=VALUE · 26.9"]
```

`CDA_rand` and the notebook live at the package root; everything else is under `train/` or
`visualize/`.

---

## 26.1 Install

The install commands are in [00](00_getting_started.md) §0.3, with the hardware and measured run
times in §0.2. Python **3.12** only; on a GPU box use the Docker image in [19](19_docker.md), and
on Colab follow [20](20_colab.md).

---

## 26.2 Check the install

The three checks CI runs (the unit suite, a random-agent episode, the integration suite) are in
[00](00_getting_started.md) §0.4. `pytest` is the only runner that works; `python test_x.py`
defines classes and exits ([10](10_testing.md) §0).

`CDA_rand` also takes `--init-cash` (each trader's starting cash; the default is in
`cli_defaults.json` under `cda_env_rand`). It must be above 0: at 0 the env refuses to start, because
a trader's private state is normalised by its starting NAV.

To see the env work step by step, ask for the render, which writes at DEBUG:

```bash
python -m gym_continuousDoubleAuction.CDA_rand --steps 5 --agents 2 --render
```

---

## 26.3 Configure

Every value a run uses is in one of five JSON files under `config/`; no Python file holds a
default ([18](18_configuration.md)). For training the file is `config/train_config.json`, and
precedence is:

```
config/train_config.json  ->  --config <other.json>  ->  explicit flags
```

Edit the file for a change you want kept; pass a flag for a one-off. Flags are the field names
with dashes; `--help` lists them:

```bash
python -m gym_continuousDoubleAuction.train.train --help
```

Groups and what they own ([18](18_configuration.md) §1 and §5):

| Group | Owns | Examples |
|---|---|---|
| `environment` | the market and the reward | `num_agents`, `num_trained_agents`, `init_cash`, `max_step` (or `episode_length_mode: random` with `max_step_min` / `max_step_max`), `tick_size`, `book_mode`, the six reward coefficients |
| `rollouts`, `learner` | where sampling and learning run | `num_env_runners`, `sample_timeout_s`, `num_gpus_per_learner` |
| `ppo`, `optimizer` | the update | `lr`, `num_epochs`, `fcnet_hiddens`, `adam_betas` |
| `encoder` | which network encodes the observation | `encoder_type`, `encoder_specs`, `pretrained_encoder_path` |
| `extensions` | installed add-ons such as Continual Backprop (cda-cbp), none by default | `extensions_enabled`, `extension_settings` |
| `league_self_play` | champion promotion and the episode record | `std_dev_multiplier`, `episode_data_dir`, `strict_nav_check` |
| `run` | iterations, checkpoints, logging, seed | `num_iters`, `chkpt_freq`, `log_base_dir`, `run_id`, `is_restore`, `seed` |

Two rules worth knowing before the first edit:

- **A missing key raises; an unknown key raises.** A typo in a JSON key is a hard error at
  startup, not a silently ignored value ([18](18_configuration.md) §1.1).
- **`loss_multiplier` must stay 1.0.** Any other value makes the game negative-sum and passing a
  dominant strategy ([S1-3](../../docs/29_fixed_issues.md#s1-3--doing-nothing-is-a-dominant-strategy-verified-fixed)).

For a machine-shaped choice (how many CPUs, whether there is a GPU, where the filesystem is) use
`config/runtime_profiles.json` via the notebook or `train.runtime`, not `train_config.json`
([18](18_configuration.md) §8).

---

## 26.4 Train

The default run is 16 iterations of 8 agents, 2 trainable, 4,096-step episodes, 4 episodes per
iteration, sampling in the driver process:

```bash
python -m gym_continuousDoubleAuction.train.train
```

A short run to see the machinery move, which is what §26.5's output tree comes from:

```bash
python -m gym_continuousDoubleAuction.train.train \
    --iters 2 --agents 4 --trained-agents 2 --max-step 64 \
    --chkpt-freq 1 --episode-sample-every 1 --seed 0 --run-id run_runbook
```

Every path a run writes is resolved against the **working directory** you launch from
(`log_base_dir` and `episode_data_dir` are relative in the shipped config), so launch from the
repository root or from one directory you keep for runs.

What the terminal shows, in order:

1. `run id: ... ` and `run log: ...` - the run directory and its log file.
2. `modules: [...] | trainable: [...] (encoder mlp) | frozen random baselines: [...]`.
3. Per episode, at INFO: a NAV verification table ending `Conserved (within 1e-06)`.
4. Per iteration: `iteration N league stats: mean=... std=... threshold=... best_trainable=...`
   then `iter N/M | env steps sampled: ... | module returns: {...} | vf_explained_var: ...`.
5. `checkpoint at iter N: .../chkpt/iter_0000N` on every `chkpt_freq`-th iteration and at the end.

Flags that change what a run does (the others are in `--help`, and every one has a `TrainConfig`
field of the same name): `--env-runners` sets `num_env_runners` (0 samples in the driver),
`--envs-per-runner` sets `num_envs_per_env_runner` (environments each runner steps), and
`--gpus-per-learner` sets `num_gpus_per_learner` (0 trains on CPU).

To train with a separately installed extension such as DiscoRL, install the package and list its
name in the `extensions` group of the config you pass with `--config`
([30](30_extensions.md) §7). Nothing changes until the name is listed.

To use more than one core, raise `num_env_runners` and read [09](09_distributed_training.md)
first, especially about `sample_timeout_s`: an iteration whose runners time out trains on
**nothing** and still checkpoints, and the log line for it says so
(`iter N trained on no samples`).

---

## 26.5 Where the outputs land

From the two-iteration command above, launched at the repository root:

```
runs/
├── results/
│   ├── chkpt/                      shared across runs, NOT per run (see 26.7)
│   │   ├── iter_00001/             an RLlib checkpoint + league_state.json
│   │   └── iter_00002/
│   └── run_runbook/                one directory per run_id
│       ├── progress.jsonl          one JSON object per iteration, the full result dict
│       └── run.log                 this package's log, rotating, 10 MB x 5
└── episode_data/
    └── run_runbook/
        └── episodes.<pid>.<seq>.parquet   one row per (episode, step, agent)
```

| Output | What it is | Bounded by |
|---|---|---|
| `runs/results/<run_id>/progress.jsonl` | Every iteration's result dict: `env_runners.*`, `learners.<module>.*`, `league.*`, timers | one line per iteration |
| `runs/results/<run_id>/run.log` | The narrative: NAV tables, league statistics, warnings, the ERROR before a strict stop. With `num_env_runners > 0` each runner writes its own `run.<pid>.log` beside it | `file_max_bytes` x `file_backup_count` |
| `runs/results/chkpt/iter_<n>/` | Full `Algorithm` save plus `league_state.json`, the champion bookkeeping | `chkpt_keep` newest kept, by mtime |
| `runs/episode_data/<run_id>/*.parquet` | The per-step record of every info field for one episode in `episode_sample_every` | `episode_max_bytes` per writer |

Set `--no-episode-data` to switch the record off entirely; it is ~34 MB per 4,096-step episode at
8 agents ([11](11_logging_and_observability.md) §1.6, §5.2.2).

---

## 26.6 What to watch while it runs

The three failure modes a returns curve cannot show, and the number that shows each
([11](11_logging_and_observability.md) §1.2 and §1.7, [29](../../docs/29_fixed_issues.md)):

| Watch | Where | Healthy | Unhealthy means |
|---|---|---|---|
| `vf_explained_var` per trainable module | the `iter N/M` log line; `learners.<module>.vf_explained_var` in `progress.jsonl` | rises from noise toward positive values over the first iterations | stuck near 0 for the whole run: the critic is not learning (S1-1's symptom) |
| `pass_action_fraction` | `env_runners.pass_action_fraction` | well below 1.0 and not trending to it | trending to 1.0: the league has collapsed to doing nothing (S1-3's symptom); `min_champion_trades` refuses to promote such a policy (S3-11) |
| `order_rejection_fraction` | `env_runners.order_rejection_fraction` | small | high: agents quote past their cash every step and see nothing for it |
| `obs_clip_fraction` | `env_runners.obs_clip_fraction` | exactly 0.0 | anything else: the market has escaped a bound in `observation_bounds` and the policy is being shown a clipped value ([05](05_observation_space.md) §1.2); widen the bound, or accept the clip knowingly |
| `nav_conservation_error` | `env_runners.nav_conservation_error`; `Conserved` lines in `run.log` | exactly 0.0 | anything else stops the run under `strict_nav_check`; the ledger is corrupt |
| `league.promoted`, `league.idle_modules` | `progress.jsonl` `league` block | promotions every few iterations; idle 0 | idle > 0 for many iterations: an opponent is never drawn ([08](08_self_play_league.md) §7) |
| `iter N trained on no samples` | `run.log` WARNING | absent | present: raise `sample_timeout_s` or shrink the batch ([09](09_distributed_training.md)) |

`progress.jsonl` is plain JSON lines; the quickest reader is a one-liner:

```bash
python - <<'PY'
import json
for line in open("runs/results/run_runbook/progress.jsonl"):
    r = json.loads(line); er = r["env_runners"]
    print(r["training_iteration"], er.get("module_episode_returns_mean"),
          "pass", round(er.get("pass_action_fraction", float("nan")), 3),
          "league", r.get("league", {}).get("size"))
PY
```

---

## 26.7 Resume a run

Checkpoints are under `runs/results/chkpt/`, **shared across runs on purpose**: a restore after a
disconnect has to find the newest save whoever wrote it ([08](08_self_play_league.md) §8). Two
consequences:

- A fresh run into a directory that already holds checkpoints logs a WARNING naming them. Until
  it passes their iteration numbers, a `--restore` would pick the stale one. Move them, or use a
  new `--log-base-dir`.
- `num_iters` is a **target**, not an amount: resuming a 16-iteration run at 9 does 7 more. Pass
  `--iters-is-delta` to run `num_iters` more from the restore point.

```bash
# newest readable checkpoint under runs/results/chkpt, same run directory as before
python -m gym_continuousDoubleAuction.train.train --restore --run-id run_runbook

# a specific save, e.g. to roll back past a league that collapsed
python -m gym_continuousDoubleAuction.train.train \
    --from-checkpoint runs/results/chkpt/iter_00001 --run-id run_runbook --iters 4
```

> **Only restore a checkpoint you produced or trust.** A checkpoint stores pickled code — RLlib
> unpickles its `class_and_ctor_args` with `ray.cloudpickle`, and the callback and config travel
> with it — so a folder from someone else can run arbitrary code on load. The same applies to
> `train.evaluate --checkpoint`, `train.export --checkpoint` and the probe's `--checkpoint`. The
> pretrained-encoder weights path is the safe exception: it uses `torch.load(...,
> weights_only=True)` and reconstructs no classes. The sidecar also records the Python minor; a
> checkpoint from another minor is refused before unpickling ([18](18_configuration.md) §5.2).

How a save is written and how a restore picks one:

```mermaid
flowchart TD
    subgraph SAVE["Every chkpt_freq iterations, and at the end"]
        direction LR
        S1["algo.save to iter_NNNNN.tmp"] --> S2["write league_state.json beside it<br/>(champions, layout stamp)"]
        S2 --> S3["rename to iter_NNNNN<br/>(an interrupted save never looks complete)"]
        S3 --> S4["prune to the chkpt_keep newest, by mtime"]
    end
    subgraph LOAD["train.train --restore / --from-checkpoint"]
        L0["take the run lock on chkpt/<br/>(a second live run is refused)"] --> L1{"--from-checkpoint given?"}
        L1 -->|"yes"| L2["exactly that save"]
        L1 -->|"no"| L3["every iter_* save, newest first"]
        L2 --> L4{"layout stamp matches<br/>this code?"}
        L3 --> L4
        L4 -->|"no"| X["refuse"]
        L4 -->|"yes"| L5{"readable?"}
        L5 -->|"no, pinned"| X
        L5 -->|"no, newest-first"| L3b["fall back to the previous save"]
        L3b --> L4
        L5 -->|"yes"| L6["check config fits the weights,<br/>reconcile the league sidecar"]
        L6 --> L7["continue to num_iters"]
    end
    SAVE ~~~ LOAD
```

A restore rebuilds the algorithm from the checkpoint's own config and **ignores** most of
`train_config.json`. The run says which values it ignored, and refuses outright when the change
would not fit the weights (`num_agents`, `n_hist`, the encoder) or would silently not apply
(`extensions_enabled`, `adam_betas`). Read the message; it names the key. Comparing architectures or
switching an extension such as Continual Backprop on means a fresh run in a new `log_base_dir`
([18](18_configuration.md) §5.3, [30](30_extensions.md) §5).

---

## 26.8 Inspect a finished run

Every chart in `visualize/` from one command. It reads the newest run under `runs/episode_data/` and
`runs/results/` relative to the working directory, and writes PNGs to
`visualize_paths.chart_dir` — by default the repository's `runs/visualize/chart/`, resolved from
the package directory rather than the working directory, so it works from the repository root.
The text and JSON dumps of the latest episode (`inspect_latest_episode.py` and
`inspect_latest_episode_json.py`) go to `visualize_paths.dump_dir` the same way, by default
`runs/visualize/json/`:

```bash
python -m gym_continuousDoubleAuction.visualize.run_all
python -m gym_continuousDoubleAuction.visualize.run_all --run-dir runs/episode_data/run_runbook \
    --training-run-dir runs/results/run_runbook --agent-id agent_1 --episode-id <episode id>
python -m gym_continuousDoubleAuction.visualize.run_all --out-dir /tmp/charts
```

`--episode-id` picks one episode from `--run-dir`; without it the most recent is plotted.
`--out-dir` overrides the configured chart directory; a relative path is resolved against the
package directory, like the configured one.

The generated December 2026 reference charts are preserved in the [visualization snapshot archive](../../docs/history/visualization-snapshots/2026-12-17/README.md). New chart PNGs are generated into the configured output directory and locally ignored by Git. The older August–September RLlib outputs on Huan's PC are archived under `runs/archive/legacy-rllib-output/`, with the original repository-root and package-root directory structures preserved. To inspect those recordings while training is paused, pass the corresponding archived `episode_data/<run_id>` and `results/<run_id>` paths explicitly, or restore the archived output directory structure. The Stage 1c and Stage 2 JAX run evidence remains in `runs/`.

Produces `orderbook`, `nav`, `nav_drawdown`, `cumulative_rewards`, `reward_decomposition`,
`execution_quality`, `modules` and `training` visualisations. The `modules` chart assumes the
trainable/baseline split from `train_config.json`; pass `--trained-agents` if the run used
another.

The Parquet record itself is one `pandas.read_parquet` away, with one row per
(episode, step, agent) and every `info` field as a column ([11](11_logging_and_observability.md)
§1.1, §1.7 and §5).

---

## 26.9 Reward-free tools: probe and pretrain

Both exist because the reward could not settle an encoder comparison
([23](23_probe_harness.md)). Pretraining is the cda-jepa package's, with the `jepa`
encoder ([30](30_extensions.md) §9). Both take a corpus from random-agent
rollouts by default, or from a run's episode record with `--parquet`, which is the better corpus
once a run exists.

```bash
# score untrained encoders on microstructure targets; a report, no training
python -m gym_continuousDoubleAuction.train.probe --encoders mlp transformer \
    --parquet runs/episode_data/run_runbook

# score a checkpoint's module alongside them
python -m gym_continuousDoubleAuction.train.probe \
    --checkpoint runs/results/chkpt/iter_00002 --module-id policy_0

# with cda-jepa installed: pretrain a JEPA encoder on observations alone, then point a run at it
python -m cda_jepa.pretrain --out pretrained/jepa --steps 300
# ... set encoder_type "jepa", extensions_enabled ["jepa"] and
#     pretrained_encoder_path "pretrained/jepa" in train_config.json
python -m gym_continuousDoubleAuction.train.probe --pretrained pretrained/jepa \
    --pretrained-encoder jepa
```

`--pretrained-encoder` defaults to `cda_probe.pretrained_encoder` (`jepa`). The pretrainer's flags,
defaults and what to watch while it runs are cda-jepa's
(docs/pretraining.md).

**Comparing encoders** is one command, the protocol of [18](18_configuration.md) §5.5: every
(encoder, seed) is a separate run with the seed pinned, the final checkpoint is probed against one
shared corpus, and the table reports means ± standard deviations across seeds:

```bash
# the real thing: three seeds, default iteration count, every encoder you name
python -m gym_continuousDoubleAuction.train.compare --encoders mlp transformer lstm \
    --seeds 0 1 2 --out compare_out

# a smoke test of the path, seconds not hours
python -m gym_continuousDoubleAuction.train.compare --encoders mlp transformer --seeds 0 1 \
    --iters 1 --agents 4 --trained-agents 2 --max-step 64 --episodes-per-iter 2 \
    --probe-episodes 1 --probe-steps 128 --horizons 1 5 --out compare_smoke

# the same protocol under another regime: --set overrides any TrainConfig field for every run
python -m gym_continuousDoubleAuction.train.compare --encoders mlp transformer --seeds 0 1 2 \
    --set book_mode=levels --out compare_levels
python -m gym_continuousDoubleAuction.train.compare --encoders mlp transformer --seeds 0 1 2 \
    --set action_mask=false --out compare_unmasked
python -m gym_continuousDoubleAuction.train.compare --encoders mlp transformer --seeds 0 1 2 \
    --set step_clearing=batch --out compare_batch          # or --set matching_rule=pro_rata
```

`--probe-seed` seeds the shared probe corpus (with `--probe-episodes` and `--probe-steps`), and
`--no-probe` skips the corpus and the probe, leaving only the training metrics.

Output: `compare_out/compare_results.json` (every per-run number) and
`compare_out/compare_table.md`. The `separated on` column names metrics where one encoder's mean
sits clear of every other's by more than both standard deviations, and only with three or more
seeds a side; below that the footer says the table is a smoke test, and it is right.

### 26.9.1 Use a trained checkpoint

Roll episodes with a checkpoint's policies and no learning ([S4-12](../../docs/29_fixed_issues.md#s4--minor)). The checkpoint's own mapping function assigns modules to agents, so the random baselines
and any champions play their parts; the trainable modules act through the same inference path
the env runner uses.

```bash
python -m gym_continuousDoubleAuction.train.evaluate --checkpoint runs/results/chkpt/iter_00016 \
    --episodes 4 --seed 0 --out eval.json
python -m gym_continuousDoubleAuction.train.evaluate --checkpoint runs/results/chkpt/iter_00016 \
    --episodes 4 --seed 0 --deterministic --max-step 512
```

The log gets a table per module: return, NAV change, trades, and the pass, rejected and unmatched
fractions, as means over the agent-episodes that module played. `--seed` pins episode seeds
(episode i uses seed + i) and seeds torch and every module's action space from it, so two
checkpoints evaluated with the same seed face the same price anchors and opponent draws, one
checkpoint's sampled actions repeat, and the difference is the policies. `--max-step` also pins
`max_step_min` and `max_step_max` when the checkpoint trained with `episode_length_mode: random`,
which ignores `max_step`. A checkpoint from another
observation or action layout is refused by name, and so is one trained with an extension, or
pickling a class, that this install lacks: `evaluate` runs the same restore guards as a training
resume ([30](30_extensions.md) §5).


### 26.9.2 Take a policy's weights out of a checkpoint

The other half of "use a trained policy" ([14](14_perspective_ai_engineer.md) §5.9): not running
it, but getting the network out. `league_state.json` beside every checkpoint names the champions,
so the winner can be chosen without unpickling anything.

```bash
# what this checkpoint holds: its modules, its champions, which scored best
python -m gym_continuousDoubleAuction.train.export \
    --checkpoint runs/results/chkpt/iter_00016 --list

# the best champion's weights, as a plain torch file
python -m gym_continuousDoubleAuction.train.export \
    --checkpoint runs/results/chkpt/iter_00016 --out champion.pt

# a specific module instead
python -m gym_continuousDoubleAuction.train.export \
    --checkpoint runs/results/chkpt/iter_00016 --module-id policy_1 --out policy_1.pt
```

The file is a `torch.save` of the `state_dict` plus the module id and class, the checkpoint and
iteration, the promotion record, and the layout stamp — weights without that stamp read the wrong
observation as soon as the layout moves ([17](../../docs/17_changelog.md) §47.5).

Two things it is not. The default module is a **guess**: a champion's `return` ranks it against
the league of the iteration it was promoted in, so two champions' returns are not comparable.
Settle it with `train.evaluate --seed` (§26.9.1) and pass the winning module id back with
`--module-id`. And it is not a frozen graph: reloading the file still needs `ray[rllib]` and this
package, because the architecture is rebuilt from the checkpoint's own spec rather than written
down a second time. There is still no TorchScript or ONNX export.

To run what you exported, the inference path is `evaluate.act` — `forward_inference`, the module's
own distribution class, then `unsquash_action`. Skipping that unsquash hands the env a `size`
outside its range on about half the samples, which it clips to an end of the range. The action mask travels inside the observation and is
applied inside the module, so nothing extra is needed for it.

---

## 26.10 Troubleshooting

| Symptom | Cause | Do |
|---|---|---|
| `pip install -r requirements.txt` fails on scipy | Python is not 3.12 | build the venv with `python3.12` |
| `FileNotFoundError: Could not locate the config/ directory` | package imported from a copy without the config tree | `pip install -e .` from the checkout, or set `CDA_CONFIG_DIR` to a `config/` directory |
| `KeyError: train_config.json: ... has no key` | a key was removed or misspelled in a config file | restore it; every field must be present ([18](18_configuration.md) §1.1) |
| `ValueError: ... unknown config keys` | a key in `--config` or a profile names no `TrainConfig` field | fix the spelling; see `--help` for names |
| `iter N trained on no samples` | remote runners did not deliver the batch in `sample_timeout_s` | raise `--sample-timeout`, or lower `--max-step` / `num_episodes_per_iter` ([09](09_distributed_training.md) §5, [18](18_configuration.md) §5.1) |
| `Cannot restore: the configuration changes the shape of the problem` | a structural key differs from the checkpoint | revert the key, or start fresh in a new `--log-base-dir` |
| `Cannot restore: these keys are read when the Learner class is chosen` | `adam_*`, `extensions_enabled` or an `ext.<name>.*` setting changed alongside `--restore` | same: fresh run. For a checkpoint trained with Continual Backprop, enable `cbp` with the settings it used ([30](30_extensions.md) §8) |
| `This checkpoint was trained with Continual Backprop ... Install the cda-cbp package` | resuming a CBP checkpoint without the package | `pip install -e packages/cda_cbp` from the checkout (after `git submodule update --init packages/cda_cbp/third_party/loss-of-plasticity`), then enable `cbp` ([30](30_extensions.md) §8) |
| `it was trained with extension(s) <name> <version>, which are not installed here` | `--restore` or `train.evaluate` on a checkpoint whose run enabled an extension this install lacks | install that package (the version recorded is the one it ran), or start a fresh run ([30](30_extensions.md) §5) |
| `... Continual Backprop moved out of gym-continuousDoubleAuction into the cda-cbp package` | a config or `--set` still names a `cbp_*` key | move it to `extension_settings.cbp` without the prefix ([30](30_extensions.md) §8) |
| `NavConservationError` stops the run | the ledger created or destroyed cash | a bug, not a tuning problem: keep the run directory and the episode Parquet, open an issue with `run.log`'s `NAV conservation VIOLATED` block |
| `checkpoint is already at iteration N, at or past the target` | `num_iters` is a target and the restore is past it | raise `--iters` or pass `--iters-is-delta` |
| `already holds N checkpoint(s) from an earlier run` | fresh run into a used `runs/results/chkpt` | harmless now; dangerous with a later `--restore`. Move them or change `--log-base-dir` |
| `champion_1` never appears, `league.promoted` stays 0 | `std_dev_multiplier` threshold never cleared, the best trainable traded under `min_champion_trades` (`league.refused_passive` is 1), or an idle opponent | read `league stats` lines; [08](08_self_play_league.md) §10 |
| every `module_episode_returns_mean` is `-0.0` / tiny | rewards are fractions of starting NAV, so 1e-3 is a real move | expected; compare modules to each other, not to 1 |
| `--render` prints nothing | render writes at DEBUG | `CDA_rand --render` raises the level itself; elsewhere set `cda_log_level` `DEBUG` |
| `python test_x.py` does nothing | the suite is pytest-native | `python -m pytest path/to/test_x.py` |

---

## 26.11 Before you push

The commands CI runs, the checks the suite adds (pyflakes, `mypy`, `ruff format`, the link
checker), the packaging job and where a change is recorded are in
[CONTRIBUTING.md](../../docs/CONTRIBUTING.md) §3–§4.
