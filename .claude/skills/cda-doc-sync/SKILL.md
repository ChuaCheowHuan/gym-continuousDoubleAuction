---
name: cda-doc-sync
description: Bring README.md and docs/*.md back in line with the code after a change to tests, the observation or action layout, reward terms, config keys, CLI flags or the file tree, or when asked to "update the docs". Computes the facts from the code, lists every doc line that disagrees, then fixes the current-tense ones.
---

# Keep the docs saying what the code does

The docs carry many numbers (test counts, observation widths, head counts, config keys, flags).
They drift. Work from the code, not from the docs.

## Steps

1. **Compute the facts** (about two minutes, it collects the whole suite):
   `python .agents/skills/cda-doc-sync/scripts/facts.py . "${TMPDIR:-/tmp}/facts.json"`
   It writes test totals and per-file counts, the observation width in `grid` and `levels` mode,
   the private-block fields, the action heads, `REWARD_TERMS`, the encoders, every config file, each
   entry point's flags and the file tree.
2. **List disagreements:**
   `python .agents/skills/cda-doc-sync/scripts/claims.py . "${TMPDIR:-/tmp}/facts.json"`
   Output is `category  file:line  claimed -> actual  | line`. `16_verification_log.md`,
   `17_changelog.md`, `27_agent_skills.md` and `29_fixed_issues.md` are skipped on purpose. Besides the number
   categories it checks the per-file inventory of the repository checks in `docs/10` and of the
   deprecated reference package in `deprecated/docs/10_testing.md` (a wrong count, a stale row, a
   test file with no row), the code size in `docs/14`, and that every config key and CLI flag is
   mentioned in `docs/` or `deprecated/docs/` (`config key`, `cli flag`: a key or flag nothing
   documents). The JAX suite's table in `docs/10` (rows `test/test_x.py`) is not scanned: count it
   with `python -m pytest gym_continuousDoubleAuction_jax/test --collect-only -q`.
3. **Triage every hit.** Current tense is corrected. Historical ("193 to 216 with the own-book
   block", "was 168 floats") is left alone. A measured figure that reads as current gets the
   current value added beside it. A hit may be a number that only sits near a noun; ignore those.
4. **Recompute the dependent figures** that the scanner still cannot see: the coverage mindmap and
   the total rows of the file inventories in `docs/10_testing.md` and
   `deprecated/docs/10_testing.md`, the only places test totals are stated. Take them from `facts.json`. (The inventory rows and the code size are checked in step 2; `facts.code` counts
   `git ls-files '*.py'`.)
5. **Check links:** `python tools/check_links.py`. It must print `TOTAL 0`. Re-run it after any
   heading edit: renaming a heading breaks anchors in other files.
6. **Render any changed Mermaid block** with `@mermaid-js/mermaid-cli` before committing.
7. **Record the pass** as a new section in `docs/17_changelog.md`. Never edit an old section, and
   never edit `docs/16` to match the code: both are history.

## Guardrails

- A "1,000-unit drawdown" is not a test count. The scanner has a minimum size per category; extend
  it rather than reading past noise.
- Counts move together. A new test file changes the unit total, the suite total, the line count in
  doc 14 and the inventory in doc 10 (or, for the reference package, `deprecated/docs/10`).
- Commit docs separately from code (atomic commits), after the code and tests.
- `test_docs_coverage.py` already fails when a config key or CLI flag is documented
  nowhere, and `test_links.py` runs the link check, so steps 2 and 5 are partly in CI. The
  number categories are not; run the scripts.
