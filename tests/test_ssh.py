"""Real SSH handshakes on ephemeral loopback ports, using temporary keys."""
import re
import asyncio
import unittest
import asyncssh
from switchboard.chat import Chat
from switchboard.server import listen
from switchboard.store import Store


class SSHTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.store = Store(":memory:")
        self.addCleanup(self.store.close)
        self.key = asyncssh.generate_private_key("ssh-ed25519")
        self.host_key = asyncssh.generate_private_key("ssh-ed25519")
        self.store.add_user("alice", self.key.export_public_key().decode().strip(), True)
        self.chat = Chat(self.store)
        self.server = await listen(self.chat, "127.0.0.1", 0, self.host_key)
        self.addAsyncCleanup(self.stop_server)
        self.port = self.server.get_port()

    async def stop_server(self):
        self.server.close()
        await self.server.wait_closed()

    async def connect(self, key=None, username="alice"):
        conn = await asyncssh.connect(
            "127.0.0.1", self.port, username=username,
            client_keys=[key or self.key], agent_path=None,
            known_hosts=([self.host_key.convert_to_public()], [], []),
        )
        self.addAsyncCleanup(conn.wait_closed)
        self.addCleanup(conn.close)
        return conn

    async def read_until(self, process, needle):
        async with asyncio.timeout(3):
            output = ""
            while needle not in output:
                chunk = await process.stdout.read(4096)
                if not chunk:
                    self.fail(f"EOF waiting for {needle!r}: {output!r}")
                output += chunk
            return output

    async def test_login_echo_quit(self):
        conn = await self.connect()
        proc = await conn.create_process(term_type="xterm")
        await self.read_until(proc, "SWITCHBOARD")
        proc.stdin.write("hello\n")
        await self.read_until(proc, "alice: hello")
        proc.stdin.write("/quit\n")
        await asyncio.wait_for(proc.wait_closed(), 3)

    async def test_wrong_key_and_disabled_account(self):
        with self.assertRaises(asyncssh.PermissionDenied):
            await self.connect(asyncssh.generate_private_key("ssh-ed25519"))
        self.store.disable("alice")
        with self.assertRaises(asyncssh.PermissionDenied):
            await self.connect()

    async def test_no_exec_sftp_or_forwarding(self):
        conn = await self.connect()
        with self.assertRaises(asyncssh.ChannelOpenError):
            await conn.create_process("id")
        with self.assertRaises(asyncssh.ChannelOpenError):
            await conn.create_process(subsystem="sftp")
        with self.assertRaises(asyncssh.ChannelOpenError):
            await conn.open_connection("127.0.0.1", 80)
        with self.assertRaises(asyncssh.ChannelListenError):
            await conn.create_server(lambda: None, "127.0.0.1", 0)

    async def test_requires_terminal(self):
        conn = await self.connect()
        with self.assertRaises(asyncssh.ChannelOpenError):
            await conn.create_process()

    async def test_two_real_sessions(self):
        self.store.add_user("bob", self.key.export_public_key().decode().strip())
        alice = await self.connect()
        bob = await self.connect(username="bob")
        a = await alice.create_process(term_type="xterm")
        b = await bob.create_process(term_type="xterm")
        await self.read_until(b, "SWITCHBOARD")
        a.stdin.write("hello bob\n")
        await self.read_until(b, "alice: hello bob")
        bob.close()
        await bob.wait_closed()
        await self.read_until(a, "bob left")

    async def test_pin_from_transcript(self):
        conn = await self.connect()
        proc = await conn.create_process(term_type="xterm")
        await self.read_until(proc, "--- live chat ---")
        proc.stdin.write("keep this\n")
        output = await self.read_until(proc, "alice: keep this")
        match = re.search(r"\[#(\d+)\] alice: keep this", output)
        self.assertIsNotNone(match)
        message_id = match.group(1)

        proc.stdin.write(f"/pin #{message_id}\n")
        await self.read_until(proc, f"pinned message [{message_id}]")
        proc.stdin.write("/pins\n")
        output = await self.read_until(proc, "--- end pins ---")
        self.assertIn(f"[#{message_id}] alice: keep this", output)
        self.assertRegex(output, r"pinned by alice at \d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2} UTC")

        proc.stdin.write(f"/unpin #{message_id}\n")
        await self.read_until(proc, f"unpinned message [{message_id}]")
        proc.stdin.write("/pins\n")
        await self.read_until(proc, "No pinned messages in this room.")

    async def test_choose_signup_name_and_log_in(self):
        password = "river-password"
        replies = iter([
            ["Bad Name"], ["alice"], ["river"],
            [password, "different-password"], [password, password],
        ])
        challenges = []

        class SignupClient(asyncssh.SSHClient):
            def kbdint_auth_requested(self):
                return ""

            def kbdint_challenge_received(self, name, instructions, lang, prompts):
                challenges.append((instructions, [echo for _, echo in prompts]))
                return next(replies)

        options = dict(
            client_keys=None, agent_path=None,
            known_hosts=([self.host_key.convert_to_public()], [], []),
        )
        async with asyncssh.connect(
            "127.0.0.1", self.port, username="_signup",
            client_factory=SignupClient, **options,
        ) as conn:
            proc = await conn.create_process(term_type="xterm")
            await self.read_until(proc, "Hello river!")

        self.assertEqual([echoes for _, echoes in challenges],
                         [[True], [True], [True], [False, False], [False, False]])
        self.assertIn("Invalid username.", challenges[1][0])
        self.assertIn("That username is taken.", challenges[2][0])
        self.assertIn("The passwords did not match.", challenges[4][0])
        self.assertIsNone(self.store.user("_signup"))
        self.assertTrue(self.store.user("alice")["admin"])

        async with asyncssh.connect(
            "127.0.0.1", self.port, username="river", password=password, **options,
        ) as conn:
            proc = await conn.create_process(term_type="xterm")
            await self.read_until(proc, "Hello river!")
