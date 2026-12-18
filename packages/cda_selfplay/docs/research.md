# L3 research and design on demand

Stage 0 specification, written 2026-12-18. There is no list of advanced concepts in advance (decision 24). When a probe shows that the core cannot fix a failure, L3 research answers that failure, starting from nothing. Every new piece of code follows P16: the owner approves first, then names the coding agent, Claude Code or Codex. The automated L3.1 loop stays locked (P10).

## 1. When research starts

Research starts only when both hold:

- the diagnostic table below names a failure;
- the core's own fixes for it have failed within the stage's budget.

| Failure (from [instruments.md](instruments.md)) | Core fixes tried first | Research question |
| --- | --- | --- |
| The market goes quiet or collapses into one pattern | More pressure to trade, wider trait spread, higher random share | How can a self-play market keep agents trading and keep roles apart? |
| Probe 1 fails | A longer window; per-agent tags on the tape | None: an input problem, fixed in the market |
| Probe 2 fails | None: the core has one network | How can a pure-RL network extract information the observation holds? |
| Probe 3 fails | L2.1 gate search, then L2.2 | How can the learner turn information it holds into better actions? |
| Learning stalls or decays after opponents change | L2.2 | How can a network keep learning while its opponents keep changing? |
| Agents with different traits behave alike | Wider trait spread | How can one shared network act differently per agent type, or should agents not share it? |
| Edge holds against training partners only | A larger snapshot pool; more exploiters | How can agents generalize to opponents and markets they never met? |
| Intent is not inferred | A longer window | How can an agent infer other traders' intent from the book and the tape? |
| L2.2 stops improving, by e-values | None | What outer loop could improve the agents further? |

## 2. The steps

| Step | What happens | Who |
| --- | --- | --- |
| 1. Ask | The failure, the probe readings and the research question, with a request to start | Claude asks; the owner approves |
| 2. Search | Research papers on the question: recent and well-cited work, with code where possible | Claude |
| 3. Candidates | Usually three to five, ranked. Each gives: the paper or idea; what it changes and at which level; the pure-RL check (P1); what must be built and whether it already exists in this repository; cost on the PC; the test that would show it works | Claude |
| 4. Design from scratch (optional) | When no paper fits, or the owner asks: a new element, its mechanism, why it should fix this failure, and a test of the mechanism itself | Claude, on the owner's ask |
| 5. Choose | One candidate, or none | The owner |
| 6. Specify | A short spec and the test it must pass, written before any code | Claude |
| 7. Build | Under P16: the owner approves, then names Claude Code or Codex | The owner chooses |
| 8. Try | One counted arm through L2.0 ([loops.md](loops.md)) | The loop |
| 9. Keep or drop | Kept only if it beats the core by the margin. A design from scratch also needs its mechanism test to pass, and an ablation after it wins | The loop, reported to the owner |

If a candidate already exists in this repository (gym-CDA's encoder registry, cda_jepa, the continual backprop extension), it needs no new code. Trying it is an L2 step.

## 3. Rules for every candidate

- **Off limits.** No candidate may touch the judge, the anchor, profit accounting, the ledger or the sealed split. cda_rsi's code guard (`cda_rsi/evolve/guard.py`, read) and the owner's review check every change.
- **Pure RL (P1).** No price predictor, no behaviour cloning, no pretraining on price data, and no planning with the simulator's internals. Offline pretraining on self-play logs stays off (decision 20).
- **Learned market models.** A candidate that learns a model of the market is scored only on real-simulator returns, and the model-exploitation alarm runs ([instruments.md](instruments.md) section 4).
- **Citations.** Only papers actually opened are cited, marked (read); anything else is marked (gk).
- **Size.** On the 8 GB GPU, networks stay small: about 1 to 3 layers of 64 to 256 units, or a 2-layer transformer with 4 heads (inferred).

## 4. The record each candidate keeps

Every candidate gets a file `docs/candidates/<date>-<short-name>.md`, written as it moves through the steps:

| Field | Content |
| --- | --- |
| Failure | The probe or census readings that triggered it, with the run they came from |
| Question | The research question asked |
| Sources | Papers opened (read) and ideas from general knowledge (gk) |
| Candidates considered | The ranked list and why the chosen one won |
| Spec | What changes, at which level, and the pass test, written before code |
| Built by | Claude Code or Codex, as the owner chose; the commit or PR |
| Ledger entry | The arm's id in the arms ledger |
| Result | The scored test, kept or dropped, and for a design from scratch, the mechanism test and the ablation |
