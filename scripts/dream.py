#!/usr/bin/env python3
"""Helper for the dream skill: read Claude Code transcripts and check a memory folder.

Commands:
  status            where things are, the date of the last dream, how much is new
  list              sessions of this project since the last dream
  show <id>         one session as readable text (--user-only, --full)
  search <regex>    find words in the transcripts, to check a note against its source
  backup            copy the memory folder before a dream changes it
  check             index, frontmatter, link and size checks on the memory folder
  log               add an entry (from stdin) to the dream log

Reads:
  ~/.claude/projects/<project>/*.jsonl                         sessions in the main checkout
  ~/.claude/projects/<project>--claude-worktrees-*/*.jsonl     sessions in worktrees
  ~/.claude/projects/<project>/memory/                         memory notes and MEMORY.md

Writes (only `backup` and `log`):
  ~/.claude/dream/<project name>/backups/<date_time>/          a copy of the memory folder
  ~/.claude/dream/<project name>/dream-log.md                  one entry per dream

It never changes a transcript or a memory note.
"""
import argparse
import collections
import datetime as dt
import glob
import json
import os
import re
import shutil
import sys

HOME = os.path.expanduser("~")
PROJECTS = os.path.join(HOME, ".claude/projects")
DEFAULT_DAYS = 14          # how far back to look when there is no dream log yet
INDEX_MAX_LINES = 200      # Claude Code loads only the start of MEMORY.md
INDEX_MAX_BYTES = 25_000
TEXT_MAX, TOOL_MAX, RESULT_MAX, ERROR_MAX = 1500, 160, 240, 600

REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
INDEX_LINK = re.compile(r"\]\(([^)#]+\.md)\)")
WIKI_LINK = re.compile(r"\[\[([^\]|#]+)")


# ---------- where things are ----------

class Places:
    def __init__(self, args):
        root = os.path.abspath(args.project or os.getcwd())
        self.root = re.split(r"/\.claude/worktrees/", root)[0].rstrip("/")
        slug = re.sub(r"[^A-Za-z0-9]", "-", self.root)
        self.session_dirs = sorted(
            d for d in [os.path.join(PROJECTS, slug)] + glob.glob(os.path.join(PROJECTS, slug + "--claude-worktrees-*"))
            if os.path.isdir(d)
        )
        self.memory = os.path.abspath(args.memory) if args.memory else os.path.join(PROJECTS, slug, "memory")
        name = os.path.basename(self.root) or "home"
        self.state = os.path.abspath(args.state) if args.state else os.path.join(HOME, ".claude/dream", name)
        self.log = os.path.join(self.state, "dream-log.md")

    def last_dream(self):
        if not os.path.exists(self.log):
            return None
        dates = re.findall(r"^## (\d{4}-\d{2}-\d{2})", open(self.log, encoding="utf-8").read(), re.M)
        return dt.date.fromisoformat(dates[-1]) if dates else None

    def since(self, arg):
        """--since all | YYYY-MM-DD | (nothing: the last dream, else 14 days ago)."""
        if arg == "all":
            return None
        if arg:
            return dt.date.fromisoformat(arg)
        return self.last_dream() or dt.date.today() - dt.timedelta(days=DEFAULT_DAYS)

    def session_files(self):
        return [f for d in self.session_dirs for f in glob.glob(os.path.join(d, "*.jsonl"))]


# ---------- transcripts ----------

Event = collections.namedtuple("Event", "when role kind text error")


def local_time(stamp):
    try:
        return dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone()
    except (AttributeError, ValueError):
        return None


def clean(text):
    return REMINDER.sub("", text or "").strip()


def result_text(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
    return ""


def tool_line(block):
    data = block.get("input") or {}
    detail = data.get("command") or data.get("file_path") or data.get("prompt") or json.dumps(data, ensure_ascii=False)
    return "%s: %s" % (block.get("name", "tool"), " ".join(str(detail).split()))


def read_session(path):
    """Return (title, branch, events) for one transcript file."""
    title, branch, events = None, None, []
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            kind = row.get("type")
            if kind == "custom-title":
                title = row.get("customTitle") or title
                continue
            if kind not in ("user", "assistant") or row.get("isSidechain") or row.get("isMeta"):
                continue
            branch = row.get("gitBranch") or branch
            when = local_time(row.get("timestamp"))
            content = (row.get("message") or {}).get("content")
            role = "USER" if kind == "user" else "CLAUDE"
            if isinstance(content, str):
                content = [{"type": "text", "text": content}]
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    text = clean(block.get("text"))
                    if text:
                        events.append(Event(when, role, "text", text, False))
                elif block.get("type") == "tool_use":
                    events.append(Event(when, role, "tool", tool_line(block), False))
                elif block.get("type") == "tool_result":
                    text = clean(result_text(block.get("content")))
                    events.append(Event(when, role, "result", text, bool(block.get("is_error"))))
    if not title:
        first = next((e.text for e in events if e.role == "USER" and e.kind == "text"), "")
        title = " ".join(first.split())[:70]
    return title, branch, events


def last_day(path, events):
    stamps = [e.when for e in events if e.when]
    return stamps[-1].date() if stamps else dt.date.fromtimestamp(os.path.getmtime(path))


def sessions_since(places, since):
    """Yield (day, path, title, branch, events), oldest first. The file time is a cheap first filter."""
    found = []
    for path in places.session_files():
        if since and dt.date.fromtimestamp(os.path.getmtime(path)) < since:
            continue
        title, branch, events = read_session(path)
        day = last_day(path, events)
        if events and (not since or day >= since):
            found.append((day, path, title, branch, events))
    return sorted(found, key=lambda item: (item[0], item[1]))


def session_id(path):
    return os.path.basename(path)[:-len(".jsonl")]


def cut(text, limit):
    if limit is None or len(text) <= limit:
        return text
    return text[:limit] + " … [%d more characters]" % (len(text) - limit)


# ---------- commands ----------

def cmd_status(places, args):
    last = places.last_dream()
    since = places.since(None)
    new = sessions_since(places, since)
    notes = [f for f in glob.glob(os.path.join(places.memory, "*.md")) if os.path.basename(f) != "MEMORY.md"]
    index = os.path.join(places.memory, "MEMORY.md")
    index_lines = len(open(index, encoding="utf-8").read().splitlines()) if os.path.exists(index) else 0
    print("Project:        %s" % places.root)
    print("Memory folder:  %s (%d notes, index %d lines)%s" % (
        places.memory, len(notes), index_lines, "" if os.path.isdir(places.memory) else "  [does not exist yet]"))
    print("Transcripts:    %d folders, %d sessions in all" % (len(places.session_dirs), len(places.session_files())))
    print("Last dream:     %s" % (last or "never (looking back %d days)" % DEFAULT_DAYS))
    print("New sessions:   %d since %s" % (len(new), since))
    print("Dream log:      %s" % places.log)
    print("Backups:        %s" % os.path.join(places.state, "backups"))


def cmd_list(places, args):
    since = places.since(args.since)
    rows = sessions_since(places, since)
    print("Sessions %s: %d" % ("since %s" % since if since else "of all time", len(rows)))
    for day, path, title, branch, events in rows:
        turns = sum(1 for e in events if e.role == "USER" and e.kind == "text")
        errors = sum(1 for e in events if e.error)
        print("%s  %s  %3d user turns  %3d tool errors  %5d KB  %s  [%s]" % (
            day, session_id(path)[:8], turns, errors, os.path.getsize(path) // 1024, title, branch or "no branch"))


def cmd_show(places, args):
    matches = [f for f in places.session_files() if session_id(f).startswith(args.id)]
    if len(matches) != 1:
        sys.exit("%d sessions start with %r. Use `list` to find the id." % (len(matches), args.id))
    title, branch, events = read_session(matches[0])
    print("# %s\nSession %s, branch %s, %s\n" % (title, session_id(matches[0]), branch, last_day(matches[0], events)))
    text_max = None if args.full else TEXT_MAX
    for e in events:
        stamp = e.when.strftime("%m-%d %H:%M") if e.when else "--"
        if e.kind == "text":
            if args.user_only and e.role != "USER":
                continue
            print("[%s] %s: %s\n" % (stamp, e.role, cut(e.text, text_max)))
        elif args.user_only:
            continue
        elif e.kind == "tool":
            print("[%s]   tool %s" % (stamp, cut(e.text, TOOL_MAX)))
        elif e.error:
            print("[%s]   ERROR %s" % (stamp, cut(" ".join(e.text.split()), ERROR_MAX)))
        elif e.text:
            print("[%s]   result %s" % (stamp, cut(" ".join(e.text.split()), RESULT_MAX)))


def cmd_search(places, args):
    pattern = re.compile(args.regex, re.I)
    kinds = ("text", "tool", "result") if args.tools else ("text",)
    hits = 0
    for day, path, title, branch, events in sessions_since(places, places.since(args.since or "all")):
        for e in events:
            if e.kind not in kinds:
                continue
            for m in pattern.finditer(e.text):
                start, end = max(0, m.start() - 120), min(len(e.text), m.end() + 120)
                label = e.role if e.kind == "text" else e.kind
                print("%s  %s  %s: …%s…" % (day, session_id(path)[:8], label, " ".join(e.text[start:end].split())))
                hits += 1
                if hits >= args.max:
                    print("Stopped at %d hits. Narrow the regex or raise --max." % hits)
                    return
                break  # one hit per message is enough
    print("%d hits" % hits)


def cmd_backup(places, args):
    if not os.path.isdir(places.memory):
        print("No memory folder at %s. Nothing to back up." % places.memory)
        return
    dest = os.path.join(places.state, "backups", dt.datetime.now().strftime("%Y-%m-%d_%H%M%S"))
    shutil.copytree(places.memory, dest)
    print("Backup: %s (%d files)" % (dest, len(os.listdir(dest))))
    print("To restore one note, copy it back into %s" % places.memory)


def front_matter(text):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    return text[3:end] if end > 0 else None


def cmd_check(places, args):
    errors, warnings, notes_out = [], [], []
    index_path = os.path.join(places.memory, "MEMORY.md")
    files = sorted(f for f in glob.glob(os.path.join(places.memory, "*.md")) if os.path.basename(f) != "MEMORY.md")
    index = open(index_path, encoding="utf-8").read() if os.path.exists(index_path) else ""
    if files and not index:
        errors.append("MEMORY.md is missing or empty, but the folder has %d notes" % len(files))
    indexed = set(INDEX_LINK.findall(index))
    lines = index.splitlines()
    if len(lines) > INDEX_MAX_LINES or len(index.encode("utf-8")) > INDEX_MAX_BYTES:
        warnings.append("MEMORY.md has %d lines, %d bytes. Claude Code loads only the first %d lines or %d KB" % (
            len(lines), len(index.encode("utf-8")), INDEX_MAX_LINES, INDEX_MAX_BYTES // 1000))
    for number, line in enumerate(lines, 1):
        if len(line) > 200:
            warnings.append("MEMORY.md line %d has %d characters. Keep one short line per note" % (number, len(line)))

    names, links, total = {}, {}, 0
    for path in files:
        base = os.path.basename(path)
        text = open(path, encoding="utf-8").read()
        total += len(text.encode("utf-8"))
        head = front_matter(text)
        if head is None:
            errors.append("%s has no frontmatter" % base)
            head = ""
        name = re.search(r"^name:\s*(.+)$", head, re.M)
        if not name:
            errors.append("%s has no name" % base)
        elif name.group(1).strip() in names:
            errors.append("%s and %s have the same name: %s" % (base, names[name.group(1).strip()], name.group(1).strip()))
        else:
            names[name.group(1).strip()] = base
        if not re.search(r"^description:\s*\S", head, re.M):
            errors.append("%s has no description" % base)
        if not re.search(r"^\s*type:\s*(user|feedback|project|reference)\s*$", head, re.M):
            errors.append("%s has no valid type (user, feedback, project or reference)" % base)
        if not re.search(r"^\**(Verified|Unverified)\b", text, re.M):
            notes_out.append("%s has no Verified or Unverified line" % base)
        links[base] = set(link.strip() for link in WIKI_LINK.findall(text))
    for target in sorted(indexed):
        if not os.path.exists(os.path.join(places.memory, target)):
            errors.append("MEMORY.md points to %s, which does not exist" % target)
    for base, targets in sorted(links.items()):
        for target in sorted(targets - set(names)):
            notes_out.append("%s links to [[%s]], which is not written yet" % (base, target))
    # A note must be in the index, or be linked from a note that Claude can reach from the index.
    reached, queue = set(), [base for base in links if base in indexed]
    while queue:
        base = queue.pop()
        if base not in reached:
            reached.add(base)
            queue.extend(names[target] for target in links[base] if target in names)
    for base in sorted(set(links) - reached):
        errors.append("%s is not in MEMORY.md and no indexed note links to it" % base)
    by_link = sorted(reached - indexed)
    if by_link:
        notes_out.append("%d notes are reached only through links: %s" % (len(by_link), ", ".join(by_link)))

    print("Memory folder: %s" % places.memory)
    print("%d notes, %d bytes of notes, index %d lines" % (len(files), total, len(lines)))
    for label, items in (("ERROR", errors), ("WARNING", warnings), ("NOTE", notes_out)):
        for item in items:
            print("%-8s %s" % (label, item))
    if not errors and not warnings:
        print("No errors or warnings.")
    sys.exit(1 if errors else 0)


def cmd_log(places, args):
    entry = sys.stdin.read().strip()
    if not entry:
        sys.exit("Give the log entry on stdin.")
    os.makedirs(places.state, exist_ok=True)
    new = not os.path.exists(places.log)
    with open(places.log, "a", encoding="utf-8") as log:
        if new:
            log.write("# Dream log: %s\n\nOne entry per dream. `dream.py` reads the last date here.\n" % places.root)
        log.write("\n## %s\n\n%s\n" % (dt.date.today(), entry))
    print("Logged in %s" % places.log)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", help="project folder (default: the current folder; a worktree maps to its repo)")
    parser.add_argument("--memory", help="memory folder (default: ~/.claude/projects/<project>/memory)")
    parser.add_argument("--state", help="folder for the dream log and backups (default: ~/.claude/dream/<project name>)")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    listing = commands.add_parser("list")
    listing.add_argument("--since", help="YYYY-MM-DD or 'all' (default: the last dream)")
    show = commands.add_parser("show")
    show.add_argument("id", help="session id, or its first characters")
    show.add_argument("--user-only", action="store_true", help="only what the user wrote")
    show.add_argument("--full", action="store_true", help="do not shorten long messages")
    search = commands.add_parser("search")
    search.add_argument("regex")
    search.add_argument("--since", help="YYYY-MM-DD or 'all' (default: all)")
    search.add_argument("--tools", action="store_true", help="also search tool calls and tool results")
    search.add_argument("--max", type=int, default=60)
    commands.add_parser("backup")
    commands.add_parser("check")
    commands.add_parser("log")
    args = parser.parse_args()
    places = Places(args)
    {"status": cmd_status, "list": cmd_list, "show": cmd_show, "search": cmd_search,
     "backup": cmd_backup, "check": cmd_check, "log": cmd_log}[args.command](places, args)


if __name__ == "__main__":
    main()
