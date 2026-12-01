from collections import Counter
from .util import name, text
from .history import show


def show_room(chat, peer):
    peer.send(f"Topic: {chat.store.room(peer.room)['topic'] or '(not set)'}")
    count = chat.store.pin_count(peer.room)
    if count:
        peer.send(f"Pinned messages: {count}. Type /pins to read them.")
    show(chat, peer)


def install(chat):
    def rooms(peer, argument):
        counts = Counter(member.room for member in chat.peers.values())
        for room in chat.store.rooms():
            count = counts[room["name"]]
            peer.send(f"#{room['name']} ({count} online) {room['topic']}")

    def join(peer, argument):
        room = name(argument.removeprefix("#"))
        if room == peer.room:
            peer.send(f"Already in #{room}.")
            return
        chat.store.create_room(room)
        old = peer.room
        peer.room = room
        chat.broadcast(old, f"* {peer.name} left for #{room}.")
        chat.broadcast(room, f"* {peer.name} joined #{room}.")
        show_room(chat, peer)

    def topic(peer, argument):
        if argument:
            if not peer.is_admin:
                raise ValueError("Only admins can set room topics.")
            chat.store.set_topic(peer.room, text(argument, 160))
            chat.broadcast(peer.room, f"* Topic: {argument}")
        else:
            peer.send(f"Topic: {chat.store.room(peer.room)['topic'] or '(not set)'}")

    chat.register("rooms", rooms, "/rooms - list public rooms")
    chat.register("join", join, "/join room - join or create a public room")
    chat.register("topic", topic, "/topic [text] - read channel topic (can only be set by admin)")
