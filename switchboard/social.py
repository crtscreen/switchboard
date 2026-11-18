from . import mentions
from .util import name, text

def install(chat):
    def private_message(peer, argument):
        recipient, separator, body = argument.partition(" ")
        if not separator:
            raise ValueError("Usage: /msg username message")
        recipient = name(recipient)
        body = text(body)
        target = chat.peers.get(recipient)
        if target is None:
            raise ValueError("That user is offline, so your message wasn't delivered.")
        target.send(mentions.render(target, f"[DM from {peer.name}] {body}", peer.name, live=True))
        if target is not peer:
            peer.send(mentions.render(peer, f"[DM to {recipient}] {body}"))
            if target.away:
                peer.send(f"* {recipient} is away: {target.away}")

    def action(peer, argument):
        chat.say(peer, text(argument), action=True)

    def away(peer, argument):
        status = text(argument or "Away", 160)
        if status == peer.away:
            peer.send(f"You are already away: {status}")
            return
        peer.away = status
        chat.broadcast(peer.room, f"* {peer.name} is away: {status}")

    def back(peer, argument):
        if argument:
            raise ValueError("Usage: /back")
        if not peer.away:
            peer.send("You are already marked as available.")
            return
        peer.away = ""
        chat.broadcast(peer.room, f"* {peer.name} is back.")

    chat.register("msg", private_message,
                  "/msg user message - send a private message to another online user")
    chat.register("me", action, "/me action - describe an action")
    chat.register("afk", away, "/afk [status] - set your status to away")
    chat.register("back", back, "/back - clear your away status")
