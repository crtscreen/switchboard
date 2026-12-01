import sqlite3
import unittest
from switchboard.store import ROOM_LIMIT, Store


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)

    def test_account_lifecycle(self):
        self.store.add_user("alice", "key", True)
        self.assertTrue(self.store.user("alice")["admin"])
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.add_user("alice", "other-key")
        self.store.disable("alice")
        self.assertTrue(self.store.user("alice")["disabled"])
        self.store.set_key("alice", "new-key")
        self.assertEqual(self.store.user("alice")["public_key"], "new-key")
        self.store.disable("alice", False)
        self.assertFalse(self.store.user("alice")["disabled"])

        def test_create_room_respects_limit(self):
            for index in range(ROOM_LIMIT - 1):
                self.store.create_room(f"room{index}")

            self.assertIsNotNone(self.store.room("room0"))
            self.store.create_room("room0")
            self.assertEqual(self.store.room_count(), ROOM_LIMIT)
            with self.assertRaisesRegex(ValueError, "already has"):
                self.store.create_room("overflow")