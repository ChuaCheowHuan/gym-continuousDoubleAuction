---
name: cda-verify-finding
description: Before fixing or filing any claimed bug (from a review, a linter, a bot comment, or your own reading), reproduce it on the current source, check the scenario is reachable, and classify it. Use for "review this PR", "is this a real bug", and every item a code review reports.
---

# Verify a finding before it costs anything

In the last full review about 64 raw findings reduced to 24 confirmed ones. The rest were false
positives, unreachable, or already tracked. Never rest a fix or an issue on an unverified claim.

## Steps

1. **Restate the claim as a falsifiable scenario with concrete numbers** (prices, sizes, cash,
   which agent acts when).
2. **Reproduce it on the current source** in a scratch script outside the repo (the session
   scratchpad). Keep the raw output.
3. **Run the inverse** (a case that should pass). A repro that cannot distinguish the two is not
   a repro. Example of a bad one: a second bid at the same price *replaces* the first, so it
   shows nothing; use different prices.
4. **Check the scenario is reachable.** Can the env, the config or the trainer produce that state?
   Each of these rules out a class of reviewer scenarios: one action per trader per step;
   self-match prevention runs first; the agents share one action-space object; the mark price
   is shared.
5. **Check the measure as well as the code.** A stress test that counts `cash + cash_on_hold < 0`
   also counts traders who are legitimately under water; scope it before trusting it.
6. **Classify:** confirmed, false positive, unreachable, real but already tracked, or cannot
   reproduce.
   - Search first: `docs/15_findings_and_recommendations.md` (open), `docs/29_fixed_issues.md`
     (fixed, a regression of one is a new finding) and the open issues
     (`search_issues` with the repo and a keyword).
   - Already tracked: add a comment to the existing issue, do not file a duplicate.
   - Cannot reproduce: file with the `question` label and say so.
7. **Confirmed:** if the task is to fix it, write the failing test first and prove it fails on the
   previous source (`git stash push -m <tag> -- gym_continuousDoubleAuction_jax/envs`, run, then
   `git stash apply` that entry and drop it: the stash stack is shared between worktrees).
   If the task is a review ("do not fix new issues"), file it instead.

## Filing a confirmed finding

Labels, type, body layout and the `agent` / `req_human` split are in skill `cda-issue-triage`; follow
it rather than a copy here.

## Guardrails

- Report false positives to the user, with the reason; do not drop them silently.
- Do not edit `docs/16` or `docs/17` history to record a dropped finding. New facts get a new section.
