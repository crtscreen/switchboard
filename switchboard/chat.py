from collections.abc import Callable
from dataclasses import dataclass
import time
from .limits import Bucket
from .util import text
from . import rooms, history, social, moderation, mentions, pins


@dataclass(frozen=True)
class Command:
    handler: Callable
    description: str
    admin: bool = False


class Chat:
    def __init__(self, store):
        self.store = store
        self.peers = {}
        self.connections = set()
        self.commands = {}
        self.register("help", self.help, "/help - show commands")
        self.register("clear", self.clear, "/clear - clear your terminal")
        self.register("who", self.who, "/who - list connected members")
        self.register("q", self.quit, "/q - disconnect")
        self.register("quit", self.quit, "/quit - disconnect")

        rooms.install(self)
        history.install(self)
        social.install(self)
        moderation.install(self)
        mentions.install(self)
        pins.install(self)

    def register(self, name, handler, description, admin=False):
        self.commands[name] = Command(handler, description, admin)

    @staticmethod
    def require_admin(peer):
        if not peer.is_admin:
            raise ValueError("Admin command.")

    def connect(self, peer):
        user = self.store.user(peer.name)
        if not user or user["disabled"]:
            raise ValueError("account unavailable.")
        if self.store.credential(user) != peer.authorized_key:
            raise ValueError("account changed. please reconnect.")
        if peer.name in self.peers:
            raise ValueError("this account is already connected!")
        if len(self.peers) >= 64:
            raise ValueError("The server is full, sorry! Try again later.")
        peer.bucket = Bucket()
        peer.last_active = time.monotonic()
        peer.is_admin = bool(user["admin"])
        peer.mention_mode = user["mention_mode"]
        peer.away = ""
        peer.room = "lobby"
        self.peers[peer.name] = peer
        peer.send("\x1b[1;36mSWITCHBOARD\x1b[0m")
        peer.send(f"Hello {peer.name}! You are currently in #lobby.")
        peer.send("You're connected! Type /help for commands.")
        rooms.show_room(self, peer)
        self.broadcast(peer.room, f"* {peer.name} joined.")

    def disconnect(self, peer):
        if self.peers.get(peer.name) is peer:
            del self.peers[peer.name]
            self.broadcast(peer.room, f"* {peer.name} left.")

    def broadcast(self, room, message):
        for target in list(self.peers.values()):
            if target.room == room:
                target.send(message)

    def say(self, peer, message, action=False):
        record = self.store.save_message(peer.room, peer.name, message, action)
        rendered = history.render(record)
        mentioned = mentions.usernames(message)
        for target in list(self.peers.values()):
            if target.room == peer.room:
                target.send(mentions.render(target, rendered, peer.name, live=True)
                            if target.name in mentioned else rendered)

    def handle(self, peer, line):
        if not line.strip() or self.peers.get(peer.name) is not peer:
            return
        try:
            user = self.store.user(peer.name)
            if not user or user["disabled"]:
                peer.close("Account disabled.")
                return
            if self.store.credential(user) != peer.authorized_key:
                peer.close("Account changed. Please reconnect.")
                return
            peer.is_admin = bool(user["admin"])
            if line.strip() == "/q":
                self.quit(peer, "")
                return
            if not peer.bucket.allow():
                peer.close("Too many lines. Wait a bit, then reconnect.")
                return
            peer.last_active = time.monotonic()
            line = text(line)
            if line.startswith("/"):
                command, _, argument = line[1:].partition(" ")
                entry = self.commands.get(command.lower())
                if not entry:
                    raise ValueError("Unknown command. Type /help.")
                if entry.admin:
                    self.require_admin(peer)
                entry.handler(peer, argument.strip())
            else:
                self.say(peer, line)
        except ValueError as exc:
            peer.send(f"! {exc}")

    def clear(self, peer, argument):
        peer.send("\x1b[2J\x1b[H")
        peer.send(f"SWITCHBOARD | #{peer.room} | /help")

    def tick(self):
        now = time.monotonic()
        for peer in list(self.peers.values()):
            user = self.store.user(peer.name)
            if not user or user["disabled"] or self.store.credential(user) != peer.authorized_key:
                peer.close("Account changed. Please reconnect.")
            elif now - peer.last_active >= 3600:
                peer.close("Disconnected after one hour of inactivity.")

    def help(self, peer, argument):
        for entry in self.commands.values():
            if peer.is_admin or not entry.admin:
                peer.send(entry.description)

    def who(self, peer, argument):
        now = time.monotonic()
        members = []
        for member in sorted(self.peers.values(), key=lambda member: member.name):
            idle = max(0, int((now - member.last_active) // 60))
            status = f"away: {member.away}; " if member.away else ""
            members.append(f"{member.name}@{member.room} ({status}idle: {idle}m)")
        peer.send("Online: " + ", ".join(members))

    def quit(self, peer, argument):
        peer.close("bye!")

    def shutdown(self):
        for peer in list(self.peers.values()):
            peer.close("SHUTTING DOWN SERVER")
        for connection in list(self.connections):
            connection.close()
