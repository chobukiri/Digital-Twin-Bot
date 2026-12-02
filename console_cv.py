"""`!cv`: facts from the owner's CVs (cv_facts.py), posted as the usual cards in #twin-review, 5 at a time."""
import asyncio
import logging

import cv_facts

import console_github
import console_state as state

logger = logging.getLogger(__name__)

busy = False


def report(posted: int, waiting: int, left: int) -> str:
    where = f" in <#{state.REVIEW_CHANNEL_ID}>" if state.REVIEW_CHANNEL_ID else ""
    if posted:
        text = (f"📄 **CV:** {posted} fact{'s' if posted != 1 else ''} to decide{where}. "
                "Nothing is saved until you press a button.")
    elif waiting:
        return f"📄 **CV:** {waiting} card{'s are' if waiting != 1 else ' is'} still open{where}. Decide them first, then type `!cv` again."
    else:
        return "📄 **CV:** nothing left to ask: every fact from your CVs is saved, cancelled or already known."
    return text + (f" {left} more after these: type `!cv` again once you've decided them." if left else
                   " That was the last of them.")


async def command(channel) -> None:
    global busy
    if busy:
        await channel.send("⏳ I'm already posting the CV cards.")
        return
    busy = True
    try:
        payloads, waiting, left = await asyncio.to_thread(cv_facts.next_cards)
        review = await console_github._review_channel()
        for payload in payloads:
            await console_github._post(review, payload)
        text = report(len(payloads), waiting, left)
    except Exception as exc:
        logger.exception("Posting the CV cards failed")
        text = f"❌ Something went wrong: {type(exc).__name__}. Cards already posted stay open."
    finally:
        busy = False
    await channel.send(text, allowed_mentions=console_github.NO_PINGS)
