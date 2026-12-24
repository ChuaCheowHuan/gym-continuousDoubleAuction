# JAX benchmark: a separate JAX version of the market, against gym-CDA

Run 2026-12-18 at the owner's ask, written by Claude Code (the owner's choice under P16). It extends [Stage 1a](stage1a.md), which measured gym-CDA alone.

Marks: (measured) = from these runs; (inferred) = arithmetic or reasoning on them, to be checked.

## 1. What was built

The JAX version is [`jax_bench/`](../jax_bench/). It is benchmark code: it is not the core market of the Stage 0 specification.

| Piece | What it is |
| --- | --- |
| [`book.py`](../cda_selfplay/book.py) (moved into the package for the core market) | A fixed-size JAX order book with gym-CDA's continuous price-time (FIFO) matching on integer ticks: limit orders fill then rest, market remainders lapse, partly filled orders keep their time, and every order takes the next order id. The match is one vectorized pass: sort the crossing orders by price, then time, and fill in that order |
| [`market.py`](../jax_bench/market.py) | A market of 8 agents sized like gym-CDA's default run. Each step, every agent, in random order, cancels its quotes, posts a bid and an ask, and sends a market order toward a target position. It keeps accounts with maker and taker fees and a hidden value seen through noisy signals. Observations are 233 floats (4 book snapshots of 48 plus a private block of 41, gym-CDA's size) |
| [`ppo.py`](../jax_bench/ppo.py) | PPO in pure JAX, PureJaxRL style, matched to gym-CDA's defaults: separate 256 × 256 tanh policy and value networks; 4 epochs; minibatches of 128 (RLlib's default); clip 0.3; value clip 10; learning rate 5e-5; gamma 0.999; lambda 0.95; entropy 0.01; Adam. One iteration is 16,384 env steps, as in gym-CDA |
| [`bench.py`](../jax_bench/bench.py) | Times the market alone and inside PPO, with compile time left out of the rates |

**Checks** ([`tests/`](../tests/), 5 tests, all passing on Windows, CPU JAX 0.12.1):

- **The book fills exactly as gym-CDA's `OrderBook` does.** On 1,800 random limit orders, market orders and cancels (3 seeds), every order's fills match one for one, in priority order: price, quantity, the resting owner and the order id. Both books also hold the same resting orders at the end. Reversing the time priority makes 3 of the 4 tests fail, so the test can catch a priority error. Since 2026-12-25 (#549) the reference's orders, fills and resting book are frozen in [`tests/fixtures/`](../tests/fixtures/README.md) instead of run, as the RLlib package is being removed.
- **The market trades.** On more than 100 of 300 random steps, positions change.
- **Positions and cash are conserved.** Positions sum to zero after every step, and the agents' cash falls only by fees.
- **No order is dropped** for lack of a slot.

## 2. Results

GPU: RTX 4060 8 GB, JAX 0.12.1 with CUDA 12 in WSL2. CPU: the same PC on Windows, CPU JAX 0.12.1. The gym-CDA figures are from [stage1a.md](stage1a.md). An env step is one step of a market of 8 agents in both.

**The market alone, random actions** (measured):

| Version | Env steps per second | Against gym-CDA |
| --- | --- | --- |
| gym-CDA env, one process | 1,151 | 1× |
| JAX on CPU, 64 markets | 12,109 | 10.5× |
| JAX on GPU, 64 markets | 73,838 | 64× |
| JAX on GPU, 512 markets | 350,493 | 305× |
| JAX on GPU, 4,096 markets | 703,310 | 611× |

**Training end to end, PPO** (measured, best of 3 iterations; compile 11 to 16 s, once):

| Version | Sampling | Learning | End to end, env steps per second | Against gym-CDA |
| --- | --- | --- | --- | --- |
| gym-CDA + RLlib, 4 runners × 2 envs, minibatch 128 | 19 to 20 s | 12 to 14 s | 500 | 1× |
| JAX on CPU, 64 markets, minibatch 128 | 1.37 s | 5.2 s | 2,434 | 4.9× |
| **JAX on GPU, 64 markets, minibatch 128 (matched settings)** | 0.23 s | 0.39 s | **26,469** | **53×** |
| JAX on GPU, 64 markets, minibatch 4,096 | 0.23 s | 0.10 s | 48,908 | 98× |
| JAX on GPU, 512 markets (131,072 steps per iteration), minibatch 4,096 | 0.45 s | 0.78 s | 107,436 | 215× |

## 3. How far the comparison holds

**What is matched:**

- the matching rules, which are checked equal;
- the number of agents;
- the observation size;
- the networks;
- PPO's settings;
- the batch per iteration.

**What is not matched.** The JAX market is lighter than gym-CDA's env:

- **gym-CDA does more per step:** an info dict, the liquidation engine, the episode record, the league callback and its five-head action.
- **The JAX observation is simpler:** a depth grid and a few scalars.

So the env-only ratios overstate what a full port would reach. A JAX version of the core market, with its signals, need traits, instruments and judge, would do more work per step than this benchmark. A slowdown of 2 to 5 times from the benchmark is a reasonable guess (inferred, unmeasured). At the matched settings that still leaves about 10 to 25 times gym-CDA's speed.

**What a port would cost:**

- **Rebuilding the training stack.** RLlib is PyTorch only, so the league, the snapshot pool, exploiters, checkpointing and the run tooling would be rebuilt in JAX.
- **Moving off native Windows.** GPU JAX runs only under WSL2.
- **Porting the instruments and the judge, and keeping them equivalent.** The book test here shows how that equivalence can be checked.

## 4. What it means for decision 22

Decision 22 ports to JAX on evidence. It fires when either of these holds:

- a stage is projected at more than twice its estimate;
- different learners must train at once.

Neither holds today ([stage1a.md](stage1a.md)), so this benchmark does not trigger a port by itself. The original Dec 16 rule was "JAX if the GPU market is at least about 50 times faster per sample, end to end". The matched end-to-end figure, 53×, just clears that bar. With a larger batch, the figure rises to 98 to 215×.

On the provisional step budgets of Stage 1a (68 PC hours for Stages 2 to 6 on gym-CDA), a JAX core market running 10 to 25 times faster would cut training to roughly 3 to 7 hours (inferred). Faster training would also leave room for more seeds, and seeds are what the power calculation ([statistics.md](statistics.md) section 6) is short of.

Whether to port, and when, is the owner's decision; this report does not change decision 22.

## 5. How to run it

From `packages/cda_selfplay/`:

    # tests (Windows venv with gym-CDA and CPU JAX)
    python -m pytest tests -q -o addopts=""
    # GPU, in WSL2 with jax[cuda12] and optax installed
    python -m jax_bench.bench --mode env --envs 512 --steps 256 --iters 3
    python -m jax_bench.bench --mode ppo --envs 64 --steps 256 --minibatch 128 --iters 3

Raw numbers are in [`jax_benchmark_results.json`](jax_benchmark_results.json).
