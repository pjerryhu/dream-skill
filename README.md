# /dream — check Claude's memory against what really happened

A [Claude Code skill](https://code.claude.com/docs/en/skills) that cleans Claude's memory between tasks. Claude replays your recent sessions, checks each memory note against the transcript, corrects the wrong notes, writes the missing ones, and keeps the memory index small.

The method comes from Anthropic's post [The components of agent memory](https://www.anthropic.com/research/components-of-agent-memory). Claude writes a memory note in the middle of a task, when it cannot yet know what will matter. The note can be wrong, and every later session trusts it. The transcript is the ground truth. A dream checks the note against it.

Run:

```
/dream
/dream since 2026-12-01
/dream memory is for my code style and the facts of this project
```

Claude then does these steps:

1. Writes one sentence that says what memory is for in this project.
2. Backs up the memory folder.
3. Replays the sessions since the last dream. It reads your words first, to find corrections and requests that you made twice.
4. Checks each old note against its source session. It marks the note `Verified` or `Unverified`, and rewrites a note that the source contradicts.
5. Writes a new note only if the note will change what a future session does.
6. Merges duplicate notes and keeps `MEMORY.md` short.
7. Proposes a line for `CLAUDE.md` or a change to a skill for each failure that repeats. It does not make the change itself.
8. Logs the dream. The next dream starts from that date.

## Install

Clone into your Claude Code skills folder:

```bash
git clone https://github.com/pjerryhu/dream-skill ~/.claude/skills/dream
```

`/dream` is then available in your next Claude Code session. To install for one project only, clone into `.claude/skills/dream` in that project. The skill finds its helper in its own folder.

## Requirements

- Claude Code with auto memory on. The skill works on the memory folder that Claude Code gives the session, usually `~/.claude/projects/<project>/memory/`.
- Python 3.7 or later. The helper uses only the standard library.
- Transcripts on this computer. The helper reads `~/.claude/projects/`, including the transcripts of git worktrees of the same project. It does not read chats on claude.ai.

## What it changes

| It reads | It writes | It never changes |
|---|---|---|
| Transcripts, memory notes, `CLAUDE.md`, the README | Memory notes and `MEMORY.md` | Transcripts |
| | A backup of the memory folder, in `~/.claude/dream/<project>/backups/` | `CLAUDE.md` and skills (it only proposes) |
| | The dream log, in `~/.claude/dream/<project>/dream-log.md` | |

The memory folder is not in git, so the backup is the way back. To restore a note, copy it from the backup folder into the memory folder.

## The helper

Claude runs `scripts/dream.py`. You can run it too:

| Command | Gives |
|---|---|
| `status` | The folders, the date of the last dream, the number of new sessions |
| `list [--since YYYY-MM-DD\|all]` | One line per session: date, id, user turns, tool errors, title |
| `show <id> [--user-only] [--full]` | One session as readable text |
| `search <regex> [--tools]` | The lines in all transcripts that match |
| `backup` | A copy of the memory folder |
| `check` | Errors in the index, the frontmatter, the links and the size |
| `log` | Adds the entry on stdin to the dream log |

For a different project, pass `--project <folder>`. For a different memory folder, pass `--memory <folder>`.

## When to run it

- After a week with many sessions, or when `status` shows five or more new sessions.
- Before a long task in a project that you have not touched for some time.
- Not in the middle of a task. A dream takes attention from the task, and its result is for the next session.

## License

MIT. See [LICENSE](LICENSE).
