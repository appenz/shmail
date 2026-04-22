# Library Reference

The `shmail` package provides read-only, programmatic access to the Superhuman
local mail database. No third-party dependencies — stdlib only.

```python
from shmail import Mailbox
```

## Mailbox

The primary entry point. Wraps the database and exposes a clean, Pythonic API.
Supports context manager protocol.

### Construction

```python
from shmail import Mailbox
from pathlib import Path

# Default: auto-discovers Superhuman's database on macOS
mb = Mailbox()

# Custom path (e.g. a copy of the database file)
mb = Mailbox(path=Path("/path/to/00000001"))

# As a context manager
with Mailbox() as mb:
    ...
```

### Properties

| Property | Type | Description |
|----------|------|-------------|
| `mb.load_time` | `float` | Seconds taken to load the database |
| `mb.size_mb` | `float` | Database size in megabytes |
| `mb.labels` | `list[Label]` | All labels (system and user) |
| `mb.split_inboxes` | `list[SplitInbox]` | All split inbox definitions |

### Threads

```python
# Recent inbox threads
threads: list[Thread] = mb.inbox(limit=20)

# Recent sent threads
threads: list[Thread] = mb.sent(limit=20)

# Starred threads
threads: list[Thread] = mb.starred(limit=20)

# Full-text search (uses FTS3 with Porter stemming)
threads: list[Thread] = mb.search("quarterly report", limit=20)

# Get a single thread by ID or prefix
thread: Thread | None = mb.thread("19db387d202a816c")
thread: Thread | None = mb.thread("19db387d")  # prefix match
```

### Split Inboxes

```python
# List all split inbox definitions
for split in mb.split_inboxes:
    print(split.name, split.type, split.is_disabled)

# Get threads in a split inbox
threads: list[Thread] = mb.split_inbox_threads(split, limit=20)

# Also accepts a raw split ID string
threads: list[Thread] = mb.split_inbox_threads("SH_SPLIT_INBOX_16861807552321")
```

### Contacts

```python
# Top contacts by frequency score
contacts: list[Contact] = mb.contacts(limit=30)

# Search contacts by name or email
contacts: list[Contact] = mb.contact_search("martin")
```

### Events

```python
from datetime import datetime, timezone

# All upcoming events
events: list[Event] = mb.events()

# Events in a date range
start = datetime(2026, 4, 1, tzinfo=timezone.utc)
end = datetime(2026, 4, 30, tzinfo=timezone.utc)
events: list[Event] = mb.events(start=start, end=end, limit=50)
```

### Profiles

```python
# Contact enrichment data (name, bio, avatar, location)
profile: Profile | None = mb.profile("user@example.com")
```

### Metadata

```python
# Row counts per table
stats: dict[str, int] = mb.stats()

# Raw SQL schema statements
schema: list[str] = mb.schema()
```

### Raw SQL

Escape hatch for queries not covered by the API:

```python
cursor = mb.execute("SELECT count(*) FROM threads WHERE has_attachments = 1")
row = cursor.fetchone()
```

---

## Domain Models

All models are frozen (immutable) dataclasses. They have no database coupling
and can be freely passed around, serialized, or stored.

### Address

```python
@dataclass(frozen=True)
class Address:
    email: str
    name: str = ""
```

`str(address)` returns `"Name <email>"` or just `"email"` if no name.

### Message

Represents a single email message within a thread.

```python
@dataclass(frozen=True)
class Message:
    id: str                             # 16-char hex ID
    thread_id: str                      # parent thread ID
    subject: str
    sender: Address
    to: tuple[Address, ...]
    cc: tuple[Address, ...]
    bcc: tuple[Address, ...]
    date: datetime                      # timezone-aware (UTC)
    snippet: str                        # first ~100 chars of body
    attachments: tuple[Attachment, ...]
    label_ids: tuple[str, ...]          # e.g. ("INBOX", "UNREAD")
    size: int = 0                       # message size in bytes
    is_sent: bool = False
    reply_to: tuple[Address, ...] = ()
    rfc822_id: str = ""                 # RFC822 Message-ID header
```

### Thread

A conversation thread containing one or more messages.

```python
@dataclass(frozen=True)
class Thread:
    id: str                             # 16-char hex ID
    subject: str
    messages: tuple[Message, ...]       # chronological order
    has_attachments: bool
    body_text: str | None = None        # full plaintext from FTS index
```

Computed properties:

| Property | Type | Description |
|----------|------|-------------|
| `t.short_id` | `str` | First 8 characters of the thread ID |
| `t.latest_date` | `datetime \| None` | Most recent message date |
| `t.oldest_date` | `datetime \| None` | Earliest message date |
| `t.label_ids` | `tuple[str, ...]` | Union of all message labels (deduplicated, ordered) |
| `t.participants` | `tuple[Address, ...]` | All unique addresses (sender, to, cc) |
| `t.message_count` | `int` | Number of messages |

### Attachment

```python
@dataclass(frozen=True)
class Attachment:
    name: str              # filename
    type: str              # MIME type
    size: int              # bytes
    attachment_id: str = ""
```

### Label

```python
@dataclass(frozen=True)
class Label:
    id: str                # e.g. "INBOX", "Label_25"
    name: str              # e.g. "Inbox", "action needed"
    slug: str = ""
    type: str = ""         # "system" or "user"
```

`label.is_system` property returns `True` for system labels.

### Contact

```python
@dataclass(frozen=True)
class Contact:
    email: str
    name: str = ""
    score: float = 0.0             # frequency/relevance score
    likely_non_person: bool = False
```

### Event

```python
@dataclass(frozen=True)
class Event:
    calendar_id: str
    google_id: str
    summary: str                   # event title
    start_time: datetime           # timezone-aware (UTC)
    end_time: datetime | None
    all_day: bool
    description: str = ""
    ical_id: str = ""
```

### Profile

Contact enrichment data from Superhuman's profile service.

```python
@dataclass(frozen=True)
class Profile:
    email: str
    name: str = ""
    bio: str = ""
    location: str = ""
    avatar: str = ""               # URL
    timezone: str = ""
```

### SplitInbox

A Superhuman split inbox definition.

```python
@dataclass(frozen=True)
class SplitInbox:
    id: str                        # e.g. "SH_SPLIT_INBOX_16861807552321"
    name: str                      # e.g. "Infra-staging"
    query: str                     # Superhuman search query
    gmail_query: str = ""          # equivalent Gmail query
    type: str = "custom"           # "custom", "vip", "team", "shared", "calendar", "news"
    is_disabled: bool = False
    notify_ios: bool = False
```

---

## Examples

### Print all unread inbox subjects

```python
from shmail import Mailbox

with Mailbox() as mb:
    for t in mb.inbox(50):
        if "UNREAD" in t.label_ids:
            print(t.subject)
```

### Find threads with attachments from a specific sender

```python
from shmail import Mailbox

with Mailbox() as mb:
    for t in mb.search("from:martin@a16z.com"):
        if t.has_attachments:
            for msg in t.messages:
                for att in msg.attachments:
                    print(f"{t.short_id} {att.name} ({att.type})")
```

### Export contacts to CSV

```python
import csv
from shmail import Mailbox

with Mailbox() as mb:
    contacts = mb.contacts(limit=1000)
    with open("contacts.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["name", "email", "score"])
        for c in contacts:
            w.writerow([c.name, c.email, c.score])
```

### Browse a split inbox

```python
from shmail import Mailbox

with Mailbox() as mb:
    for split in mb.split_inboxes:
        if split.is_disabled:
            continue
        threads = mb.split_inbox_threads(split, limit=5)
        print(f"\n--- {split.name} ({len(threads)} shown) ---")
        for t in threads:
            print(f"  {t.short_id}  {t.subject}")
```

### Get a contact's profile and recent threads

```python
from shmail import Mailbox

with Mailbox() as mb:
    profile = mb.profile("martin@a16z.com")
    if profile:
        print(f"{profile.name}: {profile.bio}")

    for t in mb.search("from:martin@a16z.com", limit=5):
        print(f"  {t.latest_date:%Y-%m-%d}  {t.subject}")
```
