#!/usr/bin/env python3.13
"""
shmail - Query the Superhuman local mail database directly.

Uses SQLite deserialize to load the WebSQL database from Superhuman's
File System API storage into memory, skipping the 4096-byte Chromium header.
No temp files, no dd extraction needed.

Usage:
    ./shmail.py                          # interactive SQL shell
    ./shmail.py "SELECT ..."             # run a single query
    ./shmail.py --inbox                  # show recent inbox threads
    ./shmail.py --search "keyword"       # full-text search
    ./shmail.py --show ID                # show full thread/message by ID (prefix match)
    ./shmail.py --contacts               # list top contacts
    ./shmail.py --schema                 # show database schema
"""

import sqlite3
import sys
import os
import time
import json
import readline
import textwrap
from pathlib import Path

SUPERHUMAN_BASE = Path.home() / "Library" / "Application Support" / "Superhuman"
DB_PATH = SUPERHUMAN_BASE / "File System" / "001" / "t" / "00" / "00000001"
HEADER_OFFSET = 4096


def load_db() -> sqlite3.Connection:
    """Load the Superhuman SQLite DB into memory, skipping the Chromium header."""
    t0 = time.time()
    with open(DB_PATH, "rb") as f:
        f.seek(HEADER_OFFSET)
        data = f.read()
    conn = sqlite3.connect(":memory:")
    conn.deserialize(data)
    elapsed = time.time() - t0
    size_mb = len(data) / (1024 * 1024)
    print(f"Loaded {size_mb:.1f} MB in {elapsed:.2f}s", file=sys.stderr)
    return conn


def print_table(cursor, max_col_width=60):
    """Pretty-print query results as a table."""
    if cursor.description is None:
        return
    headers = [d[0] for d in cursor.description]
    rows = cursor.fetchall()
    if not rows:
        print("(no results)")
        return

    def fmt(val):
        s = str(val) if val is not None else "NULL"
        if len(s) > max_col_width:
            s = s[: max_col_width - 3] + "..."
        return s

    str_rows = [[fmt(v) for v in row] for row in rows]
    widths = [max(len(h), max((len(r[i]) for r in str_rows), default=0)) for i, h in enumerate(headers)]

    header_line = " | ".join(h.ljust(w) for h, w in zip(headers, widths))
    sep_line = "-+-".join("-" * w for w in widths)
    print(header_line)
    print(sep_line)
    for row in str_rows:
        print(" | ".join(v.ljust(w) for v, w in zip(row, widths)))
    print(f"\n({len(rows)} rows)")


def short_id(thread_id):
    return thread_id[:8]


def cmd_inbox(conn, limit=20):
    """Show recent inbox threads."""
    cur = conn.execute("""
        SELECT
            substr(ts.thread_id, 1, 8) as id,
            ts.subject,
            ts."from",
            datetime(m.timestamp / 1000, 'unixepoch', 'localtime') as date,
            (SELECT count(*) FROM messages m2 WHERE m2.thread_id = ts.thread_id) as msgs
        FROM thread_search ts
        JOIN threads t ON t.thread_id = ts.thread_id
        JOIN messages m ON m.thread_id = ts.thread_id
        WHERE ts.labels LIKE '%inbox%'
        GROUP BY ts.thread_id
        ORDER BY MAX(m.timestamp) DESC
        LIMIT ?
    """, (limit,))
    print_table(cur)


def cmd_search(conn, query, limit=20):
    """Full-text search across all mail."""
    cur = conn.execute("""
        SELECT
            substr(ts.thread_id, 1, 8) as id,
            ts.subject,
            ts."from",
            datetime(
                (SELECT MAX(m.timestamp) FROM messages m WHERE m.thread_id = ts.thread_id)
                / 1000, 'unixepoch', 'localtime'
            ) as date,
            (SELECT count(*) FROM messages m2 WHERE m2.thread_id = ts.thread_id) as msgs
        FROM thread_search ts
        WHERE thread_search MATCH ?
        ORDER BY date DESC
        LIMIT ?
    """, (query, limit))
    print_table(cur)


def resolve_thread_id(conn, prefix):
    """Resolve a short ID prefix to a full thread_id."""
    prefix = prefix.strip().lower()
    rows = conn.execute(
        "SELECT thread_id FROM threads WHERE lower(thread_id) LIKE ? || '%'", (prefix,)
    ).fetchall()
    if len(rows) == 0:
        return None
    if len(rows) == 1:
        return rows[0][0]
    exact = [r[0] for r in rows if r[0].lower() == prefix]
    if exact:
        return exact[0]
    print(f"Ambiguous ID prefix '{prefix}' matches {len(rows)} threads. Use more characters.", file=sys.stderr)
    return None


def fmt_addr(addr):
    """Format an address dict like 'Name <email>'."""
    if isinstance(addr, dict):
        name = addr.get("name") or addr.get("rawName") or ""
        email = addr.get("email", "")
        if name:
            return f"{name} <{email}>"
        return email
    return str(addr)


def fmt_addr_list(addrs):
    if not addrs:
        return ""
    return ", ".join(fmt_addr(a) for a in addrs)


def cmd_show(conn, id_prefix):
    """Show a full thread by ID prefix."""
    thread_id = resolve_thread_id(conn, id_prefix)
    if not thread_id:
        print(f"No thread found matching '{id_prefix}'", file=sys.stderr)
        return

    row = conn.execute("SELECT json FROM threads WHERE thread_id = ?", (thread_id,)).fetchone()
    if not row or not row[0]:
        print("Thread has no JSON data.", file=sys.stderr)
        return
    thread = json.loads(row[0])
    messages = thread.get("messages", [])

    content_row = conn.execute(
        "SELECT content FROM thread_search WHERE thread_id = ?", (thread_id,)
    ).fetchone()
    full_text = content_row[0] if content_row else None

    sep = "=" * 72
    thin_sep = "-" * 72
    print(sep)
    print(f"Thread:   {thread_id}")
    if messages:
        print(f"Subject:  {messages[0].get('subject', '(no subject)')}")
    print(f"Messages: {len(messages)}")
    print(sep)

    for i, msg in enumerate(messages):
        print()
        print(f"  [{i+1}/{len(messages)}]  {msg.get('date', '?')}")
        print(f"  From:    {fmt_addr(msg.get('from', {}))}")
        to = fmt_addr_list(msg.get("to"))
        if to:
            print(f"  To:      {to}")
        cc = fmt_addr_list(msg.get("cc"))
        if cc:
            print(f"  Cc:      {cc}")
        bcc = fmt_addr_list(msg.get("bcc"))
        if bcc:
            print(f"  Bcc:     {bcc}")
        attachments = msg.get("attachments", [])
        if attachments:
            names = [a.get("filename") or a.get("name", "?") for a in attachments]
            print(f"  Attach:  {', '.join(names)}")
        labels = msg.get("labelIds", [])
        if labels:
            print(f"  Labels:  {', '.join(labels)}")
        print(f"  ID:      {msg.get('id', '?')}")
        print()
        snippet = msg.get("snippet", "")
        if snippet:
            for line in textwrap.wrap(snippet, width=70):
                print(f"    {line}")
        print()
        print(f"  {thin_sep}")

    if full_text:
        print()
        print("  FULL TEXT (from search index)")
        print(f"  {thin_sep}")
        print()
        for line in full_text.splitlines():
            print(f"    {line}")
        print()
    print(sep)


def cmd_contacts(conn, limit=30):
    """List top contacts by score."""
    cur = conn.execute("""
        SELECT name, email, round(score, 8) as score
        FROM contacts
        WHERE name IS NOT NULL AND name != ''
        ORDER BY score DESC
        LIMIT ?
    """, (limit,))
    print_table(cur)


def cmd_schema(conn):
    """Show the database schema."""
    cur = conn.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name")
    for (sql,) in cur:
        print(sql + ";\n")


def cmd_stats(conn):
    """Show row counts for all tables."""
    tables = [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'thread_search_%' ORDER BY name"
    ).fetchall()]
    for table in tables:
        count = conn.execute(f"SELECT count(*) FROM [{table}]").fetchone()[0]
        print(f"  {table:30s} {count:>8,} rows")


def interactive(conn):
    """Interactive SQL shell."""
    print("shmail interactive shell. Type SQL queries or commands:")
    print("  .inbox [N]     - show N recent inbox threads")
    print("  .search TEXT   - full-text search")
    print("  .show ID       - show full thread by ID (prefix match)")
    print("  .contacts [N]  - show top N contacts")
    print("  .schema        - show database schema")
    print("  .stats         - show table row counts")
    print("  .quit          - exit")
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
                cmd_inbox(conn, limit)
            elif query.startswith(".search "):
                cmd_search(conn, query[8:].strip())
            elif query.startswith(".show "):
                cmd_show(conn, query[6:].strip())
            elif query.startswith(".contacts"):
                parts = query.split()
                limit = int(parts[1]) if len(parts) > 1 else 30
                cmd_contacts(conn, limit)
            elif query == ".schema":
                cmd_schema(conn)
            elif query == ".stats":
                cmd_stats(conn)
            elif query.startswith("."):
                print(f"Unknown command: {query}")
            else:
                cur = conn.execute(query)
                print_table(cur)
        except Exception as e:
            print(f"Error: {e}", file=sys.stderr)

    try:
        readline.write_history_file(history_file)
    except OSError:
        pass


def main():
    args = sys.argv[1:]

    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)

    conn = load_db()

    if not args:
        interactive(conn)
    elif args[0] == "--inbox":
        limit = int(args[1]) if len(args) > 1 else 20
        cmd_inbox(conn, limit)
    elif args[0] == "--search":
        cmd_search(conn, " ".join(args[1:]))
    elif args[0] == "--show":
        if len(args) < 2:
            print("Usage: shmail --show ID", file=sys.stderr)
            sys.exit(1)
        cmd_show(conn, args[1])
    elif args[0] == "--contacts":
        limit = int(args[1]) if len(args) > 1 else 30
        cmd_contacts(conn, limit)
    elif args[0] == "--schema":
        cmd_schema(conn)
    elif args[0] == "--stats":
        cmd_stats(conn)
    else:
        query = " ".join(args)
        cur = conn.execute(query)
        print_table(cur)

    conn.close()


if __name__ == "__main__":
    main()
