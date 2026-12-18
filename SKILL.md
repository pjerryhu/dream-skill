---
name: dream
description: Use when the user runs /dream, or asks Claude to dream, to sleep on it, to reflect on recent sessions, or to consolidate what it learned — "do a dream pass", "what did you learn from our last sessions", "check your memory against the transcripts", "做个梦", "整理一下记忆", "复盘最近的对话". Replays this project's Claude Code transcripts since the last dream, checks each memory note against them, writes the notes that are missing, and keeps MEMORY.md small. Not for a tidy-up of the memory files with no transcripts (use consolidate-memory), and not in the middle of a task.
argument-hint: "[what memory is for] [since YYYY-MM-DD | all]"
---

# Dream

A dream is a pass over memory between tasks. Claude replays the transcripts of recent sessions, corrects the notes that are wrong, writes the notes that are missing, and moves each fact to the layer where it belongs.

The method comes from Anthropic's post [The components of agent memory](https://www.anthropic.com/research/components-of-agent-memory) (2026-11-06). The reason for a dream: a note written during a task holds only what Claude thought was important at that moment. The note can be wrong, and a later session trusts it. The transcript is the ground truth.

## The four layers

| Layer in the post | Here | Read when |
|---|---|---|
| Transcripts | `~/.claude/projects/<project>/*.jsonl`, also the worktree folders | Searched in a dream. Never changed |
| Memory notes | `memory/*.md`, one fact per file | Recalled when the description fits |
| Representations | A topic page: one note that maps the notes on one subject with `[[links]]` | Reached from the index |
| Injected context | `memory/MEMORY.md` (the index) and `CLAUDE.md` | Loaded in every session |

A dream moves knowledge between layers. A stable fact that many sessions need moves up. Detail moves down, and a link stays behind. The top layer stays small.

## The helper

```bash
python3 ~/.claude/skills/dream/scripts/dream.py status
```

The helper is `scripts/dream.py` in the folder of this skill. The commands here use `~/.claude/skills/dream`. If the skill is in a different folder, use that folder. It needs Python 3.7 or later and no packages.

| Command | Gives |
|---|---|
| `status` | The folders, the date of the last dream, the number of new sessions |
| `list [--since YYYY-MM-DD\|all]` | One line per session: date, id, user turns, tool errors, title |
| `show <id> [--user-only] [--full]` | One session as readable text |
| `search <regex> [--tools]` | Lines in all transcripts that match, with date and session id |
| `backup` | A copy of the memory folder in `~/.claude/dream/<project>/backups/` |
| `check` | Errors in the index, the frontmatter, the links and the size |
| `log` | Adds the entry on stdin to `~/.claude/dream/<project>/dream-log.md` |

The memory folder is the folder that your system prompt names. If `status` prints a different folder, pass `--memory <folder>`. If the session has no memory folder, stop and tell the user. For a different project, pass `--project <folder>`.

## Steps

### 1. Set the goal

Write one sentence that says what memory is for in this project. Take it from the argument. If there is no argument, take it from `CLAUDE.md`, the README and the last dream log entry. Example: "The next session knows the preferences of the user and the facts that the user must not have to repeat."

All later steps use this sentence to decide what is important. Do not replace it with a fixed rule such as "record only failures".

### 2. Look, then back up

1. Run `status`. Read the last two entries of the dream log, and apply their "Lessons for the next dream".
2. Run `backup`. The memory folder is not in git, so the backup is the only way back.
3. Read `MEMORY.md` and all notes. If there are more than 40 notes, read the index and the descriptions first.

### 3. Replay the sessions

1. Run `list`. Skip the session that you are in. Skip a "Side chat" when its parent session is in the list.
2. For each session, run `show <id> --user-only`. The words of the user are the best signal. Look for these:
   - A correction: "no", "I said", "not like that", "不对", "不是这样".
   - A request that the user makes a second time.
   - A stated preference, a decision, or a fact about the user or the project.
3. For a session with a correction or with tool errors, run `show <id>` and read what Claude did before it. Send long output to a file in the scratchpad and read it in parts.
4. Write each candidate as one line: the fact, the session id, the date, and the exact words of the user.
5. A candidate that appears in two or more sessions is a pattern. Mark it.

With more than six sessions, give batches to Explore subagents. Each subagent returns candidates in the format of line 4. A subagent does not write to memory. Only you write, one note at a time.

### 4. Check the old notes against their sources

For each note, find its source. The frontmatter can hold `originSessionId`. If it does not, `search` for a number or a name from the note. For a file, a command or a URL, check that it exists now.

| Result | Action |
|---|---|
| The source agrees | Add or update the line `Verified: <today>, session <id> (<session date>)` |
| The source disagrees | Rewrite the note from the source. Add the `Verified` line |
| A later session changed the fact | The later session wins. Rewrite the note |
| No source found | Add `Unverified: <today>, no source found`. Keep the note only if it is still plausible |
| The fact has expired, or a different note says the same thing | Delete the note, or merge it in step 6 |

Check the notes about things that change (status, prices, versions, people) in every dream. Check a stable preference only when a new session touches it.

### 5. Write the new notes

Each note is a prediction that a future session will need it. Before you write a note, complete this sentence: "In a future session, Claude will do ___ differently because of this note." If you cannot complete it, do not write the note.

1. A candidate must also be durable, and must not be in the repo, the git history or `CLAUDE.md`.
2. Update a note that exists before you make a new one.
3. Copy figures, names and terms word for word from the transcript. Do not round and do not paraphrase them.
4. Add the `Verified` line with the source session.
5. Use the frontmatter and the index format from your system prompt. Its memory rules stay in force: for example, no secrets and no connector output in a note.

One to three new notes for each dream is normal. Zero is a good result when the sessions held nothing durable.

### 6. Reorganize

1. Merge two notes that say the same thing. Keep one name. Repoint each `[[link]]` and the index line to it.
2. When five or more notes are about one subject, write a topic page: one line and one `[[link]]` for each note.
3. Keep each index line short: a title and a hook. When the index gets near 200 lines, replace the lines of a subject with the line of its topic page.
4. Put the notes that sessions need most at the top of the index.

### 7. Reflect

Look at the failures in the replay: a tool error that repeats, a correction that the user gave twice, a skill that started at the wrong time.

1. For each failure seen in two or more sessions, propose one change: a line in `CLAUDE.md`, an edit to a skill, or a setting.
2. Put the proposals in the report. Do not edit `CLAUDE.md` or a skill during a dream. A line there loads in every session, so the user decides.
3. Look at the last dream too. If one of its notes was wrong or was never used, write the lesson in the log.

### 8. Check the build

Run `check`. Correct each ERROR and each WARNING, then run it again. A NOTE is information only.

Then compare sizes. If this dream added more than ten notes, or the memory folder grew faster than the sessions it summarizes, you recorded too much. Remove the notes that fail the sentence of step 5.

### 9. Log and report

```bash
python3 ~/.claude/skills/dream/scripts/dream.py log <<'EOF'
Goal: <the sentence of step 1>
Sessions replayed: <count>, <first date> to <last date>
Added: <note> — <source session>
Changed: <note> — <what was wrong>
Deleted: <note> — <reason>
Proposals: <one line each>
Lessons for the next dream: <one line each>
EOF
```

Then tell the user, in a few lines: the number of sessions replayed, each note added, changed or deleted with its reason, the proposals of step 7, and the backup folder.

## Why these rules

| Rule | What the post found |
|---|---|
| Write few notes | One model wrote 413 files in 225 folders. The notes went out of date all the time, and it earned one badge in the game. A later model wrote nine files in two folders and earned four |
| Do not record what Claude can read | The first model stored facts that it could read off the screen on every turn. Notes on strategy and tested rules exist only if Claude writes them. Here, "the screen" is the repo and the git history |
| Check each note against the transcript | A wrong "done" note about a place sent an agent backward. The same run passed after a dream corrected the note |
| One writer, one page per subject, exact words | Parallel agents that wrote one shared file kept 41 of 57 facts. One page per subject with word-for-word terms kept 57 of 57 |
| A goal, not a fixed rule | The rule "record only failures" cut the gain from memory, most of all on the strongest models |
| Memory smaller than its source | One wiki grew larger than the files it described, so it summarized nothing |
| A small top layer | A wrong line in injected context goes into every session. Long instruction files get followed less |

## When to run

1. After a week with many sessions, or when `status` shows five or more new sessions.
2. Before a long task in a project that Claude has not touched for some time.
3. Not during a task. Writing memory takes attention from the task, and the result of a dream is for the next session.
