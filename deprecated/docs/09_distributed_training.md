# 9. Distributed Training: `num_env_runners` and `num_learners`

> **Deprecated.** This document describes the RLlib implementation, which moved to `deprecated/` ([MOVED.md](../MOVED.md)). The JAX implementation runs in one process, a batch of environments on one device, so it has no env runners or learner processes to distribute. The current gym-CDA is the JAX implementation: see its [documentation map](../../gym_continuousDoubleAuction_jax/docs/map.md).

What these two `TrainConfig` / `AlgorithmConfig` settings do, how they interact with league-based
self-play, and what goes wrong at non-default values if code assumes a single process.

Related: [08_self_play_league.md](../../docs/08_self_play_league.md) (what runs in the callback these
settings distribute), [10_testing.md](../../docs/10_testing.md) §6
(`TestLeagueWiringRemoteEnvRunners`, `TestLeagueWiringRemoteLearner`).

---

## 1. What each one controls

Both are
[`ray.rllib.algorithms.algorithm_config.AlgorithmConfig`](https://github.com/ray-project/ray/blob/master/rllib/algorithms/algorithm_config.py)
settings, exposed on this repo's [`TrainConfig`](../gym_continuousDoubleAuction/train/config.py).
They control two independent axes of parallelism:

| Setting | Controls | Default in `TrainConfig` |
|---|---|---|
| `num_env_runners` | How many separate processes **collect experience** (step the environment, produce batches) | `0` |
| `num_learners` | How many separate processes **compute gradients** (forward/backward pass, optimizer step) | `0` |

They compose independently. `num_env_runners=4, num_learners=1` — four processes sampling, one
GPU process training — is a normal production shape.

At `0`, there is no separate process for that role; the work happens inline in the driver (the
process that calls `algo.train()`). At `N > 0`, `N` Ray actors do that work instead, and the
driver only orchestrates.

**Why this matters more than it looks like it should:** at `num_env_runners=0` and
`num_learners=0`, the driver's
[`SelfPlayCallback`](../gym_continuousDoubleAuction/train/callbk/league_based_self_play_callback.py)
instance *is* the object doing the sampling, and the driver's `LearnerGroup` *is* local. The
moment either setting goes above `0`, that stops being true. §4 lists what goes stale across that boundary and the guards and
regression tests, run at the non-default value, that keep it from mattering.

---

## 2. `num_env_runners`

### 2.1 What gets created

`num_env_runners=N` creates `N` remote `MultiAgentEnvRunner` actors — each a separate OS process,
potentially on a separate machine in a Ray cluster. Each one holds:

- its own copy of `continuousDoubleAuctionEnv` (`num_envs_per_env_runner` copies, vectorized, if
  greater than 1),
- its own copy of every module's weights (`policy_0`, `policy_1`, the frozen `RandomRLModule`
  baselines, and any `champion_N` snapshots),
- its own **pickled copy** of `SelfPlayCallback`, frozen at the moment the actor was constructed
  and never automatically kept in sync afterwards.

A local `EnvRunner` always exists in the driver too (`algo.env_runner`). At `num_env_runners=0`
it is the *only* one and does all the sampling. At `N > 0` it still exists but is idle for
sampling purposes — the remote actors do the work. (It is still used for
`RLModuleSpec.from_module` when a champion is created; see
[08_self_play_league.md](../../docs/08_self_play_league.md) §5.2.)

### 2.2 One training iteration, worked example

```python
cfg = TrainConfig(
    num_agents=8,
    num_trained_agents=2,
    num_env_runners=2,
    num_envs_per_env_runner=2,
)
```

This creates 2 actors, each running 2 environment copies — 4 CDA environments total, 8 agents
each, split across 2 processes plus the driver.

```mermaid
flowchart TB
    subgraph D["Driver process"]
        ALG["Algorithm"]
        LGP["LearnerGroup (num_learners = 0: in-process)"]
        CB["the real SelfPlayCallback<br/>the only champion pool"]
        LER["local EnvRunner (idle for sampling)"]
    end

    subgraph R1["EnvRunner actor 1 — separate process"]
        E1["env copy A, 8 agents"]
        E2["env copy B, 8 agents"]
        C1["its OWN pickled SelfPlayCallback<br/>+ its own EpisodeRecorder<br/>+ its own copy of every module's weights"]
    end

    subgraph R2["EnvRunner actor 2 — separate process"]
        E3["env copy C, 8 agents"]
        E4["env copy D, 8 agents"]
        C2["its own pickled SelfPlayCallback<br/>+ its own EpisodeRecorder<br/>+ its own copy of every module's weights"]
    end

    ALG -->|"sample()"| R1
    ALG -->|"sample()"| R2
    R1 -->|"batch + metrics"| LGP
    R2 -->|"batch + metrics"| LGP
    CB -->|"add_module, force-pushed weights,<br/>refreshed mapping fn"| R1
    CB -->|"add_module, force-pushed weights,<br/>refreshed mapping fn"| R2
```

Per `algo.train()` call:

1. **Sampling is dispatched** to both actors over Ray RPC. The driver runs no environment steps
   itself.
2. **Each actor steps its envs independently, in parallel.** For every agent slot in every
   episode, `SelfPlayCallback.get_mapping_fn` (using *that actor's own*
   `config.policy_mapping_fn`) picks which module plays it; the chosen module runs inference
   locally on that actor, using weights already resident there — no round-trip to the driver per
   step.
3. **Each actor returns its batch** to the driver once episodes finish or hit `max_step`.
4. **The driver's `LearnerGroup` trains** on the combined batches (see §3).
5. **The driver's `SelfPlayCallback.on_train_result` runs** — see §2.3 for why this is the
   driver's job alone.
6. **If a champion was created**, the driver pushes its weights and a refreshed mapping function
   to both actors, so their *next* sampling round can select it.

A concrete trace, two episodes running at the same instant in two different processes:

```
EnvRunner #1, env copy A:                 EnvRunner #2, env copy C:
  agent_0 -> policy_0                       agent_0 -> policy_0
  agent_1 -> policy_1                       agent_1 -> policy_1
  agent_2 -> policy_7                       agent_2 -> champion_1
  agent_3 -> champion_1                     agent_3 -> policy_7
  agent_4 -> champion_1                     agent_4 -> policy_6
  agent_5 -> policy_6                       agent_5 -> champion_1
  agent_6 -> champion_1                     agent_6 -> policy_7
  agent_7 -> policy_7                       agent_7 -> champion_1
```

`policy_0` / `policy_1` are the same two trainable modules in both — that shared curriculum is
the point of self-play. The opponent draws (agents 2–7) differ because each slot is an
independent weighted random choice, made separately per episode per actor.

### 2.3 Champion creation never happens on an EnvRunner actor

`on_train_result` — the only method that creates champions — is dispatched from
`Algorithm.log_result`, using `self.callbacks`, a single object constructed once in the driver's
`__init__`. `MultiAgentEnvRunner` never calls it; the actors' pickled callback copies only ever
run `on_episode_start` / `on_episode_step` / `on_episode_end`, because those are the only hooks
it dispatches. Verified empirically: after training with `num_env_runners=2` and one champion
created, the driver's `champion_history` has one entry; both actors' own callback copies still
have `champion_history == []`.

So there is exactly **one** champion pool, with one counter and one history, owned by the driver.
The actors are consumers of that pool (told about new champions after the fact), never producers
of it. What can go stale is a remote actor's *copy* of the pool state — not the pool itself
splitting in two. See §4.1.

### 2.4 Per-episode state on the runners

`on_episode_step` accumulates step data into `self.store`, a `defaultdict(list)` **keyed by
`episode.id_`**. This used to be a single shared list plus a single `self.ID`, which is only safe
with one env per runner: with `num_envs_per_env_runner > 1`, episodes on the same runner
interleave, so steps from concurrent episodes were appended to one list and written into
whichever episode ended first — and the first `on_episode_step` after any episode ended hit
`None.append`, because `on_episode_end` reset the shared list to `None`.

---

## 3. `num_learners`

### 3.1 What gets created

`num_learners=N` creates `N` remote `Learner` actors — data-parallel replicas, each holding a
full copy of every trainable module (`policy_0`, `policy_1`), typically one actor per GPU
(`num_gpus_per_learner`).

At `num_learners=0`, the `LearnerGroup` is **local** (`learner_group.is_local == True`) and
`learner_group._learner` is a real object (`PPOTorchLearner` in this repo). At
`num_learners > 0`, the `LearnerGroup` is **remote**: `is_local` is `False` and `_learner` is
`None` — the driver only holds handles to the remote actors. This is the fact that mattered for
§4.2.

`TrainConfig.resolved_gpus_per_learner()` forces the GPU fraction to 0 when
`torch.cuda.is_available()` is `False`, with a printed warning, so the `0.75` default does not
hard-fail on a CPU box.

### 3.2 How a batch is split across Learners — by timestep, not by module

It is tempting to guess that with 2 Learners, one trains `policy_0` and the other trains
`policy_1`. **That is wrong.** Verified against RLlib's `ShardBatchIterator`
([`minibatch_utils.py`](https://github.com/ray-project/ray/blob/master/rllib/utils/minibatch_utils.py)):
the shard loop is `for pid, sub_batch in self._batch.policy_batches.items()` — it iterates *per
module*, and *within each module's own sub-batch* takes a contiguous `1/num_shards` slice.

Concretely, with `num_learners=2` and 256 timesteps of data for each of `policy_0` and `policy_1`
this iteration:

```
policy_0's 256 steps:                    policy_1's 256 steps:
    Learner A gets steps [0:128]             Learner A gets steps [0:128]
    Learner B gets steps [128:256]           Learner B gets steps [128:256]
```

Every Learner gets data from **both** modules — a horizontal slice of the whole batch — not one
Learner per module. This has to be true: `policy_0` and `policy_1` both need a gradient update
every iteration, so a Learner that only ever saw one module's data would never train the other on
that replica.

Both Learners then compute gradients for both modules on their own shard, RLlib synchronizes and
averages the gradients **per module** across replicas (via a `DistributedDataParallel`-style
wrapper), and every Learner ends up with identical, updated weights for both `policy_0` and
`policy_1`.

### 3.3 After the update: weights flow back out

`PPO.training_step` calls
`env_runner_group.sync_weights(from_worker_or_learner_group=learner_group, ...)`
([`ppo.py`](https://github.com/ray-project/ray/blob/master/rllib/algorithms/ppo/ppo.py)) — the
driver pulls the now-identical trained weights from the Learner(s) and pushes them to every
EnvRunner, local and remote, so the next sampling round uses the freshly-updated
`policy_0` / `policy_1`.

Note the argument RLlib passes: `policies=modules_to_update`, i.e. **only modules that produced
losses**. A frozen champion never does, which is precisely why champion weights need the separate
force-push described in [08_self_play_league.md](../../docs/08_self_play_league.md) §5.2.

---

## 4. The process-boundary gap

Both settings default to `0` in `TrainConfig`, which is the one configuration where everything
lives in a single process. At `1` or more, a second process holds its own copy of something the
driver mutates, and code written and tested only at `num_env_runners=0, num_learners=0` — where the
driver's objects and the "remote" objects are literally the same object — can be wrong there and
pass every default-config test. Three bugs in this codebase's history lived in exactly that gap;
they are in [29](../../docs/29_fixed_issues.md#09-4--bugs-that-only-existed-at-non-default-values). The gap
itself has not gone away, so the guards against it are part of the design:

| Setting | What would go stale | Guard | Regression test |
|---|---|---|---|
| `num_env_runners > 0` | The mapping function `add_module` pickles snapshots `available_modules` at the moment of the call | Append the champion to `available_modules` **before** `add_module`, with a rollback on failure ([08](../../docs/08_self_play_league.md) §5.2 constraint 2) | `TestLeagueWiringRemoteEnvRunners` |
| `num_env_runners > 0` | A remote runner's `self.available_modules` never contains a champion | The policy-map printout reads `env_runner.config.policy_mapping_fn`, which `add_module` keeps current | `TestLeagueWiringRemoteEnvRunners` |
| `num_env_runners > 0` | `sync_weights` between two updates carries a `WEIGHTS_SEQ_NO` the runner already has, and is dropped | Force-push without the sequence number ([08](../../docs/08_self_play_league.md) §5.2 constraint 4) | `TestLeagueWiringRemoteEnvRunners` |
| `num_learners > 0` | `learner_group._learner` is `None` when the `LearnerGroup` is remote | Read module state through the public `learner_group.get_state(components=...)` ([08](../../docs/08_self_play_league.md) §5.2 constraint 1) | `TestLeagueWiringRemoteLearner` |

Both test classes are in
[`test_league_wiring.py`](../gym_continuousDoubleAuction/test/integration/test_league_wiring.py).
Each probes the remote actor directly (module presence, weight equality, and the
`config.policy_mapping_fn` draw distribution) and has a premise guard
(`test_sampling_actually_happens_remotely`, `test_learner_group_is_actually_remote`) asserting the
actor really is remote — without it, a broken probe silently degrades into iterating an empty list
and every assertion passes vacuously.

**Any new code touching `SelfPlayCallback` or champion snapshotting should be exercised against
both `TestLeagueWiringRemoteEnvRunners` and `TestLeagueWiringRemoteLearner`, not just the
default-config tests, before being considered correct.**

---

## 5. Practical guidance

- **`num_env_runners=0, num_learners=0`** — what most of the test suite runs against, and the
  simplest to debug. Fine for a single CPU box.
- **`num_env_runners=N, num_learners=0`** — parallelize sampling only. Reasonable when the
  environment step (not the PPO update) is the bottleneck, which is likely true here: this
  environment does non-trivial per-step order book matching in Python, with `Decimal` arithmetic.
- **`num_env_runners=N, num_learners=1, num_gpus_per_learner=1`** — the common single-GPU shape:
  CPU-bound sampling parallelized across several processes, one dedicated GPU process doing the
  PPO update.
- **`num_learners>1`** — multi-GPU data-parallel training. Only worth it once a single GPU is the
  bottleneck; it adds the distributed-systems surface described in §4.2 for a larger effective
  batch per iteration and faster wall-clock training.

  **The batch is per iteration, not per learner.** RLlib samples
  `train_batch_size_per_learner × num_learners` env steps per iteration, so `TrainConfig` hands it
  `train_batch_size / num_learners`. An iteration then holds `num_episodes_per_iter` episodes, and
  the entropy schedule ends after `entropy_decay_iters` iterations, however many learners share the
  work. Two consequences are checked at start-up:
  - **The batch has to split evenly.** The expected episode length × `num_episodes_per_iter` must
    be a multiple of `num_learners`. The expected length is `max_step`, or
    `(max_step_min + max_step_max) // 2` with `episode_length_mode: random`; the error names the
    keys for the active mode (#304).
  - **A minibatch has to fit one learner's share.** `minibatch_size` may not exceed
    `train_batch_size / num_learners`, because each learner draws its minibatches from its own share
    (#305). With the shipped `minibatch_size: null`, RLlib's own default (128) is the one checked
    (#307): it fits any share of at least 128 steps, which the shipped batch of 16,384 always is,
    but not a short test run split across learners.

`num_env_runners` and `num_learners` should be sized independently, against whichever of sampling
or learning is actually the bottleneck on the target machine — not moved in lockstep.

### 5.1 The two shipped sizings

[`config/runtime_profiles.json`](../../config/runtime_profiles.json) applies the above to the two
machines this repo is actually run on, under a ceiling of 2 CPUs + 1 GPU
([18_configuration.md](../../docs/18_configuration.md) §8):

| | `gpu` (2 CPUs, 1 GPU) | `cpu` (1 CPU) |
|---|---|---|
| `num_env_runners` | 2 | 0 |
| `num_learners` | 0 | 0 |
| `num_gpus_per_learner` | 1.0 | 0.0 |

The gpu set is the second bullet above — `num_env_runners=N, num_learners=0` — chosen because
sampling is measured at 86–112 env-steps/sec on one core ([00](../../docs/00_getting_started.md) §0.2)
against a PPO update a GPU finishes in
seconds. It is deliberately *not* the third bullet: a remote learner would consume one of the two
CPUs, and `num_learners=0` still puts the learner on the GPU, because `num_gpus_per_learner`
becomes a Ray resource request only in `LearnerGroup`'s remote branch.

Both sets are exercised end to end before being changed, and
`test_runtime_profiles.py::test_env_runners_fit_the_cpu_budget` pins the constraint that actually
bites: runners are actors, so `num_env_runners × num_cpus_per_env_runner` above `ray.init`'s
`num_cpus` leaves them pending forever rather than raising.

### Cost to watch: `sample_timeout_s`

Going remote adds a deadline the in-process sampler does not have. The driver waits
`sample_timeout_s` for each runner's share of `train_batch_size` and **discards whatever has not
arrived** — so an under-sized timeout does not slow an iteration down, it empties it: no batch, no
gradient step, but a counted iteration and a written checkpoint all the same. RLlib's 60s default
is below what this environment needs at `max_step=4096`, which is why `train_config.json` sets it
explicitly. See [18 §5.1](../../docs/18_configuration.md#51-sample_timeout_s-and-the-run-that-trains-on-nothing).

### Cost to watch: the per-step episode record

With `episode_data_dir` set (the default), each runner records sampled episodes to Parquet - one row
per (episode, step, agent), carrying the obs (233 floats), the action and every `info` field. At
`max_step=4096` and 8 agents an episode is ~34 MB.

Three things bound it, and all three matter more with several runners, because each one records
independently:

* `episode_sample_every` (default 10) records one episode in N. The choice is a `crc32` of the
  episode id, so every runner samples the same subset without coordinating.
* `episode_max_bytes` (default 2 GiB) caps what **each writer** keeps, deleting its own oldest files
  first. Per writer rather than per directory - deleting another worker's files is a cross-process
  race for no benefit - so a run with N runners keeps up to N times the cap.
* `--no-episode-data` (or `episode_data_dir=None`) switches it off entirely, including the buffering
  behind it. It did not always: the flag used to disable only the write.

The write is handed to a background thread per process, so it is off the sampling path, and every
failure in it is a warning. Both properties exist because the previous synchronous `pickle.dump`
could raise into `on_episode_end` - and on a remote runner an exception there is a killed and
restarted worker, not a stopped run. See [11 §5.2.4](../../docs/11_logging_and_observability.md).
