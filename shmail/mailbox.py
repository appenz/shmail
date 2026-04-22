"""High-level facade for querying the Superhuman mail database.

Mailbox is the primary public API. It wraps SuperhumanStore and provides
a clean, Pythonic interface for common operations.

Usage:
    from shmail import Mailbox

    mb = Mailbox()
    for t in mb.inbox(10):
        print(t.short_id, t.subject, t.latest_date)
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from shmail.models import Contact, Event, Label, Profile, SplitInbox, Thread
from shmail.store import SuperhumanStore


class Mailbox:
    """Read-only access to a Superhuman mailbox."""

    def __init__(self, path: Path | None = None):
        self._store = SuperhumanStore(path)

    def close(self) -> None:
        self._store.close()

    def __enter__(self) -> "Mailbox":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def load_time(self) -> float:
        return self._store.load_time

    @property
    def size_mb(self) -> float:
        return self._store.size_mb

    # ------------------------------------------------------------------
    # Threads
    # ------------------------------------------------------------------

    def inbox(self, limit: int = 20) -> list[Thread]:
        return self._store.list_threads(label="INBOX", limit=limit)

    def sent(self, limit: int = 20) -> list[Thread]:
        return self._store.list_threads(label="SENT", limit=limit)

    def starred(self, limit: int = 20) -> list[Thread]:
        return self._store.list_threads(label="STARRED", limit=limit)

    def search(self, query: str, limit: int = 20) -> list[Thread]:
        return self._store.search_threads(query, limit=limit)

    def thread(self, id_or_prefix: str) -> Thread | None:
        full_id = self._store.resolve_thread_id(id_or_prefix)
        if not full_id:
            return None
        return self._store.get_thread(full_id)

    # ------------------------------------------------------------------
    # Contacts
    # ------------------------------------------------------------------

    def contacts(self, limit: int = 30) -> list[Contact]:
        return self._store.list_contacts(limit=limit)

    def contact_search(self, query: str) -> list[Contact]:
        return self._store.search_contacts(query)

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------

    @property
    def labels(self) -> list[Label]:
        return self._store.list_labels()

    # ------------------------------------------------------------------
    # Split inboxes
    # ------------------------------------------------------------------

    @property
    def split_inboxes(self) -> list[SplitInbox]:
        return self._store.list_split_inboxes()

    def split_inbox_threads(self, split: SplitInbox | str, limit: int = 20) -> list[Thread]:
        split_id = split.id if isinstance(split, SplitInbox) else split
        return self._store.list_threads_by_list(split_id, limit=limit)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def events(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
    ) -> list[Event]:
        return self._store.list_events(start, end, limit=limit)

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------

    def profile(self, email: str) -> Profile | None:
        return self._store.get_profile(email)

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------

    def stats(self) -> dict[str, int]:
        return self._store.table_stats()

    def schema(self) -> list[str]:
        return self._store.schema()

    # ------------------------------------------------------------------
    # Raw SQL
    # ------------------------------------------------------------------

    def execute(self, sql: str, params: tuple = ()):
        return self._store.execute(sql, params)
