"""Domain model objects for the Superhuman mail database.

All models are frozen dataclasses — immutable and hashable.
No database or I/O coupling; these are pure value objects
constructed by the store layer.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Address:
    email: str
    name: str = ""

    def __str__(self) -> str:
        if self.name:
            return f"{self.name} <{self.email}>"
        return self.email


@dataclass(frozen=True)
class Attachment:
    name: str
    type: str
    size: int
    attachment_id: str = ""


@dataclass(frozen=True)
class Label:
    id: str
    name: str
    slug: str = ""
    type: str = ""  # "system" | "user"

    @property
    def is_system(self) -> bool:
        return self.type == "system"


@dataclass(frozen=True)
class Message:
    id: str
    thread_id: str
    subject: str
    sender: Address
    to: tuple[Address, ...]
    cc: tuple[Address, ...]
    bcc: tuple[Address, ...]
    date: datetime
    snippet: str
    attachments: tuple[Attachment, ...]
    label_ids: tuple[str, ...]
    size: int = 0
    is_sent: bool = False
    reply_to: tuple[Address, ...] = ()
    rfc822_id: str = ""


@dataclass(frozen=True)
class Thread:
    id: str
    subject: str
    messages: tuple[Message, ...]
    has_attachments: bool
    body_text: str | None = None

    @property
    def short_id(self) -> str:
        return self.id[:8]

    @property
    def latest_date(self) -> datetime | None:
        if not self.messages:
            return None
        return max(m.date for m in self.messages)

    @property
    def oldest_date(self) -> datetime | None:
        if not self.messages:
            return None
        return min(m.date for m in self.messages)

    @property
    def label_ids(self) -> tuple[str, ...]:
        seen: set[str] = set()
        out: list[str] = []
        for m in self.messages:
            for lid in m.label_ids:
                if lid not in seen:
                    seen.add(lid)
                    out.append(lid)
        return tuple(out)

    @property
    def participants(self) -> tuple[Address, ...]:
        seen: set[str] = set()
        out: list[Address] = []
        for m in self.messages:
            for addr in (m.sender, *m.to, *m.cc):
                if addr.email not in seen:
                    seen.add(addr.email)
                    out.append(addr)
        return tuple(out)

    @property
    def message_count(self) -> int:
        return len(self.messages)


@dataclass(frozen=True)
class Contact:
    email: str
    name: str = ""
    score: float = 0.0
    likely_non_person: bool = False


@dataclass(frozen=True)
class Event:
    calendar_id: str
    google_id: str
    summary: str
    start_time: datetime
    end_time: datetime | None
    all_day: bool
    description: str = ""
    ical_id: str = ""


@dataclass(frozen=True)
class Profile:
    email: str
    name: str = ""
    bio: str = ""
    location: str = ""
    avatar: str = ""
    timezone: str = ""


@dataclass(frozen=True)
class SplitInbox:
    id: str
    name: str
    query: str
    gmail_query: str = ""
    type: str = "custom"
    is_disabled: bool = False
    notify_ios: bool = False
