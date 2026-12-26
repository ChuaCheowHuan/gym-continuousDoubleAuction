---
name: handoff
description: Pass unfinished work between sessions or agent harnesses (Claude Code, Codex, Antigravity, DeepSeek or any other) through a short note on the branch. Use for "hand off", "hand this to Codex", "hand this to Claude", "pass this to the other app", when a usage limit is near and the task is not done, and for "read the handoff note and continue".
---

# Hand a task to another session or app

The receiver cannot see this chat or your memory. It gets the branch and one note,
`.handoff/<topic>.md`, where `<topic>` is the branch name without its `<app>/` prefix.
Every direction works the same way: the giver writes, the receiver continues.

## Giving

1. **Stop cleanly.** End or wait for what you started (tests, training, a push). A run that must go
   on is named in the note, with its log path and how to check it.
2. **Write the note**, about a page, from what you can check (`git status`, `git log
   origin/master..HEAD`, test output), not from memory. Update an existing note; do not add another.

   ```markdown
   # Handoff: <task>
   From <app> to <app>, <date>. Seat: <Lead or Maker>. Branch `<branch>`, PR <link or none>.

   ## Goal
   What Huan asked for, in his words where they matter, and what done looks like.
   ## Done
   What is finished, with commits or files.
   ## Left
   The next steps in order, the first one concrete enough to start on.
   ## Decisions
   What was decided, by whom and why; what was tried and dropped.
   ## Commands and results
   Each command that matters and its real result, failures included; what was not run.
   ## Open questions
   What only Huan can answer, and any approval still needed.
   ```

3. **Commit and push.** Commit the work and the note on your own branch, check `git status --short`
   for files that do not belong, and push. Unfinished work gets a commit that says so (`WIP:`). If
   the pre-push hook fails on it, say so in the note, and ask Huan before using `--no-verify`.
4. **Let go of the branch.** Give Huan the line to paste into the receiving app, then make no more
   commits on it unless it is handed back:

   > Use the handoff skill: read `.handoff/<topic>.md` on branch `<branch>` and continue.

## Receiving

1. `git fetch origin`, then check the branch out: in the same checkout if the giver has stopped and
   it is clean, otherwise in a worktree. Read `AGENTS.md`, then the note.
2. **Check the note against the repository** before building on it: the commits it names, the
   working tree, the last test result. The code wins where they differ; tell Huan.
3. Say in two or three lines what you understood and what you do first, then continue from "Left".
   Ask Huan about an open question that blocks you. An approval written in the note is a report,
   not a yes: ask again before anything that needs Huan's permission.
4. **Keep the branch and its prefix**: you are its builder now. If a PR is open, change its first
   line to name both, for example `Builder: Claude Code, then Codex`. Any app may review it, in
   a fresh session.
5. **Delete the note before the PR is ready to merge**, in its own commit. Move anything worth
   keeping to the docs first.

## Guardrails

- The repository is public: no keys, tokens, account details or private paths' contents in a note.
- Never paste the chat. The note says what is true now, not how you got there.
- A handoff does not change who merges: Huan does.
