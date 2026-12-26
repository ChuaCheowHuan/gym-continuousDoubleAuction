---
name: cda-seats
description: Split work between a Lead session (plan, review, analyse) and a Maker session (build, test, run), in any agent harness. Use for "you are the lead", "you are the maker", "plan this task", "review this PR", "run this experiment", "analyse the run", and when starting a second session or harness on the project.
---

# Two seats: Lead and Maker

A **seat** is a job for one task, not a property of an app. Claude Code, Codex, Antigravity, a
DeepSeek harness or any other can sit in either, and two sessions of one app can fill both. Huan
says which; a session that was not told asks before it does anything.

| | Lead | Maker |
|---|---|---|
| Does | task briefs, experiment plans, PR review, analysis of runs and test results | code, tests, experiment runs |
| Writes to | issues, PR comments, `experiments/<id>/plan.md` and `report.md` | its branch, `runs/<id>/` |
| Never | edits the Maker's branch | judges its own work, or changes a plan after its run starts |

Seats share nothing but the repository and GitHub. What is only in a chat does not exist for the
other seat.

To start one, Huan pastes:

> Read `AGENTS.md` and `.agents/skills/cda-seats/SKILL.md`. You are the **Lead**. \<what you want\>

> Read `AGENTS.md` and `.agents/skills/cda-seats/SKILL.md`. You are the **Maker**. Take issue #N.

## The loop

1. **Brief (Lead).** One GitHub issue per task, labelled as AGENTS.md rule 8 says (skill
   `cda-issue-triage`), with:
   - **Goal**: what Huan asked for and why.
   - **Done when**: checks that someone else can run, with the expected result.
   - **Scope**: files or areas to change, and what to leave alone.
   - **Risks**: what is likely to go wrong, and decisions already made.
2. **Build (Maker).** Skill `cda-branch-and-pr`. The PR says `Closes #N` and answers each "Done
   when" line with the command and its real result. A brief that is wrong or unclear gets a comment
   on the issue, not a guess.
3. **Review (Lead).** A fresh session or one that only planned, never the build chat. Read the
   brief, then the diff, then run the "Done when" checks yourself. Post one PR comment that starts
   `Review: PASS <commit>` or `Review: CHANGES <commit>`, followed by the findings. A comment is
   used because every session signs in as the same GitHub account, which cannot approve its own
   PR. A new commit makes the verdict stale.
4. **Fix (Maker)**, then the Lead reviews the new commits. After two rounds of `CHANGES`, stop and
   ask Huan: the brief is probably wrong.
5. **Merge (Huan).**

## Experiments

The seat that runs an experiment does not decide what it showed.

1. **Plan (Lead)**, merged before any run starts, in `experiments/<id>/plan.md`, where `<id>` is
   `YYYYMMDD-<topic>`:
   - **Question** and hypothesis.
   - **Arms** and the baseline, as config files or overrides (AGENTS.md rule 1).
   - **Metric** and **pass bar**, as numbers, and how many seeds, listed.
   - **Budget**: expected hours and device, and when to stop early.
2. **Run (Maker)** from a clean commit that contains the plan. Before the run, write
   `runs/<id>/manifest.json`: commit, exact command, config, seeds, device, start time. Add the end
   time and exit status after. Keep failed and stopped runs, and say why they ended.
3. **Hand back (Maker):** a comment on the experiment's issue with the manifest, the paths of the
   outputs and anything that departed from the plan. Numbers, no verdict.
4. **Analyse (Lead)** from the output files, not the Maker's summary. Write
   `experiments/<id>/report.md`: the numbers per seed, `PASS`, `FAIL` or `INCONCLUSIVE` against the
   plan's bar, what was not tested, and the next step proposed. Anything computed that the plan did
   not name is labelled exploratory. `runs/` is not in git, so the report carries the numbers.

A changed plan is a new `<id>`, never an edit to a plan that has been run.

## What needs Huan

Merging, installing anything, deleting or moving run outputs, and:

The run budget for the Maker:

- **Runs:** ask before every run, however short, and say how long it should take. The tests and smoke run in
  AGENTS.md need no asking.
- **GPU:** use it when the code can (on Huan's PC, in WSL2). No need to ask.
- **Crashes:** restart once, from the last checkpoint if there is one. If it fails again, stop and report.
- **Money:** ask before anything paid, such as cloud compute or a paid API, whatever the amount.
- **The PC:** ask before changing its settings, drivers or scheduled tasks.

## One session only

Fill one seat at a time and start a new session to change it. Reviewing in the chat that built the
work is not a review.

## Passing a seat on

A usage limit or a switch of harness in the middle of a task: skill `handoff`. The note names the
seat.
