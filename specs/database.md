# Superhuman Local Database — Reverse-Engineered Specification

## Storage Location

Superhuman is an Electron app. It stores its data under:

```
~/Library/Application Support/Superhuman/
```

The mail database lives inside Chromium's File System API storage:

```
~/Library/Application Support/Superhuman/File System/001/t/00/00000001
```

This file has a **4096-byte header** prepended by Chromium. The header contains the
path identifier (e.g. `/gappenzeller@a16z.com.sqlite3`). The actual SQLite database
starts at byte offset **4096**.

To extract a usable copy:

```bash
dd if="$HOME/Library/Application Support/Superhuman/File System/001/t/00/00000001" \
   of=superhuman.sqlite3 bs=4096 skip=1
```

Or, with Python 3.12+ `sqlite3.deserialize()`, load directly into memory with no
temp file:

```python
with open(db_path, "rb") as f:
    f.seek(4096)
    data = f.read()
conn = sqlite3.connect(":memory:")
conn.deserialize(data)
```

### Other Files of Interest


| File                                                       | Format  | Contents                                                         |
| ---------------------------------------------------------- | ------- | ---------------------------------------------------------------- |
| `Cookies`                                                  | SQLite  | Browser cookies (tables: `cookies`, `meta`)                      |
| `config.json` (~11 MB)                                     | JSON    | Device ID, window state, FCM credentials, push notification keys |
| `WebStorage/QuotaManager`                                  | SQLite  | Chromium quota tracking                                          |
| `IndexedDB/https_mail.superhuman.com_0.indexeddb.leveldb/` | LevelDB | Additional indexed data                                          |
| `Local Storage/leveldb/`                                   | LevelDB | Local storage key-value pairs                                    |
| `Session Storage/`                                         | LevelDB | Session storage                                                  |


---

## Database Schema

### `threads`

The primary table. Each row is an email thread.


| Column            | Type    | Description                          |
| ----------------- | ------- | ------------------------------------ |
| `thread_id`       | TEXT PK | Hex string (e.g. `19d972a446fd217e`) |
| `json`            | TEXT    | Full thread JSON (see below)         |
| `sort`            | INTEGER | Sort order (higher = more recent)    |
| `in_spam_trash`   | BOOLEAN | Whether thread is in spam or trash   |
| `has_attachments` | BOOLEAN | Whether any message has attachments  |
| `superhuman_data` | TEXT    | JSON, usually `{}`                   |
| `needs_render`    | INTEGER | Internal render flag (default 1)     |
| `size`            | INTEGER | Total thread size in bytes           |


#### Thread JSON Structure

```json
{
  "id": "19d972a446fd217e",
  "historyId": "6341100",
  "messages": [ ... ],           // array of Message objects (see below)
  "gmailContacts": [ ... ],      // all addresses involved
  "contactSetJson": { ... },     // deduplication/grouping of contacts
  "gmailContactsExcludingBcc": [ ... ]
}
```

#### Message Object (inside `threads.json.messages[]`)

```json
{
  "id": "19dae4d000f26eca",
  "threadId": "19d972a446fd217e",
  "subject": "Re: Review & Approval...",
  "from": {
    "email": "user@example.com",
    "raw": "\"Display Name\" <user@example.com>",
    "name": "Display Name",
    "rawName": "Display Name"
  },
  "replyTo": [ { "email": "...", "raw": "...", "name": "..." } ],
  "deliveredTo": [ { "email": "...", "raw": "..." } ],
  "to": [ { "email": "...", "raw": "...", "name": "...", "rawName": "..." } ],
  "cc": [],
  "bcc": [],
  "rfc822Id": "<message-id@mail.example.com>",
  "references": "<ref1> <ref2>",
  "inReplyToRfc822Id": "<parent-message-id@mail.example.com>",
  "date": "2026-04-21T04:29:35.000Z",
  "attachments": [
    {
      "size": 788268,
      "name": "document.pdf",
      "type": "application/pdf",
      "attachmentId": "ANGjdJ8OI..."
    }
  ],
  "labelIds": ["SENT", "IMPORTANT"],
  "listId": "...",
  "listUnsubscribe": "...",
  "listUnsubscribePost": true,
  "bulkMailer": "mailchimp",
  "beenThere": [],
  "snippet": "First ~100 chars of the message body...",
  "size": 120076,
  "inReplyTo": "19d972a446fd217e"
}
```

Sent messages may additionally have: `superhumanId`, `superhumanDraftId`,
`superhumanOwnDraftId`.

**Note**: Full message body text is NOT stored per-message. Only `snippet`
(first ~100 characters) is available per message. The full concatenated plaintext
of all messages in a thread is stored in `thread_search.content`.

---

### `messages`

Individual message metadata. The `json` column here is minimal (just mailing list info).


| Column      | Type    | Description                                  |
| ----------- | ------- | -------------------------------------------- |
| `id`        | TEXT PK | Hex message ID (e.g. `19dae4d000f26eca`)     |
| `timestamp` | INTEGER | Unix epoch in **milliseconds**               |
| `is_sent`   | INTEGER | 1 if sent by the account owner               |
| `emails`    | TEXT    | JSON array of email addresses involved       |
| `json`      | TEXT    | Minimal JSON: `{"mailingListEmails": [...]}` |
| `thread_id` | TEXT    | FK to `threads.thread_id`                    |
| `size`      | INTEGER | Message size in bytes                        |


---

### `thread_search` (FTS3 Virtual Table)

Full-text search index over threads. Uses Porter stemming tokenizer.

```sql
CREATE VIRTUAL TABLE thread_search USING fts3 (
    thread_id, subject, content, from, to, cc, bcc,
    replyto, deliveredto, attachments, labels, list,
    rfc822msgid, meta,
    tokenize=porter
);
```


| Column                    | Content                                                |
| ------------------------- | ------------------------------------------------------ |
| `thread_id`               | Same hex ID as `threads.thread_id`                     |
| `subject`                 | Thread subject line                                    |
| `content`                 | **Full plaintext body** of all messages concatenated   |
| `from`                    | All sender addresses and names, space-separated        |
| `to`                      | All recipient addresses and names                      |
| `cc` / `bcc`              | CC/BCC addresses                                       |
| `replyto` / `deliveredto` | Reply-to and delivered-to addresses                    |
| `attachments`             | Attachment filenames                                   |
| `labels`                  | Space-separated label IDs (e.g. `INBOX SENT Label_25`) |
| `list`                    | Mailing list identifier                                |
| `rfc822msgid`             | RFC822 message IDs                                     |
| `meta`                    | Additional metadata                                    |


Backing tables: `thread_search_content`, `thread_search_segments`,
`thread_search_segdir`, `thread_search_stat`.

---

### `contacts`


| Column              | Type | Description                                        |
| ------------------- | ---- | -------------------------------------------------- |
| `id`                | TEXT | Contact ID                                         |
| `name`              | TEXT | Display name                                       |
| `json`              | TEXT | Usually `{}`                                       |
| `email`             | TEXT | Email address                                      |
| `score`             | REAL | Relevance/frequency score (higher = more frequent) |
| `score_data`        | TEXT | Score computation details                          |
| `likely_non_person` | BOOL | Automated sender flag                              |
| `source`            | TEXT | Contact source                                     |


Unique constraint on `(id, email)`.

---

### `labels`


| Column                | Type    | Description                                  |
| --------------------- | ------- | -------------------------------------------- |
| `id`                  | TEXT PK | Label ID (e.g. `INBOX`, `Label_25`)          |
| `name`                | TEXT    | Display name (e.g. `Inbox`, `action needed`) |
| `slug`                | TEXT    | URL-friendly slug                            |
| `type`                | TEXT    | `system` or `user`                           |
| `local_name`          | TEXT    | Localized name (nullable)                    |
| `is_outlook_category` | BOOL    | Outlook category flag                        |


System labels: `INBOX`, `SENT`, `DRAFT`, `TRASH`, `SPAM`, `STARRED`, `UNREAD`,
`IMPORTANT`, `CHAT`, `YELLOW_STAR`, `CATEGORY_PERSONAL`, `CATEGORY_FORUMS`,
`CATEGORY_UPDATES`, `CATEGORY_PROMOTIONS`, `CATEGORY_SOCIAL`.

User labels use `Label_N` IDs. Superhuman AI labels are prefixed
`[Superhuman]/AI/` (e.g. `[Superhuman]/AI/Meeting`, `[Superhuman]/AI/Respond`).

---

### `lists` and `list_ids`

Superhuman's virtual folder / list system. The `lists` table defines list metadata;
`list_ids` maps threads to lists.

#### `lists`


| Column                            | Type    | Description                     |
| --------------------------------- | ------- | ------------------------------- |
| `id`                              | TEXT PK | List identifier                 |
| `page_token`                      | TEXT    | Pagination token (often `DONE`) |
| `min_sort`                        | INTEGER | Minimum sort value              |
| `delta_token`                     | TEXT    | Sync delta token                |
| `catch_up_last_modified_datetime` | INTEGER | Last catch-up timestamp         |


Known list IDs:

- Standard: `INBOX`, `SENT`, `DRAFT`, `STARRED`, `UNREAD`
- Superhuman: `SH_ALL`, `SH_ARCHIVED`, `SH_IMPORTANT`, `SH_MUTED`, `SH_OTHER`,
`SH_SCHEDULED`, `SH_SNIPPETS`, `SH_SNOOZED`, `SH_NO_REPLY`, `SH_KNOWLEDGE_BASE`
- Gmail categories: `CATEGORY_PERSONAL`, `CATEGORY_FORUMS`, etc.
- User labels: `Label_2`, `Label_5`, etc.
- Split inboxes: `SH_SPLIT_INBOX_`* (see below)

#### `list_ids`


| Column      | Type    | Description                |
| ----------- | ------- | -------------------------- |
| `list_id`   | TEXT    | FK to `lists.id`           |
| `thread_id` | TEXT    | FK to `threads.thread_id`  |
| `sort`      | INTEGER | Sort order within the list |


Unique constraint on `(list_id, thread_id)`.

---

### Split Inboxes

Split inbox **definitions** are stored in the `general` table under the `settings`
key, in the `splitInboxes` JSON array. Each entry:

```json
{
  "id": "SH_SPLIT_INBOX_16861807552321",
  "matcher": {
    "name": "Infra-staging",
    "query": "infra-staging@a16z.com",
    "gmailQuery": "-in:DRAFT -in:CHAT in:inbox from:\"infra-staging@a16z.com\""
  },
  "isDisabled": false,
  "notifyIOS": true,
  "notifyAndroid": false,
  "type": "custom",
  "leaveThreadsInImportantOther": false,
  "labels": [
    { "id": "INBOX", "name": "Inbox", "slug": "inbox", "type": "system", "color": "" }
  ]
}
```


| Field                          | Description                                           |
| ------------------------------ | ----------------------------------------------------- |
| `id`                           | Matches the `SH_SPLIT_INBOX_*` list ID in `list_ids`  |
| `matcher.name`                 | Human-readable name                                   |
| `matcher.query`                | Superhuman search query defining membership           |
| `matcher.gmailQuery`           | Equivalent Gmail API query                            |
| `type`                         | `custom`, `vip`, `team`, `shared`, `calendar`, `news` |
| `isDisabled`                   | Whether the split is currently active                 |
| `notifyIOS` / `notifyAndroid`  | Push notification settings                            |
| `leaveThreadsInImportantOther` | Routing behavior                                      |


Thread membership is resolved via the `list_ids` table: a thread belongs to a split
inbox when `list_ids` contains a row with the split's `id` as `list_id`.

---

### `events`

Calendar events.


| Column            | Type    | Description                         |
| ----------------- | ------- | ----------------------------------- |
| `calendar_id`     | TEXT    | Calendar identifier                 |
| `google_id`       | TEXT    | Google Calendar event ID            |
| `ical_id`         | TEXT    | iCal UID                            |
| `summary`         | TEXT    | Event title                         |
| `start_time`      | INTEGER | Unix epoch ms                       |
| `end_time`        | INTEGER | Unix epoch ms (nullable)            |
| `all_day`         | INTEGER | 1 if all-day event                  |
| `json`            | TEXT    | Full Google Calendar API event JSON |
| `master_event_id` | TEXT    | Parent recurring event ID           |
| `description`     | TEXT    | Event description                   |
| `is_deleted`      | BOOL    | Soft delete flag                    |
| `provider`        | TEXT    | Calendar provider                   |


Unique constraint on `(calendar_id, google_id)`.

---

### `profiles`

Contact enrichment data (from Superhuman's profile service).


| Column     | Type    | Description                                                          |
| ---------- | ------- | -------------------------------------------------------------------- |
| `email`    | TEXT PK | Email address                                                        |
| `insights` | TEXT    | JSON with `name`, `bio`, `bioFrom`, `location`, `timeZone`, `avatar` |
| `threads`  | TEXT    | JSON array of recent threads with this contact                       |
| `twitter`  | TEXT    | Twitter/X handle                                                     |


---

### `calendars`


| Column     | Type | Description                 |
| ---------- | ---- | --------------------------- |
| `id`       | TEXT | Calendar ID                 |
| `account`  | TEXT | Account email               |
| `name`     | TEXT | Calendar display name       |
| `json`     | TEXT | Full calendar metadata JSON |
| `provider` | TEXT | Calendar provider           |


Unique constraint on `(account, id)`.

---

### Other Tables


| Table                         | Purpose                                                                       |
| ----------------------------- | ----------------------------------------------------------------------------- |
| `general`                     | Key-value store: `settings`, `teamMembers`, `teamData`, `referralSuggestions` |
| `modifiers`                   | Superhuman's offline action queue (star, archive, etc.)                       |
| `bulk_actions`                | Bulk operation tracking                                                       |
| `sync`                        | Sync state tokens                                                             |
| `migration_versions`          | Schema migration history                                                      |
| `activity_feed`               | Activity feed entries                                                         |
| `agent_sessions`              | Superhuman AI agent conversation sessions                                     |
| `calendar_accounts`           | Linked calendar account sync tokens                                           |
| `outlook_calendar_sync`       | Outlook calendar sync state                                                   |
| `outlook_calendar_categories` | Outlook category definitions                                                  |


---

## ID Scheme

- **Thread IDs**: 16-character hex strings (e.g. `19d972a446fd217e`)
- **Message IDs**: 16-character hex strings, unique across all messages
- **Label IDs**: Either system names (`INBOX`, `SENT`) or `Label_N` for user labels
- **Contact IDs**: Opaque text strings
- **List IDs**: System names, `Label_N`, or `SH_`* for Superhuman virtual folders

The first message in a thread often shares the same ID as the thread itself.

## Timestamps

- `messages.timestamp`: Unix epoch in **milliseconds**
- `events.start_time` / `end_time`: Unix epoch in **milliseconds**
- Message JSON `date` field: ISO 8601 string (e.g. `2026-04-21T04:29:35.000Z`)
- `threads.sort`: Opaque integer sort key (higher = more recent, roughly correlated with timestamp)

