# 27. Agent skills

A skill is a written procedure that a coding agent loads when a task calls for it. Each `SKILL.md` is the full text; this page is the index. The rules every session follows are in [`AGENTS.md`](../AGENTS.md).

```mermaid
flowchart LR
    E["Create or edit in<br/>.agents/skills/name/"] --> S["python tools/sync_skills.py"]
    S --> C[".claude/skills/name/<br/>(a copy)"]
    C --> G["Commit both folders"]
```

A script that several skills use goes in `tools/`. Installing a skill from elsewhere needs Huan's approval first.

## Built

| Skill | Use it to |
| --- | --- |
| [`cda-doc-sync`](../.agents/skills/cda-doc-sync/SKILL.md) | check counts, widths, config keys, flags and links in the docs against the code |
| [`cda-verify-finding`](../.agents/skills/cda-verify-finding/SKILL.md) | reproduce a claimed defect before acting on it |
| [`cda-ledger-invariants`](../.agents/skills/cda-ledger-invariants/SKILL.md) | check money and book rules under seeded random play |
| [`cda-issue-triage`](../.agents/skills/cda-issue-triage/SKILL.md) | file, close, split and label issues, and write decision comments |
| [`cda-add-config-key`](../.agents/skills/cda-add-config-key/SKILL.md) | add a config key in every place it has to appear |
| [`cda-branch-and-pr`](../.agents/skills/cda-branch-and-pr/SKILL.md) | branch, commit and open a pull request by the rules |
| [`handoff`](../.agents/skills/handoff/SKILL.md) | pass unfinished work to another session or app |
| [`cda-seats`](../.agents/skills/cda-seats/SKILL.md) | work in the Lead or Maker seat, and run experiments |

## Proposed, not built

| Skill | When it would be worth it |
| --- | --- |
| `cda-refactor-scout` | before a large change to a module: measure it and file one issue per change |
| `cda-encoder-compare` | when there is more than one network design to compare ([23](23_probe_harness.md)) |
