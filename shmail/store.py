"""Low-level access to the Superhuman SQLite database.

SuperhumanStore is the only module that knows about SQL, JSON parsing,
and the on-disk file format. It returns domain model objects exclusively.
"""

from __future__ import annotations

import json
import sqlite3
import time
import sys
from datetime import datetime, timezone
from pathlib import Path

from shmail.models import (
    Address,
    Attachment,
    Contact,
    Event,
    Label,
    Message,
    Profile,
    SplitInbox,
    Thread,
)

_SUPERHUMAN_BASE = Path.home() / "Library" / "Application Support" / "Superhuman"
_DEFAULT_DB_PATH = _SUPERHUMAN_BASE / "File System" / "001" / "t" / "00" / "00000001"
_HEADER_OFFSET = 4096


class SuperhumanStore:
    """Read-only access to the Superhuman local mail database."""

    def __init__(self, path: Path | None = None):
        path = path or _DEFAULT_DB_PATH
        t0 = time.time()
        with open(path, "rb") as f:
            f.seek(_HEADER_OFFSET)
            data = f.read()
        self._conn = sqlite3.connect(":memory:")
        self._conn.deserialize(data)
        self._load_time = time.time() - t0
        self._size_mb = len(data) / (1024 * 1024)

    @property
    def load_time(self) -> float:
        return self._load_time

    @property
    def size_mb(self) -> float:
        return self._size_mb

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Threads & messages
    # ------------------------------------------------------------------

    def get_thread(self, thread_id: str) -> Thread | None:
        row = self._conn.execute(
            "SELECT json, has_attachments FROM threads WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        if not row or not row[0]:
            return None
        body = self._conn.execute(
            "SELECT content FROM thread_search WHERE thread_id = ?",
            (thread_id,),
        ).fetchone()
        return self._parse_thread(row[0], bool(row[1]), body[0] if body else None)

    def resolve_thread_id(self, prefix: str) -> str | None:
        prefix = prefix.strip().lower()
        rows = self._conn.execute(
            "SELECT thread_id FROM threads WHERE lower(thread_id) LIKE ? || '%'",
            (prefix,),
        ).fetchall()
        if len(rows) == 0:
            return None
        if len(rows) == 1:
            return rows[0][0]
        exact = [r[0] for r in rows if r[0].lower() == prefix]
        if exact:
            return exact[0]
        return None

    def list_threads(
        self, *, label: str | None = "INBOX", limit: int = 20
    ) -> list[Thread]:
        if label:
            rows = self._conn.execute(
                """
                SELECT t.json, t.has_attachments, ts.content, MAX(m.timestamp) as latest
                FROM threads t
                JOIN thread_search ts ON ts.thread_id = t.thread_id
                JOIN messages m ON m.thread_id = t.thread_id
                WHERE ts.labels LIKE '%' || ? || '%'
                GROUP BY t.thread_id
                ORDER BY latest DESC
                LIMIT ?
                """,
                (label.lower(), limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT t.json, t.has_attachments, ts.content, MAX(m.timestamp) as latest
                FROM threads t
                JOIN thread_search ts ON ts.thread_id = t.thread_id
                JOIN messages m ON m.thread_id = t.thread_id
                GROUP BY t.thread_id
                ORDER BY latest DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [self._parse_thread(r[0], bool(r[1]), r[2]) for r in rows if r[0]]

    def list_threads_by_list(self, list_id: str, *, limit: int = 20) -> list[Thread]:
        rows = self._conn.execute(
            """
            SELECT t.json, t.has_attachments, ts.content, li.sort
            FROM list_ids li
            JOIN threads t ON t.thread_id = li.thread_id
            LEFT JOIN thread_search ts ON ts.thread_id = t.thread_id
            WHERE li.list_id = ?
            ORDER BY li.sort DESC
            LIMIT ?
            """,
            (list_id, limit),
        ).fetchall()
        return [self._parse_thread(r[0], bool(r[1]), r[2]) for r in rows if r[0]]

    def search_threads(self, query: str, *, limit: int = 20) -> list[Thread]:
        rows = self._conn.execute(
            """
            SELECT t.json, t.has_attachments, ts.content,
                   (SELECT MAX(m.timestamp) FROM messages m WHERE m.thread_id = t.thread_id) as latest
            FROM thread_search ts
            JOIN threads t ON t.thread_id = ts.thread_id
            WHERE thread_search MATCH ?
            ORDER BY latest DESC
            LIMIT ?
            """,
            (query, limit),
        ).fetchall()
        return [self._parse_thread(r[0], bool(r[1]), r[2]) for r in rows if r[0]]

    # ------------------------------------------------------------------
    # Contacts
    # ------------------------------------------------------------------

    def list_contacts(self, *, limit: int = 30) -> list[Contact]:
        rows = self._conn.execute(
            """
            SELECT email, name, score, likely_non_person
            FROM contacts
            WHERE name IS NOT NULL AND name != ''
            ORDER BY score DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return [
            Contact(
                email=r[0],
                name=r[1] or "",
                score=r[2] or 0.0,
                likely_non_person=bool(r[3]),
            )
            for r in rows
        ]

    def search_contacts(self, query: str) -> list[Contact]:
        pattern = f"%{query}%"
        rows = self._conn.execute(
            """
            SELECT email, name, score, likely_non_person
            FROM contacts
            WHERE name LIKE ? OR email LIKE ?
            ORDER BY score DESC
            LIMIT 50
            """,
            (pattern, pattern),
        ).fetchall()
        return [
            Contact(
                email=r[0],
                name=r[1] or "",
                score=r[2] or 0.0,
                likely_non_person=bool(r[3]),
            )
            for r in rows
        ]

    # ------------------------------------------------------------------
    # Labels
    # ------------------------------------------------------------------

    def list_labels(self) -> list[Label]:
        rows = self._conn.execute(
            "SELECT id, name, slug, type FROM labels ORDER BY type, name"
        ).fetchall()
        return [Label(id=r[0], name=r[1], slug=r[2] or "", type=r[3] or "") for r in rows]

    # ------------------------------------------------------------------
    # Split inboxes
    # ------------------------------------------------------------------

    def list_split_inboxes(self) -> list[SplitInbox]:
        row = self._conn.execute(
            "SELECT json FROM general WHERE key = 'settings'"
        ).fetchone()
        if not row or not row[0]:
            return []
        settings = json.loads(row[0])
        splits = settings.get("splitInboxes", [])
        return [
            SplitInbox(
                id=s["id"],
                name=s.get("matcher", {}).get("name", ""),
                query=s.get("matcher", {}).get("query", ""),
                gmail_query=s.get("matcher", {}).get("gmailQuery", ""),
                type=s.get("type", "custom"),
                is_disabled=s.get("isDisabled", False),
                notify_ios=s.get("notifyIOS", False),
            )
            for s in splits
        ]

    def split_inbox_thread_count(self, split_id: str) -> int:
        row = self._conn.execute(
            "SELECT count(*) FROM list_ids WHERE list_id = ?", (split_id,)
        ).fetchone()
        return row[0] if row else 0

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def list_events(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        *,
        limit: int = 50,
    ) -> list[Event]:
        params: list = []
        clauses = ["is_deleted = 0"]
        if start:
            clauses.append("end_time >= ?")
            params.append(int(start.timestamp() * 1000))
        if end:
            clauses.append("start_time <= ?")
            params.append(int(end.timestamp() * 1000))
        where = " AND ".join(clauses)
        rows = self._conn.execute(
            f"""
            SELECT calendar_id, google_id, summary, start_time, end_time,
                   all_day, description, ical_id
            FROM events
            WHERE {where}
            ORDER BY start_time
            LIMIT ?
            """,
            (*params, limit),
        ).fetchall()
        return [self._parse_event(r) for r in rows]

    # ------------------------------------------------------------------
    # Profiles
    # ------------------------------------------------------------------

    def get_profile(self, email: str) -> Profile | None:
        row = self._conn.execute(
            "SELECT email, insights FROM profiles WHERE email = ?", (email,)
        ).fetchone()
        if not row:
            return None
        return self._parse_profile(row)

    # ------------------------------------------------------------------
    # Raw SQL escape hatch
    # ------------------------------------------------------------------

    def execute(self, sql: str, params: tuple = ()) -> sqlite3.Cursor:
        return self._conn.execute(sql, params)

    # ------------------------------------------------------------------
    # Table stats
    # ------------------------------------------------------------------

    def table_stats(self) -> dict[str, int]:
        tables = [
            r[0]
            for r in self._conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'thread_search_%' ORDER BY name"
            ).fetchall()
        ]
        return {
            t: self._conn.execute(f"SELECT count(*) FROM [{t}]").fetchone()[0]
            for t in tables
        }

    def schema(self) -> list[str]:
        rows = self._conn.execute(
            "SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type, name"
        ).fetchall()
        return [r[0] for r in rows]

    # ------------------------------------------------------------------
    # Internal parsing helpers
    # ------------------------------------------------------------------

    def _parse_thread(
        self, thread_json: str, has_attachments: bool, body_text: str | None
    ) -> Thread:
        d = json.loads(thread_json)
        raw_msgs = d.get("messages", [])
        messages = tuple(self._parse_message(m) for m in raw_msgs)
        subject = messages[0].subject if messages else "(no subject)"
        return Thread(
            id=d["id"],
            subject=subject,
            messages=messages,
            has_attachments=has_attachments,
            body_text=body_text,
        )

    def _parse_message(self, m: dict) -> Message:
        return Message(
            id=m.get("id", ""),
            thread_id=m.get("threadId", ""),
            subject=m.get("subject", ""),
            sender=self._parse_address(m.get("from", {})),
            to=tuple(self._parse_address(a) for a in m.get("to", [])),
            cc=tuple(self._parse_address(a) for a in m.get("cc", [])),
            bcc=tuple(self._parse_address(a) for a in m.get("bcc", [])),
            date=self._parse_date(m.get("date", "")),
            snippet=m.get("snippet", ""),
            attachments=tuple(self._parse_attachment(a) for a in m.get("attachments", [])),
            label_ids=tuple(m.get("labelIds", [])),
            size=m.get("size", 0),
            is_sent="SENT" in m.get("labelIds", []),
            reply_to=tuple(self._parse_address(a) for a in m.get("replyTo", [])),
            rfc822_id=m.get("rfc822Id", ""),
        )

    @staticmethod
    def _parse_address(d: dict | str) -> Address:
        if isinstance(d, str):
            return Address(email=d)
        return Address(
            email=d.get("email", ""),
            name=d.get("name") or d.get("rawName") or "",
        )

    @staticmethod
    def _parse_attachment(d: dict) -> Attachment:
        return Attachment(
            name=d.get("name") or d.get("filename") or "unnamed",
            type=d.get("type", ""),
            size=d.get("size", 0),
            attachment_id=d.get("attachmentId", ""),
        )

    @staticmethod
    def _parse_date(s: str) -> datetime:
        if not s:
            return datetime(1970, 1, 1, tzinfo=timezone.utc)
        try:
            return datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return datetime(1970, 1, 1, tzinfo=timezone.utc)

    @staticmethod
    def _parse_event(row: tuple) -> Event:
        start_ms = row[3]
        end_ms = row[4]
        return Event(
            calendar_id=row[0],
            google_id=row[1],
            summary=row[2] or "",
            start_time=datetime.fromtimestamp(start_ms / 1000, tz=timezone.utc),
            end_time=datetime.fromtimestamp(end_ms / 1000, tz=timezone.utc) if end_ms else None,
            all_day=bool(row[5]),
            description=row[6] or "",
            ical_id=row[7] or "",
        )

    @staticmethod
    def _parse_profile(row: tuple) -> Profile:
        email = row[0]
        insights = json.loads(row[1]) if row[1] else {}
        return Profile(
            email=email,
            name=insights.get("name", ""),
            bio=insights.get("bio", ""),
            location=insights.get("location", ""),
            avatar=insights.get("avatar", ""),
            timezone=insights.get("timeZone", ""),
        )
