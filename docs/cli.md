# CLI Reference

The shmail CLI provides command-line and interactive access to the Superhuman
local mail database.

```bash
python3.13 cli.py [COMMAND] [OPTIONS]
```

## Commands

### `--inbox [N]`

Show the N most recent inbox threads (default 20).

```bash
python3.13 cli.py --inbox
python3.13 cli.py --inbox 5
```

Output columns: `id` (8-char prefix), `subject`, `from`, `date`, `msgs` (message count).

```
id       | subject                             | from                          | date             | msgs
---------+-------------------------------------+-------------------------------+------------------+-----
19db6133 | Re: Your invitation to Web Summit   | Joana Silva <joana@ex.com>    | 2026-04-22 16:43 | 1
19db387d | H100's                              | Guido <guido@example.com>     | 2026-04-22 16:32 | 2
```

---

### `--search QUERY`

Full-text search across all threads using SQLite FTS3 with Porter stemming.
Searches subject, body, sender, recipients, and attachment names.

```bash
python3.13 cli.py --search "GPU"
python3.13 cli.py --search "quarterly report"
```

Same output format as `--inbox`. Results are ordered by most recent activity.

---

### `--show ID`

Show the full contents of a thread. Accepts an ID prefix (minimum characters
needed to be unambiguous).

```bash
python3.13 cli.py --show 19db387d
python3.13 cli.py --show 19db        # works if prefix is unique
```

Output includes:

- Thread header (full ID, subject, message count)
- Each message chronologically: timestamp, from, to, cc, bcc, attachments,
labels, message ID, and snippet
- Full concatenated plaintext body from the search index

```
========================================================================
Thread:   19db387d202a816c
Subject:  H100's
Messages: 2
========================================================================

  [1/2]  2026-04-22T04:51:56+00:00
  From:    Guido Appenzeller <gappenzeller@a16z.com>
  To:      Sharon Williams <swilliams@a16z.com>
  Labels:  SENT
  ID:      19db387d202a816c

    Hi Sharon, Omniva currently has "a few hundred H100s" available...

  ------------------------------------------------------------------------
  ...
```

---

### `--contacts [N]`

List the top N contacts ranked by Superhuman's frequency/relevance score
(default 30).

```bash
python3.13 cli.py --contacts
python3.13 cli.py --contacts 10
```

Output columns: `name`, `email`, `score`.

---

### `--splits`

List all split inbox definitions with their status and thread counts.

```bash
python3.13 cli.py --splits
```

Output columns: `name`, `type`, `status` (active/disabled), `threads` (count),
`query` (the filter rule).

```
name          | type     | status   | threads | query
--------------+----------+----------+---------+--------------------------------------------
Notify        | custom   | active   | 1       | ( from:martin@a16z.com OR from:ma@a16z.com
Infra-staging | custom   | active   | 51      | infra-staging@a16z.com
```

---

### `--split NAME [N]`

Show threads belonging to a specific split inbox. NAME is matched
case-insensitively and supports substring matching.

```bash
python3.13 cli.py --split Infra-staging
python3.13 cli.py --split infra 5       # substring match, limit 5
```

Output shows the split's name and query, followed by a thread listing in the
same format as `--inbox`.

---

### `--schema`

Print the full SQLite schema of the Superhuman database.

```bash
python3.13 cli.py --schema
```

---

### `--stats`

Show row counts for every table in the database.

```bash
python3.13 cli.py --stats
```

```
  threads                            7,287 rows
  messages                          19,721 rows
  contacts                          5,246 rows
  ...
```

---

### Raw SQL

Any argument that doesn't match a command is executed as a raw SQL query.

```bash
python3.13 cli.py "SELECT count(*) FROM threads WHERE has_attachments = 1"
python3.13 cli.py "SELECT subject, \"from\" FROM thread_search WHERE thread_search MATCH 'kubernetes' LIMIT 5"
```

---

### `--help`

Print usage summary.

```bash
python3.13 cli.py --help
```

---

## Interactive Shell

Run with no arguments to enter the interactive shell:

```bash
python3.13 cli.py
```

The shell supports all the same commands with a dot prefix:

```
shmail> .inbox 10
shmail> .search GPU
shmail> .show 19db387d
shmail> .contacts 5
shmail> .splits
shmail> .split Infra-staging
shmail> .schema
shmail> .stats
shmail> .quit
```

Raw SQL queries can be typed directly without a prefix:

```
shmail> SELECT count(*) FROM threads
shmail> SELECT name, email FROM contacts WHERE name LIKE '%Martin%'
```

Command history is persisted across sessions in `~/.shmail_history` and
supports readline editing (arrow keys, Ctrl-R search, etc.).

---

## Notes

- The database is loaded into memory on startup (~220 MB for 1.5 GB of emails, ~0.1s). All queries  
run against this in-memory snapshot.
- The data reflects Superhuman's local cache at the time the CLI was launched.
It includes threads, messages, contacts, calendar events, labels, and
profiles that Superhuman has synced to disk.
- Thread IDs are 16-character hex strings. The CLI displays 8-character
prefixes; `--show` accepts any unique prefix.
- Full message body text is only available as a concatenated plaintext per
thread (from the FTS search index). Individual messages have a short
snippet (~100 characters).

