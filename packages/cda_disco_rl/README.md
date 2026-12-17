# cda-discorl

Learning mechanisms from *Discovering state-of-the-art reinforcement learning algorithms*
(Oh et al., 2025) for the PPO learner in
[gym-continuousDoubleAuction](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction)
(gym-CDA), packaged as a training extension. It depends on DeepMind's
[`disco_rl`](https://github.com/google-deepmind/disco_rl), through the
[ChuaCheowHuan/disco_rl](https://github.com/ChuaCheowHuan/disco_rl) fork, and imports whatever
`disco_rl` provides instead of reimplementing it: the Disco103 rule and its weights, the debiased
moving average, the published settings and costs. What stays local is what has to be PyTorch,
because gradients flow through it inside RLlib's Learner: the loss terms, the extra heads and
the update of a torch target network. The fork is the git submodule `third_party/disco_rl`,
pinned to a commit and installed unchanged with this package; none of its code or weights are
copied into this repository, and the fork itself is not edited
([docs/architecture.md](docs/architecture.md) §5 lists what comes from where).

Installing it changes no run. A run uses it only when its train config lists it:

```json
"extensions_enabled": ["discorl"],
"extension_settings": {"discorl": {"modules": ["policy_0"], "target_policy": true}}
```

To remove it, drop the name from `extensions_enabled` and uninstall the package. gym-CDA needs no
other edit. Its extension contract is gym-CDA's `docs/30_extensions.md`.

## Install

gym-CDA is not on PyPI, so this package does not require it by name (pip would fetch whatever
someone uploads under that name). The `gymcda` extra installs gym-CDA 2.7.0 from its repository:

```bash
pip install "cda-discorl[gymcda] @ git+https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction#subdirectory=packages/cda_disco_rl"
```

With gym-CDA already installed (an editable checkout, say), leave out `[gymcda]` so pip keeps it.
pip fetches the submodule, so this also installs `disco_rl` (as a top-level package,
with the Disco103 weights), JAX, Haiku and rlax. From a clone, fetch it yourself:

```bash
git clone --recurse-submodules https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction
pip install -e gym-continuousDoubleAuction/packages/cda_disco_rl   # or: git submodule update --init, in an existing clone
```

JAX runs on the CPU here, beside PyTorch; it needs no GPU.

## How it fits

```mermaid
flowchart LR
    DRL["disco_rl fork<br/>git submodule, installed unchanged<br/>with the Disco103 weights"] -->|"MovingAverage, DiscoUpdateRule,<br/>settings, weights"| CDR["cda_discorl<br/>Learner + module mixins"]
    CDR -->|"entry point gym_cda.extensions"| GYM["gym-CDA<br/>composes it when a run lists discorl"]
    GYM -->|"_policy_value_loss seam,<br/>extra_trunk_heads"| CDR
```

gym-CDA's
[docs/30_extensions.md](https://github.com/ChuaCheowHuan/gym-continuousDoubleAuction/blob/master/docs/30_extensions.md)
draws all three extension packages and their forks.

## Components

| Component | Switch | What it does | Status |
|---|---|---|---|
| Target policy | `target_policy` | KL from the policy to an EMA copy of itself | Recommended; ahead of PPO on average, not significantly |
| Advantage EMA | `adv_ema` | Normalises advantages by a lifetime EMA of their scale | Recommended |
| Value normalisation | `value_norm` | Critic learns returns on a unit scale | Best critic in testing; return within noise of PPO |
| Policy prediction | `policy_prediction` | Auxiliary head predicting the next step's policy | Experimental |
| Disco103 | `disco103` | The frozen discovered rule replaces PPO's loss on the discrete actions | Experimental; did not beat PPO in a 30-iteration comparison |

Every component is off by default. `modules` picks which trainable modules get them; the others
stay plain PPO, so one league run compares the two. [docs/components.md](docs/components.md)
describes each component and its metrics, [docs/configuration.md](docs/configuration.md) every
setting and its rules, and [docs/findings.md](docs/findings.md) how they compared against PPO and
why DiscoRL's categorical critic is not here.

A resume must enable the same extension with the same settings as the checkpoint. gym-CDA refuses
anything else, and refuses to restore a checkpoint that used `discorl` where this package is not
installed.

## Use in cda_rsi

[cda_rsi](../cda_rsi/) offers this package as the `ppo_discorl` method
in its learning-method menu (Phase 3's default and the L2 population search). In the first L2
search (S1, 2026-12-09) one member ended on PPO + DiscoRL; S2 to S4c searched PPO and PPO with
Continual Backprop only, and none of the five searches found a candidate
([cda_rsi docs/l2_search.md](../cda_rsi/docs/l2_search.md)).
`disco103` waits until an L0 agent passes cda_rsi's gate. On gym-CDA's Ray 2.57.2 (2026-12-11)
one test, `test_cbp_targets.py`'s `test_it_catches_up_over_the_next_steps`, fails in the full
suite but passes alone: its gap depends on the random stream (#53, open).

## Documentation

[docs/](docs/README.md) covers the architecture, the components, every setting, the comparison
against PPO and development (tests, CI, releasing). The [changelog](CHANGELOG.md) lists what
changed in each version.

## Licence

Apache-2.0, the licence of `disco_rl`; see `LICENSE` and `NOTICE`.
