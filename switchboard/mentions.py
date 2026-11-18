import re

from .store import MENTION_MODES

# match usernames
PATTERN = re.compile(r"(?<![\w@])@([A-Za-z][A-Za-z0-9_-]{1,19})(?![\w-])")
HIGHLIGHT = "\x1b[1;33m"
RESET = "\x1b[0m"

def usernames(message):
    return {match[1].lower() for match in PATTERN.finditer(message)}

def render(peer, message, sender=None, live=False):
    if peer.mention_mode == "off":
        return message
    highlighted = PATTERN.sub(
        lambda match: HIGHLIGHT + match[0] + RESET
        if match[1].lower() == peer.name else match[0], message)
    if live and highlighted != message and peer.mention_mode == "bell" and sender != peer.name:
        return "\a" + highlighted
    return highlighted

def install(chat):
    def mentions(peer, argument):
        if argument:
            mode = argument.lower()
            if mode not in MENTION_MODES:
                raise ValueError("Usage: /mentions [on|off|bell]")
            chat.store.set_mention_mode(peer.name, mode)
            peer.mention_mode = mode
        peer.send(f"Mentions: {peer.mention_mode}.")

    chat.register("mentions", mentions,
                  "/mentions [on|off|bell] - view or change mention notifications")