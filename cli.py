#!/usr/bin/env python3.13
"""
shmail CLI — query the Superhuman local mail database.

Usage:
    ./cli.py                          # interactive shell
    ./cli.py "SELECT ..."             # raw SQL query
    ./cli.py --inbox [N]              # recent inbox threads
    ./cli.py --search QUERY           # full-text search
    ./cli.py --show ID                # show full thread (prefix match)
    ./cli.py --contacts [N]           # top contacts
    ./cli.py --splits                 # list split inboxes
    ./cli.py --split NAME [N]         # threads in a split inbox
    ./cli.py --schema                 # database schema
    ./cli.py --stats                  # table row counts
"""

import sys
import readline
import textwrap
from pathlib import Path

from shmail import Mailbox, Thread, Message, SplitInbox


# ------------------------------------------------------------------
# Formatting helpers
# ------------------------------------------------------------------

def fmt_table(headers: list[str], rows: list[list[str]], max_col: int = 60) -> str:
    if not rows:
        return "(no results)"

    def clip(s: str) -> str:
        return s[: max_col - 3] + "..." if len(s) > max_col else s

    clipped = [[clip(c) for c in row] for row in rows]
    widths = [
        max(len(h), max((len(r[i]) for r in clipped), default=0))
        for i, h in enumerate(headers)
    ]
    lines = [
        " | ".join(h.ljust(w) for h, w in zip(headers, widths)),
        "-+-".join("-" * w for w in widths),
    ]
    for row in clipped:
        lines.append(" | ".join(c.ljust(w) for c, w in zip(row, widths)))
    lines.append(f"\n({len(rows)} rows)")
    return "\n".join(lines)


def fmt_thread_row(t: Thread) -> list[str]:
    sender = str(t.messages[0].sender) if t.messages else ""
    date = t.latest_date.strftime("%Y-%m-%d %H:%M") if t.latest_date else ""
    return [t.short_id, t.subject, sender, date, str(t.message_count)]


def fmt_thread_detail(t: Thread) -> str:
    sep = "=" * 72
    thin = "-" * 72
    lines = [
        sep,
        f"Thread:   {t.id}",
        f"Subject:  {t.subject}",
        f"Messages: {t.message_count}",
        sep,
    ]
    for i, msg in enumerate(t.messages):
        lines.append("")
        lines.append(f"  [{i+1}/{t.message_count}]  {msg.date.isoformat()}")
        lines.append(f"  From:    {msg.sender}")
        if msg.to:
            lines.append(f"  To:      {', '.join(str(a) for a in msg.to)}")
        if msg.cc:
            lines.append(f"  Cc:      {', '.join(str(a) for a in msg.cc)}")
        if msg.bcc:
            lines.append(f"  Bcc:     {', '.join(str(a) for a in msg.bcc)}")
        if msg.attachments:
            names = [a.name for a in msg.attachments]
            lines.append(f"  Attach:  {', '.join(names)}")
        if msg.label_ids:
            lines.append(f"  Labels:  {', '.join(msg.label_ids)}")
        lines.append(f"  ID:      {msg.id}")
        lines.append("")
        if msg.snippet:
            for wline in textwrap.wrap(msg.snippet, width=70):
                lines.append(f"    {wline}")
        lines.append("")
        lines.append(f"  {thin}")

    if t.body_text:
        lines.append("")
        lines.append("  FULL TEXT (from search index)")
        lines.append(f"  {thin}")
        lines.append("")
        for bline in t.body_text.splitlines():
            lines.append(f"    {bline}")
        lines.append("")
    lines.append(sep)
    return "\n".join(lines)


def fmt_raw_cursor(cursor) -> str:
    if cursor.description is None:
        return ""
    headers = [d[0] for d in cursor.description]
    rows = cursor.fetchall()
    str_rows = [[str(v) if v is not None else "NULL" for v in row] for row in rows]
    return fmt_table(headers, str_rows)


# ------------------------------------------------------------------
# CLI commands — each takes a Mailbox and prints output
# ------------------------------------------------------------------

def cmd_inbox(mb: Mailbox, limit: int = 20) -> None:
    threads = mb.inbox(limit)
    rows = [fmt_thread_row(t) for t in threads]
    print(fmt_table(["id", "subject", "from", "date", "msgs"], rows))


def cmd_search(mb: Mailbox, query: str, limit: int = 20) -> None:
    threads = mb.search(query, limit)
    rows = [fmt_thread_row(t) for t in threads]
    print(fmt_table(["id", "subject", "from", "date", "msgs"], rows))


def cmd_show(mb: Mailbox, id_prefix: str) -> None:
    t = mb.thread(id_prefix)
    if not t:
        print(f"No thread found matching '{id_prefix}'", file=sys.stderr)
        return
    print(fmt_thread_detail(t))


def cmd_contacts(mb: Mailbox, limit: int = 30) -> None:
    contacts = mb.contacts(limit)
    rows = [[c.name, c.email, f"{c.score:.8f}"] for c in contacts]
    print(fmt_table(["name", "email", "score"], rows))


def cmd_splits(mb: Mailbox) -> None:
    splits = mb.split_inboxes
    rows = []
    for s in splits:
        count = mb._store.split_inbox_thread_count(s.id)
        status = "active" if not s.is_disabled else "disabled"
        rows.append([s.name, s.type, status, str(count), s.query[:60]])
    print(fmt_table(["name", "type", "status", "threads", "query"], rows))


def cmd_split(mb: Mailbox, name: str, limit: int = 20) -> None:
    splits = mb.split_inboxes
    match = [s for s in splits if s.name.lower() == name.lower()]
    if not match:
        match = [s for s in splits if name.lower() in s.name.lower()]
    if not match:
        print(f"No split inbox matching '{name}'", file=sys.stderr)
        print("Available splits:", ", ".join(s.name for s in splits), file=sys.stderr)
        return
    split = match[0]
    threads = mb.split_inbox_threads(split, limit)
    print(f"Split inbox: {split.name} ({split.type})")
    print(f"Query: {split.query}")
    print()
    rows = [fmt_thread_row(t) for t in threads]
    print(fmt_table(["id", "subject", "from", "date", "msgs"], rows))


def cmd_stats(mb: Mailbox) -> None:
    for table, count in mb.stats().items():
        print(f"  {table:30s} {count:>8,} rows")


def cmd_schema(mb: Mailbox) -> None:
    for sql in mb.schema():
        print(sql + ";\n")


# ------------------------------------------------------------------
# Interactive shell
# ------------------------------------------------------------------

def interactive(mb: Mailbox) -> None:
    print("shmail interactive shell. Type SQL queries or commands:")
    print("  .inbox [N]      - show N recent inbox threads")
    print("  .search TEXT    - full-text search")
    print("  .show ID        - show full thread by ID (prefix match)")
    print("  .contacts [N]   - show top N contacts")
    print("  .splits         - list split inboxes")
    print("  .split NAME [N] - threads in a split inbox")
    print("  .schema         - show database schema")
    print("  .stats          - show table row counts")
    print("  .quit           - exit")
    print()

    history_file = Path.home() / ".shmail_history"
    try:
        readline.read_history_file(history_file)
    except FileNotFoundError:
        pass

    while True:
        try:
            query = input("shmail> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break

        if not query:
            continue
        readline.add_history(query)

        try:
            if query.lower() in (".quit", ".exit", "quit", "exit"):
                break
            elif query.startswith(".inbox"):
                parts = query.split()
                limit = int(parts[1]) if len(parts) > 1 else 20
                cmd_inbox(mb, limit)
            elif query.startswith(".search "):
                cmd_search(mb, query[8:].strip())
            elif query.startswith(".show "):
                cmd_show(mb, query[6:].strip())
            elif query.startswith(".contacts"):
                parts = query.split()
                limit = int(parts[1]) if len(parts) > 1 else 30
                cmd_contacts(mb, limit)
            elif query == ".splits":
                cmd_splits(mb)
            elif query.startswith(".split "):
                parts = query.split(maxsplit=2)
                name = parts[1] if len(parts) > 1 else ""
                limit = int(parts[2]) if len(parts) > 2 else 20
                cmd_split(mb, name, limit)
            elif query == ".schema":
                cmd_schema(mb)
            elif query == ".stats":
                cmd_stats(mb)
            elif query.startswith("."):
                print(f"Unknown command: {query}")
            else:
                cur = mb.execute(query)
                print(fmt_raw_cursor(cur))
        except Exception as e:
            print(f"Error: {e}", file=sys.stderr)

    try:
        readline.write_history_file(history_file)
    except OSError:
        pass


# ------------------------------------------------------------------
# Main entry point
# ------------------------------------------------------------------

def main() -> None:
    args = sys.argv[1:]

    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)

    mb = Mailbox()
    print(f"Loaded {mb.size_mb:.1f} MB in {mb.load_time:.2f}s", file=sys.stderr)

    try:
        if not args:
            interactive(mb)
        elif args[0] == "--inbox":
            cmd_inbox(mb, int(args[1]) if len(args) > 1 else 20)
        elif args[0] == "--search":
            cmd_search(mb, " ".join(args[1:]))
        elif args[0] == "--show":
            if len(args) < 2:
                print("Usage: shmail --show ID", file=sys.stderr)
                sys.exit(1)
            cmd_show(mb, args[1])
        elif args[0] == "--contacts":
            cmd_contacts(mb, int(args[1]) if len(args) > 1 else 30)
        elif args[0] == "--splits":
            cmd_splits(mb)
        elif args[0] == "--split":
            if len(args) < 2:
                print("Usage: shmail --split NAME [N]", file=sys.stderr)
                sys.exit(1)
            limit = int(args[2]) if len(args) > 2 else 20
            cmd_split(mb, args[1], limit)
        elif args[0] == "--schema":
            cmd_schema(mb)
        elif args[0] == "--stats":
            cmd_stats(mb)
        else:
            cur = mb.execute(" ".join(args))
            print(fmt_raw_cursor(cur))
    finally:
        mb.close()


if __name__ == "__main__":
    main()
