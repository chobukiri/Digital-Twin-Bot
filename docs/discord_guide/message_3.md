## 🚦 Limits and modes
**/bot site** · today's and this month's usage, visitors, open requests and the mode (any device, PC off too)
**/bot site mode:normal** · the AI answers visitors
**/bot site mode:low** · no AI: visitors get your notes as written, and their messages reach you in #twin-live
**/bot site mode:off** · no answers: visitors see the assistant is off and can still leave you a message
On the site, the chat's dot shows it: 🟢 normal · 🟡 low · 🔴 off · 🟣 you've taken over (your PC bot being off doesn't change it).
The site switches itself to **low** when today's cap, the monthly budget or Gemini's quota runs out, and back again later. It never overrides a mode you chose.

**!limits** · the limits, this month's use and the mode
**!limits visitor 20** · messages per visitor per day
**!limits daily 100** · all visitors together per day
**!limits month 2000** · the monthly budget (a hard cap)
**!limits idle 10** · quiet minutes that end a live chat or a takeover
**!limits background 20** · model calls a day for the bot's own work
**!github** · read your public repositories now (also once a day): new facts come as cards in #twin-review
**!cv** · facts from your three CVs, 5 cards at a time in #twin-review; decide them, then type `!cv` again for the next 5
**!report** · the last 7 days: what visitors asked and what the site couldn't answer (the report comes by itself on Mondays)
**!check** · are the facts still right, does the site's text agree, did answers help (by itself: facts monthly, answers weekly); cards come in #twin-review
(or **Chat limits** / **Change a limit…** in the action panel)

## 📊 Owner dashboard (PC only)
Double-click **start_dashboard.bat** on the PC; it opens http://localhost:8765 in your browser. It only shows things: facts by topic and category, all facts with search, the review queue, and what visitors asked (7 / 30 / 90 days). Changes are still made here in Discord. Close its black window to stop it.
