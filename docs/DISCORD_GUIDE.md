# Discord quick guide (for the pinned message in #commands)

The four messages are in `docs/discord_guide/message_1.md` to `message_4.md`,
each under Discord's 2,000-character limit. Either:
- **let the bot post them:** `python tools/post_discord_guide.py --post` (posts all four in
  #commands, or updates the ones already there, and pins the first), or
- **paste by hand:** open each file, copy ALL of it, and send it as its own message (four
  separate messages; don't combine them).

This file shows all four together for reading. Update the four files when commands change
(`!commands` in #twin-console is generated from the code and is always current).

---

## Message 1

# 🤖 Digital Twin bot · quick guide
Commands are typed in #twin-console (only the owner can use them).

## Panels
**action** · the action panel: a button for every task. Page 1: interview, **Browse facts**, categories, ask, unknown words, status, **Chat limits**, **Change a limit…**. **More ›** opens page 2: **Last 7 days**, **Check my facts**, **Learn from GitHub** (**‹ Back** returns). **Close** hides it.
**bot panel** · Sleep, Restart, Turn off, Close
**!commands** · list every command and what it does

## Turning the bot on
**start bot** · wake or turn on the bot (when the PC is on)
**/bot start** · the same, from any device or channel
**/bot status** · is the PC on, and is the bot on, asleep or off?
If the bot program has quit (PC off, asleep or restarted, or **Quit completely**), start it on the PC: double-click **start_bot.bat**.

## Chatting
Just type: questions get answered, and facts you state become cards to **Save (owner only)**, **Save (public)**, **Edit** or **Cancel**.
**facts** · the fact browser: pick a topic, open a fact, then **Edit… / Make public or owner only / Delete… / Change category…**, or **Add a fact…**. Every change shows a card that asks first; old versions are kept.
Or just say it: "update my internship to May 2027", "delete the hackathon fact".
**!facts** · the plain list with numbers · **!delete / !hide / !share <number>** · remove, make private, make public
**!interview <topic>** (or the dropdown in **action**) · I ask up to 15 questions, then you review and confirm every answer.

---

## Message 2

## 🌐 Website chat (visitors)
Visitors' chats run on Supabase, so this works **even with the PC off**.

**#twin-review** · one card per visitor: messages used today and their latest questions. Buttons: **+10 / +25 / +50 / Unlimited today / Custom…** (any number) and **No** once they ask for more. **Ignore** removes the card (it comes back only if that visitor asks for more). Cards close by themselves when the chat ends or the day is over. An hour after the visitor left, the card asks **Delete** / **Keep**. A visitor keeps the same number every day, and may type a name and company. You get a ping only when they ask or reach the limit. Also the usage warnings (20% left, used up, Gemini out of quota) and visitors' questions the site couldn't answer (**Answer (public)** turns your answer into a fact for the next visitor).

**#twin-live** · a thread per visitor with every question and answer as it happens.
**Chat with Gui** · while you're **online** the site shows visitors a *Chat with Gui* button. Pressing it pings you in #twin-live with their latest question: **Accept** takes over their chat, **Not now** tells them you can't chat right now. (One request per visitor every 10 minutes, 5 a day. No button while you're idle, away or offline.)
• **Take over** · the bot stops answering that visitor; you answer as Gui
• **Reply…** · a form, works from the phone · or just **type in the thread** (PC bot on)
• **Hand back to the bot** · the bot answers again (also by itself after the quiet time)
• A chat **ends** after the quiet time (10 minutes) or when the visitor closes the tab. Everything is kept until you press **Delete chat…** (it asks first).

---

## Message 3

## 🚦 Limits and modes
**/bot site** · today's and this month's usage, visitors, open requests and the mode (any device, PC off too)
**/bot site mode:normal** · the AI answers visitors
**/bot site mode:low** · no AI: visitors get your notes as written, and their messages reach you in #twin-live
**/bot site mode:off** · no answers: visitors see the assistant is off and can still leave you a message
The site switches itself to **low** when today's cap, the monthly budget or Gemini's quota runs out, and back again later. It never overrides a mode you chose.

**!limits** · the limits, this month's use and the mode
**!limits visitor 20** · messages per visitor per day
**!limits daily 100** · all visitors together per day
**!limits month 2000** · the monthly budget (a hard cap)
**!limits idle 10** · quiet minutes that end a live chat or a takeover
**!limits background 20** · model calls a day for the bot's own work
**!github** · read your public repositories now (also once a day): new facts come as cards in #twin-review
**!report** · the last 7 days: what visitors asked and what the site couldn't answer (the report comes by itself on Mondays)
**!check** · are the facts still right, does the site's text agree, did answers help (by itself: facts monthly, answers weekly); cards come in #twin-review
(or **Chat limits** / **Change a limit…** in the action panel)

---

## Message 4

## 💻 PC bot on or off: what still works?
The website's AI runs on Streamlit and Supabase, not on the PC. It answers visitors only from facts you approved as public, and passes on what it can't answer.

**Works with the PC bot off (or the PC off):**
• Visitors get full AI answers (the chat's dot shows the mode you set with **/bot site**)
• #twin-live: read every chat, **Take over**, **Reply…**, **Hand back**, **Delete chat…**
• Job scope and feedback cards in #twin-review, and their buttons
• **/bot status**, **/bot start**, **/bot site**

**Needs the PC bot running:**
• **"Gui is online now"** and **Chat with Gui** on the site: the bot reports your Discord status every 15 s. Only 🟢 Online counts; Idle, Do Not Disturb and Invisible show as offline
• Typing a reply straight into a visitor's thread (without it, use **Reply…**)
• Cards for questions the site couldn't answer (the question still shows at once in #twin-live; the card comes once the bot runs)
• Teaching and approving facts here, **!jobs**, **!cv**, **!github**, **!report**, **!check** and the Monday report

**Online / offline timing:** after **Quit** (or the PC sleeping) the site shows you offline within about 2 minutes. **Turn off** and **Sleep** keep the program running, so you can still show as online: to look offline, **Quit** or set Discord to **Invisible**. Closing Discord's window doesn't quit it (tray icon › **Quit Discord**), and Discord on your phone keeps you online too.
