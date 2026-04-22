#!/usr/bin/env python3.13
"""
Smoke tests for shmail — runs against the live Superhuman database.

Not unit tests with mocks; these verify that the real database on disk
is accessible, the schema hasn't changed in ways that break us, and
the library returns structurally valid objects.

Run:
    python3.13 tests.py
    python3.13 -m pytest tests.py -v   # if pytest is installed
"""

import unittest
from datetime import datetime, timezone

from shmail import (
    Mailbox,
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


class TestDatabaseLoad(unittest.TestCase):
    """Verify the database can be found and loaded."""

    def test_mailbox_opens(self):
        with Mailbox() as mb:
            self.assertGreater(mb.size_mb, 1.0)
            self.assertGreater(mb.load_time, 0)

    def test_stats_returns_expected_tables(self):
        with Mailbox() as mb:
            stats = mb.stats()
            for table in ("threads", "messages", "contacts", "labels",
                          "events", "thread_search", "lists", "list_ids"):
                self.assertIn(table, stats, f"Missing table: {table}")

    def test_stats_tables_nonempty(self):
        with Mailbox() as mb:
            stats = mb.stats()
            for table in ("threads", "messages", "contacts", "labels"):
                self.assertGreater(stats[table], 0, f"Table {table} is empty")

    def test_schema_returns_sql(self):
        with Mailbox() as mb:
            schema = mb.schema()
            self.assertGreater(len(schema), 0)
            self.assertTrue(any("threads" in s for s in schema))
            self.assertTrue(any("thread_search" in s for s in schema))


class TestThreads(unittest.TestCase):
    """Verify thread listing and retrieval."""

    def test_inbox_returns_threads(self):
        with Mailbox() as mb:
            threads = mb.inbox(5)
            self.assertGreater(len(threads), 0)
            self.assertLessEqual(len(threads), 5)

    def test_thread_structure(self):
        with Mailbox() as mb:
            threads = mb.inbox(1)
            t = threads[0]
            self.assertIsInstance(t, Thread)
            self.assertTrue(len(t.id) > 0)
            self.assertTrue(len(t.subject) > 0 or t.subject == "(no subject)")
            self.assertGreater(t.message_count, 0)
            self.assertIsInstance(t.messages, tuple)

    def test_message_structure(self):
        with Mailbox() as mb:
            threads = mb.inbox(1)
            msg = threads[0].messages[0]
            self.assertIsInstance(msg, Message)
            self.assertTrue(len(msg.id) > 0)
            self.assertIsInstance(msg.sender, Address)
            self.assertIn("@", msg.sender.email)
            self.assertIsInstance(msg.date, datetime)
            self.assertIsNotNone(msg.date.tzinfo)
            self.assertIsInstance(msg.to, tuple)
            self.assertIsInstance(msg.cc, tuple)
            self.assertIsInstance(msg.attachments, tuple)
            self.assertIsInstance(msg.label_ids, tuple)

    def test_thread_computed_properties(self):
        with Mailbox() as mb:
            threads = mb.inbox(5)
            for t in threads:
                self.assertEqual(len(t.short_id), 8)
                self.assertIsInstance(t.latest_date, datetime)
                self.assertIsInstance(t.oldest_date, datetime)
                self.assertLessEqual(t.oldest_date, t.latest_date)
                self.assertIsInstance(t.participants, tuple)
                self.assertGreater(len(t.participants), 0)
                self.assertIsInstance(t.label_ids, tuple)

    def test_sent_returns_threads(self):
        with Mailbox() as mb:
            threads = mb.sent(3)
            self.assertGreater(len(threads), 0)

    def test_thread_body_text_present(self):
        with Mailbox() as mb:
            threads = mb.inbox(5)
            has_body = any(t.body_text and len(t.body_text) > 0 for t in threads)
            self.assertTrue(has_body, "No threads had body_text from the FTS index")


class TestThreadLookup(unittest.TestCase):
    """Verify single-thread retrieval by ID and prefix."""

    def test_lookup_by_full_id(self):
        with Mailbox() as mb:
            threads = mb.inbox(1)
            full_id = threads[0].id
            t = mb.thread(full_id)
            self.assertIsNotNone(t)
            self.assertEqual(t.id, full_id)

    def test_lookup_by_prefix(self):
        with Mailbox() as mb:
            threads = mb.inbox(1)
            prefix = threads[0].short_id
            t = mb.thread(prefix)
            self.assertIsNotNone(t)
            self.assertTrue(t.id.startswith(prefix))

    def test_lookup_nonexistent(self):
        with Mailbox() as mb:
            t = mb.thread("0000000000000000")
            self.assertIsNone(t)


class TestSearch(unittest.TestCase):
    """Verify FTS search returns valid results."""

    def test_search_returns_threads(self):
        with Mailbox() as mb:
            # Search for a term that should exist in any mailbox
            threads = mb.search("the", limit=3)
            self.assertGreater(len(threads), 0)

    def test_search_result_structure(self):
        with Mailbox() as mb:
            threads = mb.search("the", limit=1)
            t = threads[0]
            self.assertIsInstance(t, Thread)
            self.assertGreater(t.message_count, 0)

    def test_search_empty_query(self):
        with Mailbox() as mb:
            threads = mb.search("xyzzy_nonexistent_term_12345")
            self.assertEqual(len(threads), 0)


class TestContacts(unittest.TestCase):
    """Verify contact listing."""

    def test_contacts_returns_list(self):
        with Mailbox() as mb:
            contacts = mb.contacts(10)
            self.assertGreater(len(contacts), 0)
            self.assertLessEqual(len(contacts), 10)

    def test_contact_structure(self):
        with Mailbox() as mb:
            contacts = mb.contacts(1)
            c = contacts[0]
            self.assertIsInstance(c, Contact)
            self.assertIn("@", c.email)
            self.assertTrue(len(c.name) > 0)
            self.assertIsInstance(c.score, float)
            self.assertGreater(c.score, 0)

    def test_contact_search(self):
        with Mailbox() as mb:
            # Search for the mailbox owner — should always exist
            all_contacts = mb.contacts(1)
            name_fragment = all_contacts[0].name.split()[0]
            results = mb.contact_search(name_fragment)
            self.assertGreater(len(results), 0)


class TestLabels(unittest.TestCase):
    """Verify label listing."""

    def test_labels_returns_list(self):
        with Mailbox() as mb:
            labels = mb.labels
            self.assertGreater(len(labels), 0)

    def test_system_labels_present(self):
        with Mailbox() as mb:
            label_ids = {l.id for l in mb.labels}
            for expected in ("INBOX", "SENT", "DRAFT", "TRASH", "SPAM", "STARRED"):
                self.assertIn(expected, label_ids, f"Missing system label: {expected}")

    def test_label_structure(self):
        with Mailbox() as mb:
            label = mb.labels[0]
            self.assertIsInstance(label, Label)
            self.assertTrue(len(label.id) > 0)
            self.assertTrue(len(label.name) > 0)
            self.assertIn(label.type, ("system", "user", ""))


class TestSplitInboxes(unittest.TestCase):
    """Verify split inbox access."""

    def test_split_inboxes_returns_list(self):
        with Mailbox() as mb:
            splits = mb.split_inboxes
            self.assertIsInstance(splits, list)
            # Could be empty if user has no splits configured, but
            # we at least verify the call succeeds and returns the right type

    def test_split_inbox_structure(self):
        with Mailbox() as mb:
            splits = mb.split_inboxes
            if not splits:
                self.skipTest("No split inboxes configured")
            s = splits[0]
            self.assertIsInstance(s, SplitInbox)
            self.assertTrue(len(s.id) > 0)
            self.assertTrue(len(s.name) > 0)
            self.assertIn(s.type, ("custom", "vip", "team", "shared", "calendar", "news"))
            self.assertIsInstance(s.is_disabled, bool)

    def test_split_inbox_threads(self):
        with Mailbox() as mb:
            splits = mb.split_inboxes
            active = [s for s in splits if not s.is_disabled]
            if not active:
                self.skipTest("No active split inboxes")
            # Find a split with threads
            for s in active:
                threads = mb.split_inbox_threads(s, limit=3)
                if threads:
                    self.assertIsInstance(threads[0], Thread)
                    return
            # All active splits are empty — that's fine, not a failure
            self.skipTest("All active split inboxes are empty")


class TestEvents(unittest.TestCase):
    """Verify event listing."""

    def test_events_returns_list(self):
        with Mailbox() as mb:
            events = mb.events(limit=5)
            self.assertIsInstance(events, list)

    def test_event_structure(self):
        with Mailbox() as mb:
            start = datetime(2026, 1, 1, tzinfo=timezone.utc)
            events = mb.events(start=start, limit=5)
            if not events:
                self.skipTest("No events in database after 2026-01-01")
            e = events[0]
            self.assertIsInstance(e, Event)
            self.assertIsInstance(e.summary, str)
            self.assertIsInstance(e.start_time, datetime)
            self.assertIsNotNone(e.start_time.tzinfo)
            self.assertIsInstance(e.all_day, bool)
            self.assertGreater(e.start_time.year, 2000)


class TestProfiles(unittest.TestCase):
    """Verify profile lookups."""

    def test_profile_found(self):
        with Mailbox() as mb:
            # Use a known contact to look up
            contacts = mb.contacts(5)
            for c in contacts:
                profile = mb.profile(c.email)
                if profile:
                    self.assertIsInstance(profile, Profile)
                    self.assertEqual(profile.email, c.email)
                    return
            self.skipTest("No profiles found for top contacts")

    def test_profile_not_found(self):
        with Mailbox() as mb:
            profile = mb.profile("nobody_at_all_12345@nonexistent.example")
            self.assertIsNone(profile)


class TestRawSQL(unittest.TestCase):
    """Verify the raw SQL escape hatch works."""

    def test_raw_query(self):
        with Mailbox() as mb:
            cur = mb.execute("SELECT count(*) FROM threads")
            row = cur.fetchone()
            self.assertIsNotNone(row)
            self.assertGreater(row[0], 0)


if __name__ == "__main__":
    unittest.main()
