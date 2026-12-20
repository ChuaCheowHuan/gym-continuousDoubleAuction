# Top-cited papers by design domain

Dec 15, 2026 @Chua Cheow Huan

## Summary

The all-time most cited papers are mostly foundations the design already builds on, such as PPO, self-play leagues, curriculum, domain randomization, CVaR and signatures. A handful of concepts are missing from the design and fit the pure-RL rule. These are the strongest:

1. **Arms ledger under false discovery rate control:** use Benjamini and Yekutieli's form, which holds when arms share seeds and markets, and rank arms per market type as Demšar does. This is a cheaper and more principled version of the rising bar.
2. **Training-only central critic:** a value function that sees every trader's inventory and orders during training, while each policy acts on its own view. This comes from MADDPG and MAPPO. It is pure RL, and plain MAPPO is the baseline every other arm has to beat.
3. **Forgetting guard for the league:** an EWC or synaptic-intelligence penalty that keeps skill against old opponents as the league moves on.
4. **Microstructure agents and checks:** a Kyle-style informed trader and Almgren-Chriss execution agents as need-driven types. In the realism gate, add a Glosten-Milgrom spread test, Amihud and Roll measures, the leverage effect, rough volatility, and zero-intelligence bots as the floor learned agents must beat.
5. **Automatic domain randomization:** widen market-parameter ranges once agents cope with them, as OpenAI did for the Rubik's cube hand.
6. **Neural controlled differential equation encoder:** an RL-trained encoder for irregular event-time order flow, run beside the signature arm.

Smaller ideas: Optuna-style early pruning of weak trials to save PC hours; win-rate-weighted opponent sampling (PFSP) if the snapshot pool samples uniformly; a fixed evaluation protocol in the style of revisiting ALE.

The self-supervised papers (BERT, SimCLR, MoCo) are all grey self-prediction losses. The few-shot meta-learning papers would only help as regime classifiers, which is a crutch. You picked all six concepts above for the MARL design on 15 December 2026.

Fields 12 to 19 add these concepts that the design lacks and that fit the pure-RL rule. Items marked maybe are weaker fits.

- **Off-policy evaluation:** doubly robust and per-decision importance sampling to pre-screen arms on logged episodes; a high-confidence lower bound as the promotion rule; a replay log of random-action episodes to feed both.
- **Out-of-distribution and change detection:** a CUSUM flag on order flow and spread, as an observation and a drift monitor; a Bai-Perron break test on arm P\&L; a Hamilton-filter regime probability as an observation (pure if fixed, grey if learned); a policy-confidence check on held-out markets; an isolation-forest anomaly score as an observation (maybe).
- **Causal inference:** intervention ablations on the simulator; a Granger check on which bot type's flow leads price; a validity checklist for each experiment.
- **Mechanism design:** a frequent batch auction market type in the market-type probe; a Myerson-Satterthwaite check on the oracle pass bar; linked private values for need-driven agents.
- **Interpretability:** SHAP and Integrated Gradients as a leak check; LIME for single odd trades (maybe).
- **Robust and adversarial RL:** a CPO constraint on drawdown and inventory; an RCPO multiplier to set the per-step charge; a RARL adversary that sets market conditions; an adversarial observation test; worst-regime scoring; a shield for limits such as order rate (maybe).
- **Graph networks:** attention (GAT) over book levels and agents; GraphSAGE for a varying agent count; message passing that feeds the central critic; typed edges with R-GCN (maybe); a GCN over the agent population (maybe).
- **Time-series foundation models:** all are crutches except PatchTST-style patching as the policy encoder's input layout (pure); a frozen MOMENT encoder as a grey arm against signatures (maybe).

Concepts from the recent papers that the MARL design lacks (checked against the design's concept list as of the last round), by field:

- **1 Multi-agent:** a proposer agent that sets scenarios at learnable difficulty; a stopping rule per self-play generation; updating toward the equilibrium mix from head-to-head win rates; fixed attacker and defender roles; a separate advantage baseline per role.
- **2 Representation:** the LeJEPA regularizer for cda\_jepa; keeping self-prediction as an auxiliary loss only, never for planning.
- **3 Statistics:** anytime-valid e-value tests with early stopping in the arms ledger; a conformal no-trade decision; conformal coverage per market type; choosing which arms to trust with false-discovery-rate control; a nested hold-out for tuning.
- **4 Self-improvement:** archive-based parent selection (Darwin Gödel Machine); a meta-judge that grades the Stage 3 judge; a second-pass policy that revises the first; locked L3 only: a written playbook, self-rewriting update rules.
- **5 Continual:** one adapter per regime; interference-free low-rank updates; self-distillation from league snapshots; replay of generated old-regime episodes; UPGD; Hare and Tortoise resets.
- **6 Microstructure:** an AMM market type; liquidity-provider agents scored with loss-versus-rebalancing; fee rules including dynamic fees; a mixed CDA plus AMM market; LOB-Bench realism scores; an auction-managed AMM.
- **7 Curriculum:** a bandit over market types rewarded by absolute advantage; target-success difficulty; easy-to-hard with fade-out; reverse curriculum from mid-session starts; procedurally generated markets; critic-based difficulty estimates; UCB sampling over regime generators; new scenarios built from the agent's losses.
- **8 Meta-learning:** a leave-one-market-type-out split; sampled market rule sets; a two-level planner and executor trader.
- **9 Risk:** a distributional critic with a risk objective; a CVaR constraint; training on generated stress paths; separate reward heads for return and risk; an extreme-value tail-risk line in the ledger.
- **10 Rough paths:** jump-aware signatures; a signature-kernel realism test against real data; signature-kernel causal tests; a path-dependent volatility check.
- **11 Simulation:** training across generated market distributions for zero-shot play against unseen bots; JaxMARL-HFT as a reference GPU order-book MARL build; a continual multi-agent benchmark (MEAL).
- **12 Off-policy:** a hard feasible region for inventory and losses (FISOR).
- **13 Drift:** unsupervised drift alarms on live features; drift checks on the policy's embeddings; prototype-distance regime scores; adapting ahead of scheduled regime changes.
- **14 Causal:** double machine learning for arm effects; gym-CDA as a known-truth causal testbed; temporal causal discovery of which bot flows drive price; in-context causal effect estimates.
- **15 Mechanism design:** the two double-auction MARL papers as cross-checks; learned manipulation-resistant market rules; a strategic-robustness test for bidders; an equilibrium-uniqueness sanity check; an exploiter that targets no-regret bots; prediction-using but safe market rules.
- **16 Interpretability:** sparse autoencoders on policy activations; feature circuits; activation patching; transcoders; readable Kolmogorov-Arnold heads.
- **17 Robust RL:** a worst-regime objective across market types; distributionally robust RL for the sim-to-real gap; robust Markov games; off-dynamics robustness; a standard perturbation battery.
- **18 Graph networks:** a graph critic over agents; a dynamic trader-interaction graph; weight-space embeddings of league policies for diversity.
- **19 Time-series models:** a multiscale observation encoder; separate encoding of outside features; ablating the largest component of every arm; a fixed benchmarking pipeline.

## Method and caveats

- **Sources:** the first two domains use Google Scholar counts, read on 15 December 2026. The other seventeen use OpenAlex, read the same day. I switched because Scholar began blocking the browser with robot checks, and the Semantic Scholar API can't be reached from here. Scholar counts run higher than OpenAlex, often by a third or more, so compare ranks within a domain, not counts across domains.
- **How the lists were built:** I searched each domain's key title terms sorted by citations, then checked known classics by title. Where one paper had two records, the larger count is shown.
- **Age bias:** all-time counts favour older papers. Recent work the design relies on, such as PSRO, POET, PLR, Magnetic Mirror Descent, DreamerV3 and JAX-LOB, mostly falls outside the top ten.
- **Domain edges:** these were judgment calls, and each section notes what was left out (books, general optimizers, GANs and the Transformer, asset pricing). Rough paths is the one exception that keeps monographs, because they are that field's main references.
- **Column key:** "In design?" checks the concept against the 53 concepts in the current MARL design. "Pure-RL fit" marks pure, grey (self-prediction or similar), crutch (a predictor or warm start), or n/a for evaluation and tooling papers.
- **Code column:** links come from the Papers with Code catalog, read on 15 December 2026. Official means the catalog marks the repo as the authors' own; Other is the most-starred repo it lists. None listed means the paper is in the catalog with no repo. Not indexed means the catalog has no record of it. n/a marks papers I didn't look up, mostly economics, statistics and finance papers and books from before arXiv. Surveys show None (survey).

Recent papers (added 15 Dec 2026):

- Each field's Recent papers table lists the 10 most cited works published from 15 Dec 2023, by OpenAlex counts read on 15 Dec 2026. A paper whose arXiv preprint came out before 15 Dec 2023 was dropped even when its journal version is later (for example EarnHFT, JaxMARL, Jumanji).
- These papers are young, so a few dozen citations can swap ranks, and fast-moving LLM work crowds out RL work. Each table's "Next in line" note names close runners-up that matter for gym-CDA.
- The selection rule is the same as for the all-time tables: methods papers and general surveys kept, pure applications dropped (except the two double-auction energy-market papers in field 15), LLM papers kept and marked LLM or L3.
- Code: Papers with Code was checked for most method papers. "Not looked up" marks theory papers and others not checked to save time. In fields 3, 6, 8, 9 and 10 some titles are shortened and were not re-checked word for word.

## 1. Multi-agent RL and game theory

Counts from Google Scholar. Self-play game milestones are included; pure economics game theory and books are left out.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | AlphaGo (Silver et al.) | 2016 | 26,935 | Policy and value nets with tree search, then self-play | Self-play yes | Crutch (supervised start on human games) | No; search needs a model of the other traders | n/a |
| 2 | AlphaGo Zero | 2017 | 14,710 | Self-play from zero, no human data | Yes | Pure | Nothing new | n/a |
| 3 | MADDPG (Lowe et al.) | 2017 | 10,270 | Critic sees all agents during training; actors see only their own view | Partly (counterfactual baseline) | Pure | Yes: a critic that sees every trader's inventory in training only | [Official](https://github.com/openai/multiagent-particle-envs) (environments) |
| 4 | AlphaZero | 2018 | 7,129 | One self-play recipe across games | Yes | Pure | Nothing new | [Other](https://github.com/leela-zero/leela-zero) |
| 5 | AlphaStar (Vinyals et al.) | 2019 | 7,041 | League of main agents and exploiters; opponents sampled by win rate (PFSP) | Yes (league, exploiters) | Grey (human-replay start) | Maybe: PFSP weights, if the snapshot pool samples uniformly | n/a |
| 6 | QMIX | 2020 | 5,662 | Team value made from per-agent values | No | Pure | Low; gym-CDA traders don't share a reward | None listed |
| 7 | Littman, Markov games | 1994 | 5,177 | Minimax-Q; the Markov game framing | Framing only | Pure | No | n/a |
| 8 | MAPPO (Yu et al.) | 2022 | 4,883 | Plain PPO with a shared central value is a strong MARL baseline | Partly | Pure | Yes, as the baseline arm every fancy method must beat | None listed; paper links [on-policy](https://github.com/marlbenchmark/on-policy) |
| 9 | COMA (Foerster et al.) | 2018 | 4,191 | Counterfactual baseline per agent | Yes | Pure | Nothing new | Not indexed |
| 10 | Busoniu et al., MARL survey | 2008 | 3,820 | Survey | n/a | n/a | n/a | n/a |

Next in line: VDN 3,549; Tan 1993 3,476; Foerster communication 2016 3,159; Zhang, Yang and Başar overview 2021 3,125; Nash-Q 2003 1,992; Pluribus 2019 1,472; mean-field MARL 2018 1,280; PSRO 2017 1,218; LOLA 2017 911.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026. These papers are young, so a few citations can change the order. Most of this field's recent citations come from LLM self-play.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | SPIN (self-play fine-tuning) | 799 | Train against your own frozen past version until the two can't be told apart | LLM | Idea: a stopping rule for each self-play generation | [Official](https://github.com/uclaml/SPIN) |
| 2 | Absolute Zero | 511 | One model proposes tasks and solves them; the proposer is paid for tasks of learnable difficulty | LLM | Yes: a proposer agent that sets market scenarios at learnable difficulty | [Official](https://github.com/leaplabthu/absolute-zero-reasoner) |
| 3 | Survey of multi-agent deep RL with communication | 436 | Learned messages between agents | Pure | Low: traders don't share messages | None (survey) |
| 4 | Survey of MARL and its applications | 374 | Overview | n/a | Nothing new | None (survey) |
| 5 | SPPO (self-play preference optimization) | 308 | Self-play that moves toward the Nash mix of a two-player constant-sum game | LLM | Yes: update toward the equilibrium mix from head-to-head win rates | [Official](https://github.com/uclaml/sppo) |
| 6 | Introduction to centralized training, decentralized execution (Amato) | 226 | When a central critic helps and when it hurts | Pure | Checks the central critic already added | Not indexed |
| 7 | LLM-based MARL: directions | 164 | LLM agents in teams | LLM | Locked L3 only | None (survey) |
| 8 | Comprehensive survey of MARL | 159 | Overview | n/a | Nothing new | None (survey) |
| 9 | AutoIF | 158 | Self-made tasks checked by self-written code | LLM | L3 only | [Official](https://github.com/QwenLM/AutoIF) |
| 10 | SPAG (self-play adversarial language game) | 152 | Two roles with opposite goals improve each other | LLM | Yes: fixed attacker and defender roles in self-play | [Official](https://github.com/linear95/spag) |

Next in line: SPIRAL (143), which keeps a separate advantage baseline for each role in multi-role self-play, and STP (141).

## 2. Representation and self-supervised learning

Counts from Google Scholar. Self-supervised NLP papers are included; GANs and the Transformer are left out as generative or architecture papers. Most concepts here are self-prediction losses, which sit in your grey area.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | BERT | 2019 | 191,063 | Predict masked tokens from context | Partly (JEPA family) | Grey | Maybe: mask book levels or events and predict them as an auxiliary loss | [Official](https://github.com/google-research/bert) |
| 2 | CLIP | 2021 | 82,852 | Contrastive match of two modalities | No | Grey | Low; gym-CDA has one modality | [Official](https://github.com/openai/CLIP) |
| 3 | VAE (Kingma & Welling) | 2013 | 62,664 | Probabilistic latent code learned by reconstruction | No | Grey | Low | [Other](https://github.com/AntixK/PyTorch-VAE) |
| 4 | word2vec, efficient estimation | 2013 | 57,403 | Embed discrete tokens by their context | No | Pure if trained by the RL loss | Yes: treat order events (side, type, level) as tokens with a learned embedding | [Official, per catalog](https://github.com/mindspore-courses/DeepNLP-models-MindSpore) (a course repo, not the authors') |
| 5 | GloVe | 2014 | 52,665 | Embeddings from co-occurrence counts | No | Grey | Low | n/a |
| 6 | word2vec, phrases | 2013 | 52,619 | Negative sampling | No | Grey | Covered by 4 | [Other](https://github.com/graykode/nlp-tutorial) |
| 7 | SimCLR | 2020 | 37,693 | Contrastive views of the same input | Yes (contrastive views) | Grey | Nothing new | [Official](https://github.com/google-research/simclr) |
| 8 | Hinton & Salakhutdinov | 2006 | 29,278 | Deep autoencoder compression | No | Grey | Low | n/a |
| 9 | MoCo | 2020 | 22,696 | Slow-moving target encoder and a queue of negatives | Partly (JEPA target encoder) | Grey | Nothing new | [Official](https://github.com/facebookresearch/moco) |
| 10 | Bengio, Courville & Vincent review | 2013 | 22,287 | What makes a representation good | n/a | n/a | n/a | None (review) |

Next in line: MAE 2022 19,116; data2vec 1,715.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Most are predictive world models from robotics, which Huan's rule treats as grey or crutch.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Vision Mamba | 4,688 | Bidirectional state-space encoder | Pure | Already in design (Mamba arm) | [Official](https://github.com/hustvl/vim) |
| 2 | V-JEPA 2 | 1,675 | Predict hidden parts in latent space, then plan | Grey (self-prediction) | Already in design (cda\_jepa) | [Official](https://github.com/facebookresearch/vjepa2) |
| 3 | Cosmos world foundation model platform | 1,309 | Large pretrained world model | Crutch (predictive) | No | [Official](https://github.com/nvidia/cosmos-tokenizer) |
| 4 | World Action Models are Zero-shot Policies (DreamZero) | 1,059 | Policy and world model trained as one video model | Crutch | No | [Official](https://github.com/dreamzero0/dreamzero) |
| 5 | Fast-WAM | 780 | Prediction helps as a training signal, not as test-time imagination | Grey | Yes: keep self-prediction as an auxiliary loss only, never for planning | [Official](https://github.com/yuantianyuan01/fastwam) |
| 6 | DINO-WM | 761 | World model on frozen pretrained features | Crutch | No | [Official](https://github.com/gaoyuezhou/dino_wm) |
| 7 | Causal World Modeling for Robot Control (LingBot-VA) | 690 | Autoregressive video-action world model | Crutch | No | [Official](https://github.com/robbyant/lingbot-va) |
| 8 | LeJEPA | 531 | JEPA with one regularizer that keeps embeddings isotropic Gaussian, no stop-gradient tricks | Grey | Yes: a simpler, steadier loss for cda\_jepa | [Official](https://github.com/rbalestr-lab/lejepa) |
| 9 | Motus | 520 | Unified robot world model | Crutch | No | None listed |
| 10 | Navigation World Models | 517 | Plan by imagining futures | Crutch | No | [Official](https://github.com/facebookresearch/nwm) |

Next in line: a contrastive-learning survey (389), TimesURL (254, contrastive time-series representations) and TSLANet (155).

## 3. Statistics and experimental design

Counts from OpenAlex. Evaluation, multiple-testing and resampling papers are included; textbooks and phylogenetics uses of the bootstrap are left out. These are evaluation tools, so pure-RL fit doesn't apply.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Benjamini & Hochberg, false discovery rate | 1995 | 125,336 | Control the share of false wins across many tests | Partly (counted searches, tightening bar) | n/a | Yes: run the arms ledger under an FDR rule rather than a hand-set bar | n/a |
| 2 | Holm, sequentially rejective test | 1979 | 34,099 | Step-down control of any false win | Partly | n/a | Stricter option to 1 | n/a |
| 3 | Duncan, multiple range tests | 1955 | 31,364 | Early multiple-comparison test | No | n/a | No; superseded | n/a |
| 4 | Efron, bootstrap | 1979 | 22,709 | Resample to get error bars | Partly (paired seeds) | n/a | Yes: block-bootstrap intervals on seed-paired PnL differences | n/a |
| 5 | Demšar, comparing classifiers over many datasets | 2006 | 17,959 | Rank methods per dataset, then Friedman and Nemenyi tests | Partly (ranking check) | n/a | Yes: rank arms per market type, not on pooled PnL | n/a |
| 6 | Kohavi, cross-validation and bootstrap | 1995 | 16,299 | How to estimate out-of-sample accuracy | Partly | n/a | Low; time series need blocked splits | n/a |
| 7 | Ioannidis, why most findings are false | 2005 | 12,759 | Many tests plus a low prior gives mostly false wins | In spirit | n/a | Framing for the rising bar | n/a |
| 8 | Benjamini & Yekutieli, FDR under dependency | 2001 | 11,941 | FDR that holds when tests are correlated | No | n/a | Yes: arms share seeds and markets, so this is the safe form of 1 | n/a |
| 9 | Storey & Tibshirani, q-values | 2003 | 10,342 | Estimate how many nulls are true | No | n/a | Maybe: estimate how many arms have any edge at all | n/a |
| 10 | Vehtari et al., LOO and WAIC | 2016 | 7,072 | Bayesian model comparison | No | n/a | Low | Not indexed |

Next in line: Dunnett 1955 6,682; Arlot and Celisse cross-validation survey 2010 5,517.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Recent citations here are mostly conformal prediction for LLMs.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Overfitting pitfalls in ML research (title shortened) | 400 | Reused test sets and leakage inflate results | n/a | Supports the sealed test set already planned | Not looked up |
| 2 | Theoretical Foundations of Conformal Prediction | 293 | Coverage guarantees, including conditional coverage | n/a | Yes: coverage checked per market type for conformal sizing | Not indexed |
| 3 | Hypothesis Testing with E-values | 257 | Evidence that stays valid when you peek and stop early | n/a | Yes: anytime-valid tests and early stopping in the arms ledger | Not indexed |
| 4 | Language Models with Conformal Factuality Guarantees | 212 | Conformal filtering of claims | LLM | Idea only | Not indexed |
| 5 | LLM validity via enhanced conformal prediction | 160 | Conditional conformal guarantees | LLM | Idea only | None listed |
| 6 | Conformal Prediction: A Data Perspective | 150 | Survey | n/a | Nothing new | None (survey) |
| 7 | Conformal prediction for NLP: a survey | 139 | Survey | LLM | Nothing new | None (survey) |
| 8 | Mitigating LLM Hallucinations via Conformal Abstention | 137 | A calibrated decision not to answer | LLM | Yes: a calibrated no-trade decision | Not indexed |
| 9 | API Is Enough | 116 | Conformal sets for black-box model APIs | LLM | No | Not indexed |
| 10 | ConU | 113 | Conformal uncertainty for open-ended outputs | LLM | No | Not indexed |

Next in line: Conformal Alignment (107), which picks which outputs to trust with false-discovery-rate control (useful for picking which arms to trust); a study of inconsistent multiple-testing corrections (91); and HPO overfitting (81), which argues for a nested hold-out when tuning.

## 4. AutoML and AI self-improvement

Counts from OpenAlex. Where OpenAlex splits one paper into two records, the larger is shown. Hyperparameter and architecture search dominate the all-time list; LLM self-improvement papers are recent but already high.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Optuna | 2019 | 14,587 | Define-by-run search with early pruning of bad trials | No | n/a (tooling) | Yes: prune weak PBT or arm trials early to save PC hours | Not indexed; paper links [pfnet/optuna](https://github.com/pfnet/optuna) |
| 2 | Bergstra & Bengio, random search | 2012 | 11,057 | Random beats grid when few knobs matter | Partly | n/a | Baseline every search arm must beat | n/a |
| 3 | Reflexion | 2023 | 10,802 | LLM agent writes lessons to memory after failures | No | LLM, locked L3 | Only as an L3 option | [Official](https://github.com/noahshinn024/reflexion) |
| 4 | Snoek et al., Bayesian optimization | 2012 | 9,355 | Gaussian-process search over hyperparameters | No | n/a | Overlaps 1 | Not indexed |
| 5 | NASNet, transferable architectures | 2018 | 8,007 | Search a small cell, then stack it | Yes (arch search) | n/a | Nothing new | [Other](https://github.com/tensorflow/models/tree/master/research/slim) |
| 6 | Bergstra et al., TPE | 2011 | 7,685 | Tree-structured density search | No | n/a | Used inside 1 | n/a |
| 7 | Self-Refine | 2023 | 7,548 | LLM critiques and rewrites its own output | No | LLM, locked L3 | Only as an L3 option | [Other](https://github.com/madaan/self-refine) |
| 8 | Zoph & Le, NAS with RL | 2016 | 6,578 | An RL controller proposes architectures | Yes (arch search) | n/a | Nothing new | [Official](https://github.com/tensorflow/models) |
| 9 | DARTS | 2018 | 5,446 | Make the architecture choice differentiable | No | n/a | Low; cheap encoder search if arch search stalls | [Official](https://github.com/quark0/darts) |
| 10 | MnasNet | 2019 | 4,365 | Search with a speed cost in the objective | No | n/a | Maybe: add a steps-per-second cost to arch search | [Official](https://github.com/tensorflow/tpu) |

Next in line: Self-Instruct 2023 4,351; Elsken NAS survey 2019 3,786; AmoebaNet 2019 3,334; Hyperband 2016 2,641.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Nearly all recent self-improvement work uses LLMs, so most rows are locked L3.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | The AI Scientist | 2,142 | LLM runs the whole research loop | L3 | Locked L3 | [Official](https://github.com/sakanaai/ai-scientist) |
| 2 | AlphaEvolve | 1,941 | LLM edits code, evaluators score it, evolution keeps the best | L3 | Already listed as locked L3 | None listed |
| 3 | The AI Scientist-v2 | 816 | Agentic tree search over experiments | L3 | Locked L3 | [Official](https://github.com/sakanaai/ai-scientist-v2) |
| 4 | Agentic Context Engineering (ACE) | 755 | An evolving written playbook of what worked, instead of weight updates | L3 | L3 idea: a playbook file the RSI loop keeps | [Official](https://github.com/ace-agent/ace) |
| 5 | Darwin Gödel Machine | 589 | Keep an archive of every variant and pick parents from the whole archive, not only the best | L3 (the archive part needs no LLM) | Yes: archive-based parent selection in the RSI loop | [Official](https://github.com/jennyzzt/dgm) |
| 6 | Review of hyperparameter optimization for CNNs | 463 | Overview of tuning methods | n/a | Nothing new | Not looked up |
| 7 | OS-Copilot (FRIDAY) | 314 | Agent that builds its own skill library | L3 | No | [Official](https://github.com/OS-Copilot/FRIDAY) |
| 8 | SkillWeaver | 291 | Self-built reusable skills | L3 | No | Not looked up |
| 9 | Recursive Introspection | 279 | Model learns to fix its own previous attempt | LLM | Idea: a second-pass policy that revises the first | Not looked up |
| 10 | Kosmos | 270 | Long-running AI scientist with a shared world model | L3 | Locked L3 | Not looked up |

Next in line: Meta-rewarding (267), where a meta-judge grades the judge (fits the co-evolving evaluator in Stage 3), and Gödel Agent (249), which rewrites its own update rule.

## 5. Continual learning and RL optimization

Counts from OpenAlex. The core deep-RL algorithm papers are included, since they are the optimizers the design runs; Sutton and Barto and Adam are left out as a book and a general optimizer.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | PPO | 2017 | 43,372 | Clipped policy updates | Yes (base learner) | Pure | Nothing new | [Other](https://github.com/DLR-RM/stable-baselines3) (no official) |
| 2 | DQN, human-level control | 2015 | 41,212 | Replay buffer and target network | No | Pure | Low; actions are mixed discrete and continuous | [Other](https://github.com/labmlai/annotated_deep_learning_paper_implementations) (for the 2013 arXiv version) |
| 3 | DDPG, continuous control | 2015 | 18,783 | Off-policy deterministic actor-critic | No | Pure | Low | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 4 | Soft Actor-Critic | 2018 | 15,095 | Off-policy learning with an entropy bonus | No | Pure | Maybe: a sample-efficient off-policy arm if PPO's sample cost bites | [Official](https://github.com/haarnoja/sac) |
| 5 | EWC, overcoming catastrophic forgetting | 2017 | 13,605 | Penalize moving weights that mattered for old tasks | No | Pure (a regularizer) | Yes: keep skill against old league opponents as the league moves on | [Other](https://github.com/ContinualAI/avalanche) |
| 6 | A3C, asynchronous methods | 2016 | 11,632 | Many parallel actors, no replay | No | Pure | Tooling only | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 7 | TRPO | 2015 | 8,608 | Trust-region policy step | Covered by PPO | Pure | Nothing new | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 8 | CMA-ES, Hansen & Ostermeier | 2001 | 5,923 | Self-adapting evolution strategy | Yes (evolution strategies) | Pure | Use CMA-ES as the ES variant | n/a |
| 9 | Parisi et al., continual learning review | 2019 | 4,805 | Survey | n/a | n/a | n/a | None (review) |
| 10 | Synaptic Intelligence | 2017 | 4,091 | Online version of EWC's weight importance | No | Pure | Cheaper form of 5 | Not indexed |

Next in line: GEM 2017 3,968; French 1999 3,635; ICM curiosity 2017 3,179 (in design); Rainbow 2018 2,682.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. The top ten is dominated by LLM continual learning; the RL plasticity papers sit just below.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | From RAG to Memory (HippoRAG 2) | 616 | Long-term memory through a retrieval graph | LLM | No | Not looked up |
| 2 | Continual Learning of Large Language Models: A Comprehensive Survey | 491 | Survey | LLM | Nothing new | None (survey) |
| 3 | Boosting Continual Learning of Vision-Language Models via Mixture-of-Experts Adapters | 441 | One small adapter per task, picked by a router | Pure (method) | Yes: one adapter per market regime | Not looked up |
| 4 | InfLoRA | 430 | Confine new updates to a subspace that leaves old tasks alone | Pure | Yes: interference-free updates when the league changes | None listed |
| 5 | Self-Distillation Enables Continual Learning | 394 | The model is its own on-policy teacher, so old skills stay | Pure in spirit | Yes: distil from frozen league snapshots | [Official](https://github.com/idanshen/Self-Distillation) |
| 6 | Continual Learning for Large Language Models: A Survey | 355 | Survey | LLM | Nothing new | None (survey) |
| 7 | Continual Learning with Pre-Trained Models: A Survey | 305 | Survey | n/a | Nothing new | None (survey) |
| 8 | Continual learning and catastrophic forgetting | 227 | Overview | n/a | Nothing new | None (survey) |
| 9 | SSR (self-synthesized rehearsal) | 226 | The model makes its own replay data | LLM | Idea: replay generated episodes from old regimes | Not looked up |
| 10 | Federated Continual Learning via Knowledge Fusion: A Survey | 208 | Survey | n/a | Nothing new | None (survey) |

Next in line, all RL plasticity: UPGD (77), which protects useful weights and refreshes useless ones; overestimation and plasticity in actor-critic (72); Hare and Tortoise networks (47), a fast network reset toward a slow one; loss of plasticity in on-policy RL (43); and a plasticity survey (36).

## 6. Market microstructure and agent-based finance

Counts from OpenAlex, which undercounts finance because many citations go to working-paper versions. The order is still a fair guide. Most of these give checks or agent types, not learning methods.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Amihud, illiquidity and stock returns | 2002 | 11,217 | Price move per unit of volume | No | n/a (a check) | Yes: an Amihud-style impact number in the realism gate | n/a |
| 2 | Kyle, continuous auctions and insider trading | 1985 | 10,931 | Informed trader hides in noise; dealer sets impact lambda | Partly (need-driven agents) | n/a | Yes: an informed-trader agent type, and measure lambda in the sim | n/a |
| 3 | Glosten & Milgrom | 1985 | 7,002 | Spreads exist to cover losses to informed traders | No | n/a | Yes: check that learned market makers widen spreads as informed share rises | n/a |
| 4 | Amihud & Mendelson, bid-ask spread | 1986 | 5,878 | Investors demand return for wider spreads | No | n/a | No | n/a |
| 5 | Cont, stylized facts | 2001 | 4,763 | Fat tails, volatility clustering, no return autocorrelation | Yes (realism gate) | n/a | Nothing new | n/a |
| 6 | Roll, implicit spread | 1984 | 3,299 | Spread from negative return autocovariance | No | n/a | Cheap extra realism statistic | n/a |
| 7 | Hasbrouck, information content of trades | 1991 | 2,031 | How much trades move the price for good | No | n/a | Diagnostic: is learned flow informative or noise | n/a |
| 8 | Almgren & Chriss, optimal execution | 2001 | 1,916 | Trade off impact cost against price risk | Partly (need-driven agents) | n/a | Yes: execution agents that must work a parent order | n/a |
| 9 | Gode & Sunder, zero-intelligence traders | 1993 | 1,857 | Random budget-limited traders already reach efficient prices | Check (gym-CDA likely has ZI bots) | n/a | Baseline: learned agents must beat ZI on the same market | n/a |
| 10 | Easley et al., PIN | 1996 | 1,694 | Probability that a trade is informed | No | n/a | Diagnostic for learned flow | n/a |

Next in line: Avellaneda & Stoikov 2008 678; Farmer, Patelli & Zovko 2005 558.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Titles here are shortened. Automated market makers (AMMs) dominate recent citations. EarnHFT was dropped because its preprint is from September 2023.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Uniswap and automated market maker economics | 182 | Constant-function market makers as a venue | n/a | Yes: an AMM market type beside the CDA | Not looked up |
| 2 | Predictable losses of AMM liquidity providers | 117 | Loss-versus-rebalancing (LVR) measures what liquidity providers lose to informed traders | n/a | Yes: liquidity-provider agents scored with LVR | Not looked up |
| 3 | AMM arbitrage with fees | 110 | Fees and block timing set arbitrage profit | n/a | Yes: fee rules as a market parameter, including dynamic fees | Not looked up |
| 4 | Optimal execution on DeFi AMMs | 56 | How to split trades on an AMM | n/a | Idea only | Not looked up |
| 5 | Deep RL with order-book imbalance for high-frequency trading | 49 | RL with imbalance features | Pure | Checks the imbalance tests already planned | Not looked up |
| 6 | Coexisting limit order book and AMM | 46 | Liquidity split between two venue types | n/a | Yes: a mixed CDA plus AMM market | Not looked up |
| 7 | Deep learning for limit order book forecasting: a guide | 40 | Mid-price forecasting | Crutch | No | Not looked up |
| 8 | Review of limit order book simulations | 39 | Survey of simulators and their realism | n/a | Yes: a realism checklist | None (survey) |
| 9 | Short-term predictability with deep learning | 36 | Forecasting | Crutch | No | Not looked up |
| 10 | LOB-Bench | 34 | Scores for how realistic a simulated order book is | n/a | Yes: realism scores for gym-CDA against real data | Not looked up |

Next in line: am-AMM (31), an AMM whose fee-setting rights are auctioned.

## 7. Curriculum and open-ended learning

Counts from OpenAlex. The newer open-ended RL papers (POET, PAIRED, PLR, ACCEL) fall below this list on all-time counts.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Bengio et al., curriculum learning | 2009 | 8,856 | Easy examples first, then harder | Yes (edge-dial curriculum) | Pure | Nothing new | n/a |
| 2 | Tobin et al., domain randomization | 2017 | 5,659 | Randomize the simulator so the policy works on reality | Yes (market-type randomization) | Pure | Nothing new | None listed |
| 3 | Hindsight Experience Replay | 2017 | 2,916 | Relabel failed episodes with goals they did reach | No | Pure | Low; agents aren't goal-conditioned | [Other](https://github.com/DLR-RM/stable-baselines3) |
| 4 | MentorNet | 2018 | 2,035 | A learned curriculum over noisy data | No | n/a | No | Not indexed; paper links [google/mentornet](https://github.com/google/mentornet) |
| 5 | OpenAI, Rubik's cube with a robot hand | 2019 | 1,893 | Automatic domain randomization: widen ranges once the agent copes | Partly (learnability curriculum) | Pure | Yes: widen market-parameter ranges automatically as agents master them | [Other](https://github.com/bay3s/auto-dr) |
| 6 | Kumar et al., self-paced learning | 2010 | 1,833 | Learner picks samples it can handle | No | Pure | Low | n/a |
| 7 | Lehman & Stanley, novelty search | 2011 | 1,385 | Reward new behavior, not the objective | Partly (league diversity) | Pure (intrinsic reward) | Maybe: keep an archive of distinct trading styles | n/a |
| 8 | Tremblay et al., domain randomization with synthetic data | 2018 | 1,377 | Same as 2 for vision | Covered by 2 | Pure | Nothing new | Not indexed |
| 9 | Wang et al., curriculum learning survey | 2021 | 1,325 | Survey | n/a | n/a | n/a | Not indexed |
| 10 | Jiang et al., self-paced curriculum | 2015 | 626 | Mix a fixed curriculum with self-pacing | No | Pure | Low | n/a |

Left out as off-topic: FlexMatch 2021 1,372 (semi-supervised labels).

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Most are curricula for LLM RL, but the curriculum rules carry over to pure RL because they only decide which tasks to train on.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | WebRL | 408 | Make new tasks from failed attempts | LLM | Idea: build the next scenarios from the agent's losses | [Official](https://github.com/thudm/webrl) |
| 2 | Self-Evolving Curriculum (SEC) | 157 | A bandit picks the task type; its reward is the absolute advantage, a proxy for learning gain | Pure (curriculum part) | Yes: bandit over market types by learning gain | [Official](https://github.com/servicenow/sec) |
| 3 | AdaRFT | 133 | Keep task difficulty near a target success rate | Pure (curriculum part) | Yes: target-success difficulty for market generators | [Official](https://github.com/uscnlp-lime/verl) |
| 4 | OMNI-EPIC | 130 | A foundation model writes new environments in code | L3 | Locked L3 | [Official](https://github.com/maxencefaldor/omni-epic) |
| 5 | E2H Reasoner | 126 | Easy to hard, then fade the easy tasks out | Pure (schedule) | Yes: fade easy markets out | [Official](https://github.com/divelab/e2h-reasoning) |
| 6 | R3 (reverse curriculum RL) | 117 | Start from late states and slide the start earlier | Pure (schedule) | Yes: start episodes mid-session, move the start back | [Official](https://github.com/woooodyy/llm-reverse-curriculum-rl) |
| 7 | CORAL | 99 | Curriculum method (not read in detail) | Not checked | Not checked | Not looked up |
| 8 | Kinetix | 74 | A huge procedurally generated task space trained in JAX | Pure | Yes: procedurally generated markets | None listed |
| 9 | Prompt Curriculum Learning | 66 | The critic picks tasks of middle difficulty with no extra rollouts | Pure (curriculum part) | Yes: cheap difficulty estimates from the critic | None listed |
| 10 | DUMP | 60 | Upper-confidence-bound sampling over task distributions by mean absolute advantage | Pure (curriculum part) | Yes: UCB sampling over regime generators | [Official](https://github.com/zhentingwang/dump) |

Next in line: SFL (58), already in the design.

## 8. Meta-learning

Counts from OpenAlex. The all-time list is mostly few-shot image classification, which has little to give gym-CDA. Two classics did not match in OpenAlex (Andrychowicz et al., learning to learn by gradient descent by gradient descent; Ravi and Larochelle), so the list has nine papers.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | MAML | 2017 | 16,225 | Learn weights that adapt in a few gradient steps | No | Pure | Low; in-context adaptation (9) fits trading better | [Official](https://github.com/cbfinn/maml); RL: [maml\_rl](https://github.com/cbfinn/maml_rl) |
| 2 | Matching networks | 2016 | 9,786 | Few-shot classification by attention over examples | No | Crutch if used as a regime classifier | No | [Other](https://github.com/oscarknagg/few-shot) |
| 3 | Prototypical networks | 2017 | 9,210 | Classify by distance to class means | No | Crutch if used as a regime classifier | No | [Official](https://github.com/jakesnell/prototypical-networks) |
| 4 | Relation network | 2018 | 6,022 | Learned similarity for few-shot | No | Crutch if used as a regime classifier | No | Not indexed |
| 5 | Siamese networks (Koch et al.) | 2015 | 4,999 | Twin nets for one-shot matching | No | Crutch if used as a regime classifier | No | n/a |
| 6 | Reptile, first-order meta-learning | 2018 | 3,927 | Cheap MAML | No | Pure | Low | None listed |
| 7 | Hospedales et al., meta-learning survey | 2021 | 3,594 | Survey | n/a | n/a | n/a | Not indexed |
| 8 | Memory-augmented networks (Santoro et al.) | 2016 | 2,624 | External memory for fast binding | Partly (AMAGO) | Pure | Nothing new | Not indexed |
| 9 | Wang et al., learning to reinforcement learn | 2016 | 1,207 | A recurrent policy learns to adapt within an episode | Yes (AMAGO, meta-RL) | Pure | Nothing new; it is the root of the AMAGO idea | Not indexed |

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Titles of the surveys are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Meta-learning review | 498 | Overview | n/a | Nothing new | None (survey) |
| 2 | Few-shot meta-learning survey | 314 | Overview | n/a | Nothing new | None (survey) |
| 3 | Domain generalization via meta-learning survey | 176 | Train so the model works on domains it never saw | n/a | Yes: a leave-one-market-type-out test split | None (survey) |
| 4 | MALMEN | 164 | Meta-learned editing of model weights | LLM | No | Not looked up |
| 5 | SKILL0 | 140 | LLM agent skill learning | LLM | No | Not looked up |
| 6 | ReMA | 127 | A high-level planner agent and a low-level executor trained together with MARL | LLM | Idea: a two-level trader (planner and executor) | [Official](https://github.com/ziyuwan/rema-public) |
| 7 | XLand-MiniGrid | 81 | Procedurally sampled rule sets for meta-RL, in JAX | Pure | Yes: sample market rule sets, not only parameters | [Official](https://github.com/corl-team/xland-minigrid) |
| 8 | Meta-World+ | 69 | A cleaned-up meta-RL benchmark | Pure | Idea only | Not looked up |
| 9 | LLMs as in-context bandit learners | 67 | In-context RL by LLMs | LLM | No | Not looked up |
| 10 | In-context RL survey | 66 | Overview | Pure | Checks AMAGO, already in the design | None (survey) |

## 9. Risk management

Counts from OpenAlex. Volatility models and risk measures are included; asset pricing (CAPM) and option pricing are left out.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Markowitz, portfolio selection | 1952 | 37,361 | Trade mean return against variance | Partly (tail-risk objectives) | Pure (a reward term) | Maybe: a mean-variance reward arm as the simple baseline for CVaR | n/a |
| 2 | Bollerslev, GARCH | 1986 | 29,397 | Volatility clusters and persists | Partly (realism gate) | Grey if fed in as a feature | Yes: fit GARCH to sim returns as a realism check | n/a |
| 3 | Engle, ARCH | 1982 | 28,076 | Variance depends on recent shocks | Partly | Grey as a feature | Same as 2 | n/a |
| 4 | Nelson, EGARCH | 1991 | 12,992 | Falls raise volatility more than rises | No | n/a | Yes: check the sim shows this leverage effect | n/a |
| 5 | Artzner et al., coherent risk measures | 1999 | 11,002 | Rules a sound risk measure must follow | Partly | n/a | Framing: why CVaR and not VaR | n/a |
| 6 | Engle, DCC | 2002 | 9,207 | Time-varying correlation across assets | No | n/a | No; one asset | n/a |
| 7 | Rockafellar & Uryasev, CVaR | 2000 | 9,056 | Optimize expected loss in the worst tail | Yes (tail-risk objectives) | Pure | Nothing new | n/a |
| 8 | Merton, lifetime portfolio selection | 1969 | 5,887 | Dynamic portfolio choice under uncertainty | No | n/a | No | n/a |
| 9 | Rockafellar & Uryasev, CVaR for general losses | 2002 | 4,831 | CVaR for discrete loss distributions | Yes | Pure | Nothing new | n/a |
| 10 | Baillie et al., FIGARCH | 1996 | 2,704 | Long memory in volatility | No | n/a | Realism check on slow volatility decay | n/a |

Next in line: Moreira & Muir, volatility-managed portfolios 2017 737 (in design as volatility scaling).

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | DSAC (distributional soft actor-critic) | 166 | Learn the whole return distribution and correct overestimation | Pure | Yes: a distributional critic with a risk objective | Not looked up |
| 2 | CVaR-constrained policy optimization | 105 | Limit tail loss as a hard constraint | Pure | Yes: a CVaR constraint on drawdown | Not looked up |
| 3 | Physics-informed RL deep hedging with systemic risk | 76 | Hedging with a systemic-risk term | Pure | Low | Not looked up |
| 4 | Risk-sensitive MDPs: an overview | 69 | Overview | n/a | Nothing new | None (survey) |
| 5 | Deep hedging with generative market models | 64 | Train hedgers on generated price paths | Pure (the generator is the environment) | Yes: train against generated stress paths | Not looked up |
| 6 | Risk-adjusted deep RL portfolio with multiple rewards | 63 | Separate reward heads for return and risk | Pure | Yes: multi-reward value heads | Not looked up |
| 7 | VaR and CVaR stress testing | 49 | Stress scenarios for tail risk | n/a | Idea only | Not looked up |
| 8 | Risk-sensitive deep RL portfolio | 40 | Risk-sensitive objective | Pure | Low | Not looked up |
| 9 | FinRL-DeepSeek | 40 | LLM signals inside RL trading | Crutch | No | Not looked up |
| 10 | Extreme value theory for VaR and expected shortfall: a review | 38 | Tail estimates from extreme value theory | n/a | Yes: a tail-risk line in the arms ledger | None (survey) |

## 10. Rough path theory

Counts from OpenAlex. This is a small mathematical field whose main references are monographs, so books are included here and marked.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Lyons, differential equations driven by rough signals | 1998 | 1,423 | The signature summarizes a path's effect on any system it drives | Yes (signatures) | Pure (fixed transform) | Nothing new | n/a |
| 2 | Hairer, regularity structures | 2014 | 1,258 | Rough paths extended to stochastic PDEs | No | n/a | No | Not indexed |
| 3 | Friz & Victoir (book) | 2010 | 1,238 | Reference text | n/a | n/a | n/a | n/a |
| 4 | Kidger et al., neural controlled differential equations | 2020 | 1,158 | A network that evolves continuously, driven by the input path | No | Pure (trained by the RL loss) | Yes: an encoder for irregular event-time order flow, next to the signature arm | Not indexed |
| 5 | Gatheral, Jaisson & Rosenbaum, volatility is rough | 2018 | 842 | Log-volatility is very rough (Hurst near 0.1) | No | n/a | Yes: a realism check on the sim's volatility roughness | Not indexed |
| 6 | Gubinelli, controlling rough paths | 2004 | 711 | Simpler rough integration | n/a | n/a | n/a | n/a |
| 7 | Lyons, Caruana & Lévy (lecture notes) | 2007 | 704 | Reference text | n/a | n/a | n/a | n/a |
| 8 | Lyons & Qian (book) | 2002 | 627 | Reference text | n/a | n/a | n/a | n/a |
| 9 | Friz & Hairer (book) | 2014 | 550 | Reference text | n/a | n/a | n/a | n/a |
| 10 | Hambly & Lyons, uniqueness of the signature | 2010 | 417 | The signature fixes a path up to tree-like detours | Supports the signature arm | n/a | Justifies signatures as lossless features | n/a |

Next in line: Coutin & Qian 2002 391; Chevyrev & Kormilitzin, signature primer 386.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mostly theory, so code was not looked up. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Universal approximation for càdlàg paths and Lévy signature models | 68 | Signatures for paths with jumps | Pure | Yes: jump-aware signatures for order flow | Not looked up (theory) |
| 2 | Rough and path-dependent volatility | 43 | Volatility depends on the past path | n/a | Yes: check simulated volatility for path dependence | Not looked up (theory) |
| 3 | Signature-kernel conditional independence tests | 42 | Test causal links between whole paths | n/a | Yes: causal tests between bot flows and price | Not looked up (theory) |
| 4 | Cass and Salvi lecture notes on rough paths | 42 | Teaching notes | n/a | Nothing new | None (notes) |
| 5 | Weighted signature kernels | 32 | Weight the terms of the kernel | n/a | Low | Not looked up (theory) |
| 6 | The Signature Kernel | 30 | A kernel between whole paths | n/a | Yes: a two-sample (MMD) realism test of gym-CDA paths against real data | Not looked up (theory) |
| 7 | Path-by-path regularisation | 28 | Theory | n/a | No | Not looked up (theory) |
| 8 | Path-dependent PDE solver via signature kernels | 27 | Theory | n/a | No | Not looked up (theory) |
| 9 | Deep signature algorithm for path-dependent options | 27 | Signatures for pricing | n/a | Low | Not looked up (theory) |
| 10 | Insertion pre-Lie products | 23 | Algebra | n/a | No | Not looked up (theory) |

## 11. High-performance computing for RL

Counts from OpenAlex. Simulators, benchmarks and distributed training systems are included.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | OpenAI Gym | 2016 | 10,810 | Standard environment interface | Yes (gym-CDA uses it) | n/a | Nothing new | None listed |
| 2 | MuJoCo | 2012 | 9,535 | Fast physics simulator | No | n/a | No | n/a |
| 3 | Arcade Learning Environment | 2013 | 3,752 | Shared benchmark suite | No | n/a | Idea only: a fixed benchmark set of markets | [Other](https://github.com/mgbellemare/Arcade-Learning-Environment) |
| 4 | Isaac Gym | 2021 | 2,582 | Whole simulation and learning on the GPU | Yes (GPU simulator) | n/a | Nothing new | None listed |
| 5 | IMPALA | 2018 | 2,042 | Many actors, one learner, V-trace correction for stale data | No | Pure | Maybe: if actors and learner split across machines | [Official](https://github.com/deepmind/scalable_agent) |
| 6 | Ray | 2017 | 2,038 | Distributed task framework | No | n/a | Tooling | [Official](https://github.com/ray-project/ray) |
| 7 | RLlib | 2018 | 1,504 | Multi-agent RL library on Ray | No | n/a | Tooling | Not indexed |
| 8 | Ape-X | 2018 | 1,025 | Distributed prioritized replay | No | Pure | Low | Not indexed |
| 9 | Brax | 2021 | 775 | JAX physics on accelerators | Partly (GPU simulator) | n/a | Nothing new | Not indexed |
| 10 | Machado et al., revisiting ALE | 2018 | 705 | Sticky actions and fair evaluation rules | No | n/a | Yes: fixed evaluation protocol (random delays, fixed seeds) for arm comparisons | Not indexed |

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. JaxMARL and Jumanji were dropped because their preprints are from 2023.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Isaac Lab | 578 | GPU robot learning framework | n/a | Nothing new | None listed |
| 2 | Gymnasium | 236 | The maintained Gym interface | n/a | Nothing new | None listed |
| 3 | MuJoCo Playground | 184 | GPU physics with sim-to-real | n/a | No | None listed |
| 4 | Craftax | 137 | A whole open-ended game written in JAX, run on the GPU | Pure | Idea: the whole market simulator in JAX | [Official](https://github.com/michaeltmatthews/craftax) |
| 5 | mjlab | 136 | GPU robot learning | n/a | No | Not looked up |
| 6 | XLand-MiniGrid | 81 | Procedural rule sets in JAX (also in field 8) | Pure | Yes (see field 8) | [Official](https://github.com/corl-team/xland-minigrid) |
| 7 | Kinetix | 74 | Procedurally generated tasks in JAX (also in field 7) | Pure | Yes (see field 7) | None listed |
| 8 | Cross-environment Cooperation | 30 | Train on a wide generated set of environments so the agent plays well with new partners zero-shot | Pure | Yes: generated market distributions for zero-shot play against unseen bots | [Official](https://github.com/kjha02/crossenvcooperation) |
| 9 | Robust Gymnasium | 28 | A battery of perturbations (also in field 17) | Pure | Yes (see field 17) | Not looked up |
| 10 | NAVIX | 23 | MiniGrid rewritten in JAX | n/a | No | Not looked up |

Next in line: SocialJax (20); MEAL (19), a continual multi-agent RL benchmark; and JaxMARL-HFT (9), GPU multi-agent RL for high-frequency trading on a limit order book, the closest match to gym-CDA found anywhere in this search.

## 12. Off-policy evaluation

Off-policy evaluation estimates how well a policy would do using episodes that a different policy played. Counts are from OpenAlex, read 15 December 2026. For gym-CDA it is an evaluation tool, not a training method: it can screen a new arm on logged episodes before it gets PC hours.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Precup, Sutton and Singh, eligibility traces for off-policy evaluation | 2000 | 985 | Per-decision importance sampling | No | Pure (evaluation) | Yes: cheap pre-screen of an arm from logged episodes | Not indexed |
| 2 | Dudík, Langford and Li, doubly robust policy evaluation | 2011 | 714 | Doubly robust estimate: value model plus importance weights | No | Pure (evaluation) | Yes: lower-variance pre-screen | None listed |
| 3 | Li et al., unbiased offline evaluation of bandits | 2011 | 683 | Replay evaluation on logged random actions | No | Pure (evaluation) | Idea: keep a log of random-action episodes for replay checks | Not indexed |
| 4 | Jiang and Li, doubly robust off-policy evaluation for RL | 2016 | 679 | Doubly robust estimate for multi-step episodes | No | Pure (evaluation) | Yes: the form to use for full episodes | Not indexed |
| 5 | Thomas and Brunskill, data-efficient off-policy evaluation | 2016 | 668 | Blend model-based and importance estimates | No | Grey (needs a market model) | Low | Not indexed |
| 6 | Dudík et al., doubly robust evaluation and optimization | 2014 | 399 | Journal version of row 2 | No | Pure (evaluation) | Same as row 2 | Not indexed |
| 7 | Swaminathan and Joachims, counterfactual risk minimization | 2015 | 363 | Variance-penalised learning from logs | No | Grey (learns from logs, not by playing) | Low | Not indexed |
| 8 | Thomas et al., high-confidence off-policy evaluation | 2015 | 354 | Lower confidence bound on a new policy's value | No | Pure (evaluation) | Yes: promote an arm only if its lower bound beats the incumbent | Not indexed |
| 9 | Farajtabar et al., more robust doubly robust | 2018 | 299 | Fit the value model to cut estimate variance | No | Pure (evaluation) | Low | Not indexed |
| 10 | Kallus and Uehara, double reinforcement learning | 2020 | 250 | Efficient estimate with cross-fitting | No | Pure (evaluation) | Low | Not indexed |

Next in line are offline RL papers that learn from logs: Levine et al.'s survey (3,697), CQL (3,521), IQL (2,037) and TD3+BC (1,532). Learning from logs breaks your pure-RL rule, so they are context only.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. No off-policy evaluation paper from this period reached the top ten; offline RL with diffusion models dominates.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | FISOR | 124 | Learn a hard feasible region first, then optimize inside it | Pure | Idea: a hard safe region for inventory and losses | [Official](https://github.com/zhengyinan-air/fisor) |
| 2 | Diffusion World Model | 91 | Diffusion model predicts long futures | Crutch | No | None listed |
| 3 | WSRL | 88 | Warm start from offline data, then online RL without keeping that data | Crutch (warm start) | No, by Huan's rule | [Official](https://github.com/zhouzypaul/wsrl) |
| 4 | OREO | 85 | Offline RL for LLM reasoning | LLM | No | Not looked up |
| 5 | QT (Q-value regularized transformer) | 74 | Sequence policy kept honest by a Q-function | Pure (offline) | Low | Not indexed |
| 6 | CGDT (critic-guided decision transformer) | 74 | Sequence policy guided by a critic | Pure (offline) | Low | Not indexed |
| 7 | DTQL (diffusion trusted Q-learning) | 70 | One-step policy kept near a diffusion model of the data | Pure (offline) | Low | [Other](https://github.com/TianyuCodings/Diffusion_Trusted_Q_Learning) |
| 8 | DRO (LLM) | 65 | Offline preference learning for LLMs | LLM | No | Not looked up |
| 9 | Diffusion-DICE | 65 | Distribution-correction weights with diffusion | Pure (offline) | Low | Not indexed |
| 10 | DiffStitch | 63 | Make new training paths by stitching old ones | Pure (offline) | Low | Not indexed |

## 13. Out-of-distribution and change detection

These methods notice when data stops looking like what a model was trained on, or when a series changes regime. Counts are from OpenAlex. In gym-CDA a fixed detector can feed a flag into the observation; the agent still learns only by RL, so this stays pure.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Chandola, Banerjee and Kumar, anomaly detection survey | 2009 | 16,426 | Map of anomaly detectors | No | n/a | Reference only | Not indexed |
| 2 | Hamilton, regime switching | 1989 | 11,752 | Hidden regimes that switch by a Markov chain | Partly (regime generator) | Pure as a fixed filter; grey if learned in the agent | Maybe: regime probability from a fixed filter as an observation | n/a |
| 3 | Liu, Ting and Zhou, isolation forest | 2008 | 10,981 | Outliers separate in few random splits | No | Pure as a fixed transform | Maybe: anomaly score of the book state as an observation | Not indexed |
| 4 | Breunig et al., local outlier factor | 2000 | 8,464 | Outlier score from local density | No | Pure as a fixed transform | Low | Not indexed |
| 5 | Schölkopf et al., one-class SVM | 2001 | 7,595 | Boundary around normal data | No | Pure as a fixed transform | Low | Not indexed |
| 6 | Page, CUSUM | 1954 | 7,448 | Running sum that alarms on a mean shift | No | Pure | Yes: CUSUM flag on order flow or spread as an observation, and a drift monitor | n/a |
| 7 | Bai and Perron, multiple structural breaks | 1998 | 7,358 | Find and date several breaks | No | Pure (offline check) | Yes: test an arm's P&L series for breaks before trusting its average | n/a |
| 8 | Pettitt, non-parametric change point | 1979 | 5,544 | Rank test for one change point | No | Pure (offline check) | Low | n/a |
| 9 | Hendrycks and Gimpel, out-of-distribution baseline | 2016 | 5,456 | Low top probability flags unfamiliar inputs | No | Pure (uses the policy's own output) | Yes: low policy confidence as an OOD check on held-out markets | [Official](https://github.com/hendrycks/error-detection) |
| 10 | Andrews, tests for parameter instability | 1993 | 5,001 | Break test with unknown date | No | Pure (offline check) | Low (row 7 covers it) | n/a |

Next in line: Pang et al.'s deep anomaly detection review (4,249).

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | NegPrompt | 124 | Learn negative prompts for out-of-distribution detection | Vision-language | No | [Official](https://github.com/mala-lab/negprompt) |
| 2 | Unsupervised concept-drift detectors: benchmark and survey | 117 | Which drift detectors work without labels | n/a | Yes: drift alarms on live market features | Not looked up |
| 3 | DriftLens | 100 | Real-time drift detection on a model's own embeddings | n/a | Yes: drift checks on the policy's embeddings | Not indexed |
| 4 | Out-of-distribution detection: a task-oriented survey | 99 | Overview | n/a | Nothing new | None (survey) |
| 5 | Concept drift in data streams: a systematic review | 94 | Overview | n/a | Nothing new | None (survey) |
| 6 | Cross-domain OOD detection with class imbalance | 91 | OOD under skewed classes | n/a | Low | Not looked up |
| 7 | Explainability in concept drift: a systematic review | 90 | Explaining why drift was flagged | n/a | Idea only | None (survey) |
| 8 | PALM | 89 | Several prototypes per class; OOD score is distance to the nearest | n/a | Yes: prototype distance as a regime OOD score | [Official](https://github.com/jeff024/palm) |
| 9 | Proceed | 88 | Adapt the model before a predicted drift arrives | Crutch as a forecaster; the idea is pure | Idea: adapt ahead of scheduled regime changes | [Official](https://github.com/sjtu-dmtai/onlinetsf) |
| 10 | Graph OOD generalization via causal intervention | 87 | OOD on graphs | n/a | Low | Not looked up |

Next in line: a survey of LLMs for anomaly and OOD detection (78).

## 14. Causal inference

These are tools for telling cause from correlation. Most are statistics and economics papers, and none trains an agent. Counts are from OpenAlex, and two are books (marked). For gym-CDA they sharpen how arms and market effects are tested.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Rosenbaum and Rubin, propensity score | 1983 | 38,258 | Compare like with like through treatment probability | No | n/a (analysis) | Low | n/a |
| 2 | Granger, causality tests | 1969 | 30,542 | Does the past of X help forecast Y | No | n/a (analysis) | Maybe: check which bot type's order flow leads price in the simulator | n/a |
| 3 | Shadish, Cook and Campbell (book) | 2002 | 16,897 | Threats to the validity of an experiment | Partly (sealed test, replication) | n/a | A checklist for the pass bar | n/a |
| 4 | Pearl, Causality (book) | 2009 | 14,419 | Causal graphs and interventions | No | n/a | Yes: intervention ablations (switch off one bot type or one input) instead of reading correlations | n/a |
| 5 | Rubin, potential outcomes | 1974 | 12,428 | An effect is the gap between two worlds | Partly (paired seeds) | n/a | Nothing new | n/a |
| 6 | Holland, statistics and causal inference | 1986 | 7,413 | No causation without manipulation | Partly | n/a | Nothing new | n/a |
| 7 | Angrist, Imbens and Rubin, instrumental variables | 1996 | 7,172 | An outside nudge isolates an effect | No | n/a | Low | n/a |
| 8 | Hainmueller, entropy balancing | 2012 | 6,944 | Reweight controls to match | No | n/a | Low | n/a |
| 9 | Stuart, matching methods review | 2010 | 6,840 | Overview of matching | No | n/a | Low | n/a |
| 10 | Robins, Hernán and Brumback, marginal structural models | 2000 | 6,578 | Weights for treatments that change over time | No | n/a | Low | n/a |

Next in line: Chernozhukov et al.'s double machine learning (5,869) and Wager and Athey's causal forests (4,474). I left out applied panel-data econometrics (Sun and Abraham, Dumitrescu and Hurlin, de Chaisemartin), which rank higher but are about policy studies, not causal methods for agents.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Applied Causal Inference Powered by ML and AI (book) | 200 | Double machine learning (DML) and related tools | n/a | Yes: DML estimates of each arm's effect | None (book) |
| 2 | Efficient causal graph discovery using LLMs | 137 | LLM proposes causal links | LLM | No | Not looked up |
| 3 | The value added of ML to causal inference | 116 | Where ML helps causal estimates | n/a | Low | Not looked up |
| 4 | Causal chambers | 111 | Physical testbeds where the true causal graph is known | n/a | Yes: use gym-CDA as a known-truth causal testbed | Not looked up |
| 5 | Causal emergence survey | 102 | Overview | n/a | Nothing new | None (survey) |
| 6 | Do-PFN | 95 | A pretrained network estimates causal effects in context | n/a | Idea only | Not looked up |
| 7 | LLMs for causal discovery: a survey | 87 | Overview | LLM | Nothing new | None (survey) |
| 8 | CausalFormer | 72 | Temporal causal discovery with a transformer | n/a | Yes: find which bot flows drive price | Not looked up |
| 9 | LLM-driven causal discovery via harmonized prior | 68 | LLM priors for causal discovery | LLM | No | Not looked up |
| 10 | Causal discovery with functional causal models: a survey | 67 | Overview | n/a | Nothing new | None (survey) |

Next in line: ALCM (63), DML tuning (62) and CausalStock (48).

## 15. Mechanism design for markets

Mechanism design studies how a market's rules shape what traders do. Counts are from OpenAlex. In gym-CDA these are ideas for market types and fee rules that agents train against, not agent methods, so they keep the agents pure RL.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Vickrey, counterspeculation and auctions | 1961 | 9,170 | Second-price auction makes truthful bids best | No | Pure (market rule) | Low: a continuous double auction is not sealed-bid | n/a |
| 2 | Gale and Shapley, stable matching | 1962 | 7,940 | Deferred acceptance | No | n/a | No | n/a |
| 3 | Myerson, optimal auction design | 1981 | 7,100 | Revenue-maximising auction | No | n/a | Low | n/a |
| 4 | Milgrom and Weber, theory of auctions | 1982 | 4,314 | Linked values and the winner's curse | No | Pure (environment) | Idea: linked private values for need-driven agents | n/a |
| 5 | Groves, incentives in teams | 1973 | 4,040 | VCG payments | No | Pure (market rule) | Low | n/a |
| 6 | Clarke, multipart pricing | 1971 | 3,837 | Pivot rule in VCG | No | Pure (market rule) | Low | n/a |
| 7 | Myerson and Satterthwaite, efficient bilateral trading | 1983 | 2,937 | Fully efficient trade is impossible with private values | No | n/a | Yes as a check: the oracle-relative pass bar should not expect full efficiency | n/a |
| 8 | McSherry and Talwar, design via differential privacy | 2007 | 2,711 | Exponential mechanism | No | n/a | No | n/a |
| 9 | Abdulkadiroğlu and Sönmez, school choice | 2003 | 1,987 | Matching for school places | No | n/a | No | n/a |
| 10 | Budish, Cramton and Shim, frequent batch auctions | 2015 | 1,043 | Clearing in short batches removes the speed race | No | Pure (environment) | Yes: a batch-auction market type in the market-type probe | n/a |

Next in line: Gode and Sunder's zero-intelligence traders already sit in section 6.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Two energy-market papers are applications, kept because they train MARL traders in a double auction. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | MARL with privacy for a continuous double auction peer-to-peer energy market | 115 | MARL traders in a CDA | Pure | Yes: the closest applied match to gym-CDA; a cross-check | Not looked up |
| 2 | GemNet | 52 | A network that learns strategy-proof mechanisms | n/a | Idea: learn market rules that resist manipulation | Not indexed |
| 3 | LLM Economist | 41 | LLM agents in a simulated economy | LLM | Locked L3 | Not looked up |
| 4 | Multi-agent deep RL for a centralized double-sided auction electricity market | 36 | MARL in a double-sided auction | Pure | Yes: a second CDA cross-check | Not looked up |
| 5 | Mechanism design with output advice | 28 | Mechanisms that use predictions but stay safe if the predictions are wrong | n/a | Idea only | Not looked up (theory) |
| 6 | Strategically-robust bidding in first-price auctions | 27 | Bidding that others can't exploit | Pure | Yes: a robustness test for bidding agents | Not indexed |
| 7 | LLM-Auction | 25 | LLM bidders | LLM | No | Not looked up |
| 8 | Uniqueness of Bayesian coarse correlated equilibria in first-price and all-pay auctions | 22 | When learning dynamics have only one outcome | n/a | Yes: a sanity check on league results | Not looked up (theory) |
| 9 | Clock auctions with unreliable advice | 21 | Robust auctions with predictions | n/a | Low | Not looked up (theory) |
| 10 | Strategizing against no-regret learners in first-price auctions | 20 | How a strategic agent exploits learning bidders | Pure | Yes: an exploiter that targets no-regret bots | Not looked up (theory) |

Next in line: online combinatorial allocations (20).

## 16. Interpretability

These methods explain which inputs drove a model's output. Counts are from OpenAlex. Run after training, they change nothing in how agents learn, so they stay pure. Their main use in gym-CDA is catching leaks, like the size tell found earlier.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Lundberg and Lee, SHAP | 2017 | 60,524 | Shapley-value credit for each input | No | Pure (analysis) | Yes: attribute actions to observation inputs to catch leaks | [Other](https://github.com/slundberg/shap) |
| 2 | Selvaraju et al., Grad-CAM | 2017 | 34,400 | Gradient-weighted activation maps | No | Pure (analysis) | Low: built for image networks | [Official](https://github.com/ramprs/grad-cam) |
| 3 | Ribeiro, Singh and Guestrin, LIME | 2016 | 29,959 | Simple local model explains one output | No | Pure (analysis) | Maybe: quick check of a single odd trade | [Official](https://github.com/marcotcr/lime-experiments) |
| 4 | Zeiler and Fergus, visualizing convolutional networks | 2014 | 19,476 | Show what each layer responds to | No | n/a | Low | [Other](https://github.com/pytorch/captum) |
| 5 | Rudin, stop explaining black boxes | 2019 | 17,374 | Prefer models that are readable by design | No | n/a | Low | Not indexed |
| 6 | Barredo Arrieta et al., explainable AI survey | 2019 | 16,298 | Map of explainability methods | No | n/a | Reference only | Not indexed |
| 7 | Zhou et al., class activation maps | 2016 | 14,000 | Activation maps from global pooling | No | n/a | Low | Not indexed |
| 8 | Sundararajan, Taly and Yan, Integrated Gradients | 2017 | 11,070 | Gradients summed along a path from a baseline | No | Pure (analysis) | Yes: cheaper than SHAP for the policy network, per input group (book level, signature term) | [Official](https://github.com/ankurtaly/Attributions) |
| 9 | Simonyan, Vedaldi and Zisserman, saliency maps | 2013 | 9,855 | Input gradient as importance | No | Pure (analysis) | Low (row 8 does it better) | [Other](https://github.com/pytorch/captum) |
| 10 | Adadi and Berrada, explainable AI survey | 2018 | 9,286 | Survey | No | n/a | Reference only | n/a |

Next in line: Grad-CAM++ (5,250).

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mechanistic interpretability of LLMs dominates; the methods work on any network, a policy net included.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Mechanistic interpretability for AI safety: a review | 762 | Overview | n/a | Nothing new | None (survey) |
| 2 | Scaling Monosemanticity | 638 | Sparse autoencoders (SAEs) at scale find readable features | n/a | Yes: SAEs on the policy's activations to see what it reacts to | Not looked up |
| 3 | Sparse Feature Circuits | 554 | Causal graphs of SAE features that explain a behavior | n/a | Yes: trace which features drive a trade | [Official](https://github.com/saprmarks/feature-circuits) |
| 4 | Unlocking the black box: a review | 482 | Overview | n/a | Nothing new | None (survey) |
| 5 | Open problems in mechanistic interpretability | 457 | Overview | n/a | Nothing new | None (survey) |
| 6 | Rethinking interpretability in the era of LLMs | 362 | Overview | LLM | Nothing new | None (survey) |
| 7 | How to use and interpret activation patching | 331 | Swap activations between two runs to find what causes a difference | n/a | Yes: find what makes the agent trade in one market and not another | Not looked up |
| 8 | Transcoders Find Interpretable LLM Feature Circuits | 328 | A sparse stand-in for each MLP layer makes circuits readable | n/a | Yes: readable circuits through the policy's MLP layers | [Official](https://github.com/jacobdunefsky/transcoder_circuits) |
| 9 | A practical review of mechanistic interpretability | 308 | Overview | n/a | Nothing new | None (survey) |
| 10 | Kolmogorov-Arnold networks for time series | 255 | Layers made of learned one-dimensional functions you can plot | Pure | Idea: small readable policy heads | Not looked up |

Next in line: automatically interpreting millions of features (254).

## 17. Robust, adversarial and safe RL

This field trains policies that hold up when the world shifts, an opponent pushes, or limits must not be broken. Counts are from OpenAlex. Nearly all of it is pure RL.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | García and Fernández, safe RL survey | 2015 | 2,982 | Constrained goals versus safe exploration | No | Pure | Reference only | n/a |
| 2 | Achiam et al., constrained policy optimization | 2017 | 2,228 | Policy updates that keep a cost under a limit | Partly (hard position cap) | Pure | Yes: treat drawdown or inventory as a constraint, not a penalty to tune | Not indexed |
| 3 | Brunke et al., safe learning in robotics | 2022 | 1,510 | Review of safe control and safe RL | No | n/a | Reference only | Not indexed |
| 4 | Alshiekh et al., shielding | 2018 | 1,255 | A shield blocks unsafe actions | Partly (position cap acts as one) | Pure | Maybe: shield for other limits, like order rate | Not indexed |
| 5 | Pinto et al., robust adversarial RL | 2017 | 1,223 | An adversary agent perturbs the world, zero-sum | Partly (exploiters, league) | Pure | Yes: an adversary that sets market conditions (latency, fees, liquidity) against the trader | None listed |
| 6 | Nilim and El Ghaoui, robust MDPs | 2005 | 1,219 | Plan for the worst case of uncertain dynamics | No | Pure | Idea: score arms on their worst regime, not their average | n/a |
| 7 | Berkenkamp et al., safe model-based RL | 2017 | 1,199 | Stability guarantees from a learned model | No | Grey (needs a dynamics model) | No | Not indexed |
| 8 | Huang et al., adversarial attacks on policies | 2017 | 1,152 | Small input changes break policies | No | Pure (test) | Yes: perturb observations at test time to measure brittleness | Not indexed |
| 9 | Iyengar, robust dynamic programming | 2005 | 1,099 | Same idea as row 6 | No | Pure | Same as row 6 | n/a |
| 10 | Tessler, Mankowitz and Mannor, reward constrained policy optimization | 2018 | 878 | A learned multiplier sets the penalty weight | No | Pure | Yes: let a multiplier set the per-step charge instead of a hand sweep | Not indexed |

Next in line: Wiesemann et al. on robust MDPs (671) and Zhang et al.'s state-adversarial MDPs (506), which train against observation noise. I left out SeqGAN and AIRL, which are adversarial imitation and text generation, not robust RL.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | Group Robust Preference Optimization | 152 | Maximize the worst group's result by re-weighting groups that do badly | LLM (the method is general) | Yes: a worst-regime objective across market types | [Official](https://github.com/rsshyam/Group-robust-preference-optimization) |
| 2 | Robust preference optimization via reward model distillation | 81 | Distil several reward models | LLM | No | Not looked up |
| 3 | RIME | 64 | Preference-based RL that survives noisy labels | Pure | Low | Not indexed |
| 4 | Robust MDPs: AI and formal methods (survey) | 59 | Overview | n/a | Nothing new | None (survey) |
| 5 | Reward-robust RLHF | 52 | Robust to reward model errors | LLM | Low | Not looked up |
| 6 | Multi-view message certification in MARL | 52 | Certified robustness of messages between agents | Pure | Low | Not looked up |
| 7 | Distributionally robust RL with interactive data collection | 46 | Learn online a policy that holds up when the dynamics shift | Pure | Yes: robustness to the gap between gym-CDA and real markets | Not looked up |
| 8 | Sample-efficient robust MARL | 39 | Robust Markov games | Pure | Yes: robustness to errors in the opponent mix | Not looked up |
| 9 | Distributionally robust off-dynamics RL | 37 | Train in one dynamics, stay robust in the target dynamics | Pure | Yes: train in sim, robust to real-data dynamics | Not looked up |
| 10 | Robust Gymnasium | 28 | A standard battery of perturbations (observations, actions, dynamics) | Pure | Yes: a perturbation battery for every arm | Not looked up |

## 18. Graph neural networks

Graph networks pass messages between connected items, so they suit a changing set of agents or a book with levels. Counts are from OpenAlex. Trained end to end by the RL loss, they are a pure architecture choice.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Kipf and Welling, graph convolutional networks | 2016 | 46,884 | Convolution over graph neighbours | No | Pure (architecture) | Maybe: encode the agent population as a graph | None listed |
| 2 | Veličković et al., graph attention networks | 2017 | 25,249 | Attention over neighbours | No | Pure (architecture) | Yes: attention over book levels or other agents, any count | [Official](https://github.com/PetarV-/GAT) |
| 3 | Hamilton, Ying and Leskovec, GraphSAGE | 2017 | 25,190 | Sample and aggregate neighbours; works on unseen nodes | No | Pure (architecture) | Yes: handles a varying number of agents per market | [Official](https://github.com/williamleif/GraphSAGE) |
| 4 | Wu et al., graph network survey | 2020 | 16,370 | Map of graph networks | No | n/a | Reference only | None (survey) |
| 5 | Grover and Leskovec, node2vec | 2016 | 14,753 | Node embeddings from random walks | No | Grey (separate pretraining) | Low | [Official](https://github.com/aditya-grover/node2vec) |
| 6 | Scarselli et al., the graph neural network model | 2008 | 13,122 | First graph neural network | No | n/a | Reference only | n/a |
| 7 | Gilmer et al., message passing networks | 2017 | 12,002 | General message passing form | No | Pure (architecture) | Yes: messages between agents feeding the central critic | [Official](https://github.com/brain-research/mpnn) |
| 8 | Perozzi, Al-Rfou and Skiena, DeepWalk | 2014 | 11,767 | Random walks treated as sentences | No | Grey (separate pretraining) | Low | [Other](https://github.com/shenweichen/GraphEmbedding) |
| 9 | Zhou et al., graph network review | 2020 | 9,538 | Review | No | n/a | Reference only | None listed |
| 10 | Schlichtkrull et al., relational graph convolution | 2018 | 8,285 | Different edge types | No | Pure (architecture) | Maybe: typed edges (same side, opposite side, own order) in a book graph | [Official](https://github.com/tkipf/relational-gcn) |

Next in line: spatio-temporal graph convolution (7,811) and LightGCN (7,164).

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. Mostly surveys. Some titles are shortened.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | A review of graph neural networks | 922 | Overview | n/a | Nothing new | None (survey) |
| 2 | Graph neural networks (Nature Reviews Methods Primers) | 721 | Overview | n/a | Nothing new | None (survey) |
| 3 | G-Designer | 291 | A GNN designs how LLM agents talk to each other | LLM | No | Not looked up |
| 4 | Dynamic GNNs: a survey | 269 | Graphs that change over time | n/a | Idea: a trader-interaction graph that changes each step | None (survey) |
| 5 | GNNs in the real world: a survey | 204 | Overview | n/a | Nothing new | None (survey) |
| 6 | Reconstructed GNN with knowledge distillation for anomaly detection | 185 | Graph anomaly detection | n/a | Low | Not looked up |
| 7 | A comprehensive survey of dynamic GNNs | 150 | Overview | n/a | Nothing new | None (survey) |
| 8 | Geometric GNNs: a survey | 146 | Overview | n/a | Nothing new | None (survey) |
| 9 | GNNs meet MARL: a survey | 118 | A graph over agents for the critic and for communication | Pure | Yes: a graph critic over agents | None (survey) |
| 10 | GNNs for equivariant representations of neural networks | 107 | Treat a network's weights as a graph and embed it | Pure | Yes: embed league policies by their weights to measure diversity | Not looked up |

## 19. Time-series foundation models

These are large forecasters pretrained on many series and used zero-shot. Counts are from OpenAlex; the field is only about three years old, so counts are low. Every one is a predictor, which makes it a crutch under your pure-RL rule. At most, a frozen encoder used as an observation transform is grey.

| # | Paper | Year | Cited by | Key concept | In design? | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | Ansari et al., Chronos | 2024 | 2,199 | Turn values into tokens and train a language model | No | Crutch (predictor) | No | [Official](https://github.com/amazon-science/chronos-forecasting) |
| 2 | Zhou et al., One Fits All | 2023 | 1,583 | Fine-tune a frozen language model on series | No | Crutch (predictor) | No | Not indexed; [paper's link](https://github.com/DAMO-DI-ML/One_Fits_All) |
| 3 | Gruver et al., language models as zero-shot forecasters | 2023 | 1,391 | Forecast digit strings with a language model | No | Crutch (predictor) | No | [Official](https://github.com/ngruver/llmtime) |
| 4 | Das et al., TimesFM | 2024 | 1,350 | Patched decoder-only forecaster | No | Crutch (predictor) | No | [Official](https://github.com/google-research/timesfm) |
| 5 | Woo et al., Moirai | 2024 | 1,204 | Masked encoder for any number of variables | No | Crutch (predictor) | No | [Official](https://github.com/salesforceairesearch/uni2ts) |
| 6 | Goswami et al., MOMENT | 2024 | 1,037 | Open masked-encoder models for many tasks | No | Grey as a frozen encoder | Maybe: one arm with frozen embeddings, tested against signatures | [Other](https://github.com/moment-timeseries-foundation-model/moment) |
| 7 | Rasul et al., Lag-Llama | 2023 | 788 | Decoder that uses lags as inputs | No | Crutch (predictor) | No | [Official](https://github.com/time-series-foundation-models/lag-llama) |
| 8 | Jin et al., Time-LLM | 2024 | 703 | Reprogram a frozen language model | No | Crutch (predictor) | No | [Other](https://github.com/kimmeen/time-llm) |
| 9 | Garza, Challu and Mergenthaler-Canseco, TimeGPT-1 | 2023 | 636 | Hosted pretrained forecaster | No | Crutch (predictor) | No | [Official](https://github.com/Nixtla/nixtla) |
| 10 | Liu et al., Timer | 2024 | 509 | GPT-style pretraining on a billion points | No | Crutch (predictor) | No | [Official](https://github.com/thuml/Large-Time-Series-Model) |

The per-dataset forecasting networks these build on have more citations: Informer (13,144), Autoformer (7,363), PatchTST (7,241), Zeng et al. (6,540), Temporal Fusion Transformers (5,552), TimesNet (4,494), DeepAR (4,215), iTransformer (4,204) and FEDformer (4,081). I kept them out of the table because they are not foundation models. One idea from them is pure: PatchTST's patching as the input layout for the policy encoder, trained by the RL loss alone.

### Recent papers (published since 15 Dec 2023)

OpenAlex counts read 15 Dec 2026; young papers, so ranks are noisy. All are forecasters, so as models they are crutches under Huan's rule; a few encoder and benchmarking ideas carry over.

| # | Paper | Cited by | Key concept | Pure-RL fit | Adds to gym-CDA | Code |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | TimeMixer | 1,936 | Mix fine and coarse time scales | Crutch as a forecaster; the encoder idea is pure | Idea: a multiscale observation encoder | [Official](https://github.com/kwuking/TimeMixer) |
| 2 | Moirai | 1,204 | A universal pretrained forecaster | Crutch | No | [Official](https://github.com/salesforceairesearch/uni2ts) |
| 3 | TimeXer | 1,042 | Embed outside variables apart from the main series | Crutch as a forecaster; the encoder idea is pure | Idea: encode own-book and outside features separately | [Official](https://github.com/thuml/timexer) |
| 4 | MOMENT | 1,037 | Open pretrained time-series models | Crutch | No | None listed |
| 5 | Foundation models for time series: tutorial and survey | 703 | Overview | n/a | Nothing new | None (survey) |
| 6 | S-Mamba (Is Mamba Effective for Time Series Forecasting?) | 598 | Mamba across variables | Crutch as a forecaster | Checks the Mamba arm | [Official](https://github.com/wzhwzhwzh0921/s-d-mamba) |
| 7 | Deep learning for time series: a survey | 564 | Overview | n/a | Nothing new | None (survey) |
| 8 | Pathformer | 554 | Multi-scale patches with adaptive routing | Crutch as a forecaster | Idea only | [Official](https://github.com/decisionintelligence/pathformer) |
| 9 | Are Language Models Actually Useful for Time Series Forecasting? | 551 | Removing the big LLM part doesn't hurt | n/a | Yes: ablate the largest component of every arm | None listed |
| 10 | TFB | 540 | A fair, fixed benchmarking pipeline | n/a | Yes: benchmark hygiene for arm comparisons | [Official](https://github.com/decisionintelligence/TFB) |

Next in line: Time-MoE (491).
