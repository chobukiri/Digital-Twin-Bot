# Improvement audit prompt

Use: `/model opus`, then `/clear`, then paste everything below the line.

---

Read CLAUDE.md and PLAN.md first (especially "Status", "Next steps" and "Known limits"), then review the whole Digital Twin bot on branch `twin-console`. **Do not change any code or files.** I want an audit and a plan only.

**Context.** A private Discord bot for one owner, plus a public Streamlit portfolio site (Milestone 2, not built yet). The owner has tested every feature in real Discord and it all works: free chat, step 5 fact cards, interview with review and Confirm, bot panel, power controls and `/bot`, action panel. The next planned step is step 7 (a 15–20 question test list and a leak test). Keys were rotated on 2026-11-29.

**Scope.**
- Bot: `main_bot.py`, `twin_core.py`, `twin_write.py`, `interview.py`, `vocab.py`, `categories_store.py`, `facts_store.py`, `proposals_store.py`, `review_board.py`, `bot_control.py`, `command_menu.py`, `power_events.py`, `status_store.py`, `llm.py`, `database.py`.
- Data: `sql/01`–`sql/07`.
- Outside the PC: `supabase/functions/power-switch/index.ts`, `tools/register_power_command.py`.
- Start-up: `start_bot.bat`, and the background start / restart code at the end of `main_bot.py`.
- Public site, only as far as it touches the same data: `app.py`, `ai_service.py`.

**Look for, in this order of importance:**
1. **Privacy and safety.**
   - Any way an `owner_only` fact (or a category or word that only appears in owner-only facts) could reach a public answer, a public prompt or the public site.
   - Any write that could happen without the owner pressing a button.
   - Any way someone other than the owner could trigger anything (the console checks, the buttons, `/bot`, the edge function).
   - Secrets that could leak: the logs, error messages shown in Discord, the edge function's replies.
2. **Bugs and fragile spots.**
   - Races between button presses, chat and the background loops (review sync, 48-hour expiry, the status heartbeat).
   - Double clicks.
   - State lost on restart.
   - Discord limits: 2,000 characters per message, 5 rows of 5 buttons, 25 select options, 45-character form labels.
   - Error handling that hides failures.
   - The background start / restart on Windows.
   - The model's JSON replies being malformed.
3. **Structure.**
   - `main_bot.py` is very large (power, panels, interview, review, cards, menu and the old commands in one file). Suggest how to split it into modules without changing behaviour.
   - Point out duplicated code and dead code: for example the old `!teach` / `twin_memory` code the plan retires later, and any leftovers from earlier designs (Save all, the old shutdown).
4. **Testing.**
   - So far every test was a throwaway script outside the repo: a fake Supabase query builder, a fake Discord channel and interaction, and a scripted `llm.generate`.
   - Propose a small permanent `tests/` setup (pytest, the fakes, no network) and the flows it should cover first: answering (owner and public), step 5 cards, interview review, panel and power, action panel.
   - Say what the step 7 leak test should check.
5. **Answer quality and usability** that would matter most before the February 2027 internship applications.

**Do not re-report** the items under "Known limits" in PLAN.md unless you see a cheap fix.

**Output.**
- A prioritized list. For each item give:
  - the problem
  - where it is (`file:line`)
  - why it matters
  - the fix, in one or two sentences
  - a size (S, M or L)
- Mark each item **before step 7** or **can wait**.
- End with a recommended order, grouped into sessions of about an hour, and the model each session needs (Opus for design or safety-critical work, Sonnet for normal implementation, Haiku for small mechanical edits). Make the permanent test setup the first implementation session.
