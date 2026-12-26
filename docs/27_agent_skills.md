# 27. Agent skills

A skill is a written procedure a coding agent loads when a task calls for it. This page is the index;
each `SKILL.md` is the one description of its procedure. [`AGENTS.md`](../AGENTS.md) holds the rules
every session loads.

**Where they live.** Create and edit a skill only in `.agents/skills/<name>/`, with its scripts in
`scripts/` beside it, then run `python tools/sync_skills.py`, which copies it to `.claude/skills/`.
A script that several skills run goes in `tools/`. Installing a skill from elsewhere needs Huan's
approval first.

## Built

### `cda-doc-sync`

Counts, widths, keys, flags and links in the docs against the code. **Built:** [`SKILL.md`](../.agents/skills/cda-doc-sync/SKILL.md).

### `cda-verify-finding`

Reproduce a claimed defect before acting on it. **Built:** [`SKILL.md`](../.agents/skills/cda-verify-finding/SKILL.md).

### `cda-ledger-invariants`

Seeded random play checking the ledger and book invariants. **Built:** [`SKILL.md`](../.agents/skills/cda-ledger-invariants/SKILL.md).

### `cda-issue-triage`

File, close, split and label issues; decision comments. **Built:** [`SKILL.md`](../.agents/skills/cda-issue-triage/SKILL.md).

### `cda-add-config-key`

Every place a new config key has to appear. **Built:** [`SKILL.md`](../.agents/skills/cda-add-config-key/SKILL.md).

### `cda-branch-and-pr`

Branch, commit and pull request rules. **Built:** [`SKILL.md`](../.agents/skills/cda-branch-and-pr/SKILL.md).

### `handoff`

Pass unfinished work to another session or app. **Built:** [`SKILL.md`](../.agents/skills/handoff/SKILL.md).

### `cda-seats`

The Lead and Maker seats and the experiment protocol. **Built:** [`SKILL.md`](../.agents/skills/cda-seats/SKILL.md).

## Proposed, not built

| Skill | When it would be worth building |
|---|---|
| `cda-refactor-scout` | Before a large change to a module: measure function length, nesting and a step profile, file one `refactor` issue per cohesive change, change nothing |
| `cda-encoder-compare` | Research has more than one encoder to compare again ([23](23_probe_harness.md)); it must say how many seeds and what the result does not show |

The original proposal, with the evidence for each, is in git history before 2026-12-26.
