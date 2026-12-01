from . import history, mentions


def message_id(argument, command):
    value = argument.removeprefix("#")
    if not value.isascii() or not value.isdecimal():
        raise ValueError(f"Usage: /{command} message_id")
    number = int(value)
    if not 1 <= number < 2 ** 63:
        raise ValueError(f"Usage: /{command} message_id")
    return number

def install(chat):
    def pins(peer, argument):
        if argument:
            raise ValueError("Usage: /pins")
        records = chat.store.pins(peer.room)
        peer.send(f"--- #{peer.room}: pinned messages ---")
        if not records:
            peer.send("No pinned messages in this room.")
        for record in records:
            peer.send(mentions.render(peer, history.render(record)))
            pinned_at = record["pinned_at"].split(" $H:", 1)[0]
            peer.send(f"    pinned by {record['pinned_by']} at {pinned_at} UTC")
        peer.send("--- end pins ---")

    def pin(peer, argument):
        number = message_id(argument, "pin")
        chat.store.pin_message(peer.room, number, peer.name)
        chat.broadcast(peer.room, f"* {peer.name} pinned message [{number}]. Type /pins to read it.")

    def unpin(peer, argument):
        number = message_id(argument, "unpin")
        chat.store.unpin_message(peer.room, number)
        chat.broadcast(peer.room, f"* {peer.name} unpinned message [{number}].")

    chat.register("pins", pins, "/pins - read this room's pinned messages")
    chat.register("pin", pin, "/pin message_id - ADMIN ONLY: pin a message", admin=True)
    chat.register("unpin", unpin, "/unpin message_id - ADMIN ONLY: unpin a message", admin=True)
