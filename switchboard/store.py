import sqlite3
from .util import text

HISTORY_LIMIT = 1000
ROOM_LIMIT = 32
MENTION_MODES = ("on", "off", "bell")
PIN_LIMIT = 10

class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=5)
        self.db.row_factory = sqlite3.Row
        self.db.create_function("casefold", 1, str.casefold, deterministic=True)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY,
                room TEXT NOT NULL,
                sender TEXT NOT NULL,
                body TEXT NOT NULL,
                action INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
            );
            CREATE INDEX IF NOT EXISTS messages_room_id ON messages(room,id);
            CREATE TABLE IF NOT EXISTS pinned_messages (
                room TEXT NOT NULL,
                message_id INTEGER NOT NULL,
                sender TEXT NOT NULL,
                body TEXT NOT NULL,
                action INTEGER NOT NULL DEFAULT 0,
                created TEXT NOT NULL,
                pinned_by TEXT NOT NULL,
                pinned_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (room, message_id)
            );
            CREATE TABLE IF NOT EXISTS rooms (
                name TEXT PRIMARY KEY,
                topic TEXT NOT NULL DEFAULT ''
            );
            INSERT OR IGNORE INTO rooms(name) VALUES ('lobby');
            CREATE TABLE IF NOT EXISTS users (
                name TEXT PRIMARY KEY,
                public_key TEXT NOT NULL,
                admin INTEGER NOT NULL DEFAULT 0,
                disabled INTEGER NOT NULL DEFAULT 0
            );
        """)

        # older database accs w no password
        columns = {row["name"] for row in self.db.execute("PRAGMA table_info(users)")}
        if "password_hash" not in columns:
            with self.db:
                self.db.execute("ALTER TABLE users ADD COLUMN password_hash TEXT")
        if "mention_mode" not in columns:
            with self.db:
                self.db.execute("ALTER TABLE users ADD COLUMN mention_mode TEXT NOT NULL DEFAULT 'on'")

    def user(self, username):
        return self.db.execute("SELECT * FROM users WHERE name=?", (username,)).fetchone()

    def add_user(self, username, public_key, admin=False, password_hash=None):
        if admin and password_hash:
            raise ValueError("Admin accounts use SSH keys only.")
        with self.db:
            self.db.execute(
                "INSERT INTO users(name,public_key,admin,password_hash) VALUES(?,?,?,?)",
                (username, public_key, int(admin), password_hash))

    def credential(self, user):
        return f"{user['public_key']}|{user['password_hash'] or ''}"

    def set_password(self, username, password_hash):
        user = self.user(username)
        if not user:
            raise ValueError("Unknown user.")
        if user["admin"]:
            raise ValueError("Admin accounts use SSH keys only.")
        with self.db:
            self.db.execute("UPDATE users SET password_hash=? WHERE name=?",
                            (password_hash, username))

    def users(self):
        return self.db.execute("SELECT * FROM users ORDER BY name").fetchall()

    def user_count(self):
        return self.db.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    def set_mention_mode(self, username, mode):
        if mode not in MENTION_MODES:
            raise ValueError("Choose on, off, or bell.")
        with self.db:
            cursor = self.db.execute("UPDATE users SET mention_mode=? WHERE name=?",
                                     (mode, username))
            if cursor.rowcount != 1:
                raise ValueError("Unknown user.")

    def set_key(self, username, public_key):
        if not self.user(username):
            raise ValueError("unknown user.")
        with self.db:
            self.db.execute("UPDATE users SET public_key=? WHERE name=?",
                            (public_key, username))

    def disable(self, username, disabled=True):
        if not self.user(username):
            raise ValueError("unknown user.")
        with self.db:
            self.db.execute("UPDATE users SET disabled=? WHERE name=?",
                            (int(disabled), username))

    def close(self):
        self.db.close()

    def rooms(self):
        return self.db.execute("SELECT * FROM rooms ORDER BY name").fetchall()

    def room(self, room):
        return self.db.execute("SELECT * FROM rooms WHERE name=?", (room,)).fetchone()

    def room_count(self):
        return self.db.execute("SELECT COUNT(*) FROM rooms").fetchone()[0]
    
    def create_room(self, room):
        if self.room(room):
            return
        if self.room_count() >= ROOM_LIMIT:
            raise ValueError("This server already has 32 rooms.")
        with self.db:
            self.db.execute("INSERT INTO rooms(name) VALUES(?)", (room,))

    def set_topic(self, room, topic):
        with self.db:
            self.db.execute("UPDATE rooms SET topic=? WHERE name=?", (topic, room))

    def save_message(self, room, sender, body, action=False):
        with self.db:
            cursor = self.db.execute(
                "INSERT INTO messages(room,sender,body,action) VALUES(?,?,?,?)",
                (room, sender, body, int(action)),
            )
            self.db.execute("""
                DELETE FROM messages WHERE room=? and id <=
                (SELECT id FROM messages WHERE room=? ORDER BY id DESC
                LIMIT 1 OFFSET ?)
            """, (room, room, HISTORY_LIMIT))
            record = self.db.execute(
                "SELECT * FROM messages WHERE id=?", (cursor.lastrowid,)).fetchone()
        return record

    def history(self, room, count=20):
        rows = self.db.execute(
            "SELECT * FROM messages WHERE room=? ORDER BY id DESC LIMIT ?",
            (room, count),
        ).fetchall()
        return list(reversed(rows))

    def search(self, room, query, count=20):
        query = text(query, 200).casefold()
        if not 1 <= count <= 100:
            raise ValueError("Choose a search count from 1 to 100.")
        rows = self.db.execute("""
            SELECT * FROM messages WHERE room=? AND instr(casefold(body), ?) > 0
            ORDER BY id DESC LIMIT ?
        """, (room, query, count)).fetchall()
        return list(reversed(rows))

    def pin_count(self, room):
        return self.db.execute("SELECT COUNT(*) FROM pinned_messages WHERE room=?",
                               (room,)).fetchone()[0]

    def pins(self, room):
        return self.db.execute("""
            SELECT message_id AS id, * FROM pinned_messages WHERE room=?
            ORDER BY pinned_at, message_id
        """, (room,)).fetchall()

    def pin_message(self, room, message_id, pinned_by):
        with self.db:
            if self.db.execute("SELECT 1 FROM pinned_messages WHERE room=? AND message_id=?",
                               (room, message_id)).fetchone():
                raise ValueError("That message is already pinned.")
            record = self.db.execute("SELECT * FROM messages WHERE room=? AND id=?",
                                     (room, message_id)).fetchone()
            if record is None:
                raise ValueError("No messages with that ID in this room.")
            if self.pin_count(room) >= PIN_LIMIT:
                raise ValueError(f"This room already has {PIN_LIMIT} pinned messages.")
            self.db.execute("""
                INSERT INTO pinned_messages
                    (room, message_id, sender, body, action, created, pinned_by, pinned_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """, (room, message_id, record["sender"], record["body"],
                  record["action"], record["created"], pinned_by))

    def unpin_message(self, room, message_id):
        with self.db:
            cursor = self.db.execute("DELETE FROM pinned_messages WHERE room=? AND message_id=?",
                                     (room, message_id))
            if cursor.rowcount != 1:
                raise ValueError("No pinned messages with that ID in this room.")

    def clear_history(self, room=None):
        with self.db:
            if room is None:
                cursor = self.db.execute("DELETE FROM messages")
                self.db.execute("DELETE FROM pinned_messages")
            else:
                cursor = self.db.execute("DELETE FROM messages WHERE room=?", (room,))
                self.db.execute("DELETE FROM pinned_messages WHERE room=?", (room,))
        return cursor.rowcount