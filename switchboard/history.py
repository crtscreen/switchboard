from . import mentions
from .util import text

SEARCH_LIMIT = 20


def render(message):
    timestamp = message["created"]
    sender = message["sender"]
    body = message["body"]
    content = f"* {sender} {body}" if message["action"] else f"{sender}: {body}"
    return f"[{timestamp} UTC] [#{message['id']}] {content}"

def show(chat, peer, count=20):
    peer.send(f"--- #{peer.room}: recent history ---")
    for message in chat.store.history(peer.room, count):
        peer.send(mentions.render(peer, render(message)))
    peer.send("--- live chat ---")

def install(chat):
    def history(peer, argument):
        try:
            count = int(argument or "20")
        except ValueError:
            raise ValueError("Usage: /history [1-100]") from None
        if not 1 <= count <= 100:
            raise ValueError("Choose a history count from 1 to 100.")
        show(chat, peer, count)

    def search(peer, argument):
        if not argument:
            raise ValueError("Usage: /search text")
        query = text(argument, 200)
        records = chat.store.search(peer.room, query, SEARCH_LIMIT + 1)
        peer.send(f"--- #{peer.room}: search for {query!r} ---")
        if not records:
            peer.send("No matching messages.")
        for record in records[-SEARCH_LIMIT:]:
            peer.send(mentions.render(peer, render(record)))
        if len(records) > SEARCH_LIMIT:
            peer.send(f"Showing the newest {SEARCH_LIMIT} matches. Try a more specific search.")
        peer.send("--- end search ---")

    chat.register("history", history, "/history [1-100] - read 1-100 recent room messages")
    chat.register("search", search, "/search text - search messages in this room")
