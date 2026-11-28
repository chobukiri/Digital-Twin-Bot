# Digital Twin Console — Plan

Status: **planning only. Nothing in this plan is built yet.**
Branch: `twin-console` (snapshot of pre-rebuild work is the first commit on this branch).

## Goal

A private Discord text channel where the owner chats with a bot that stores the owner's facts, answers only from them, and labels where each answer comes from. Visitors and interviewers can ask questions on the public site, and those questions are forwarded to the owner for review.

## Decisions

- **Interface:** a private `#twin-console` text channel in the existing Discord server. Only the owner and the bot can see it. DMs are not used.
- **Writer:** only the owner writes facts. Visitors and interviewers can only submit questions or suggestions to a review queue.
- **Visibility:** each fact is `owner_only` or `public`. The owner chooses per fact and can change it at any time.
- **Labels:** always shown. Default wording: "Public info:" and "From your private notes:". Wording lives in config and can be changed later.
- **Unknowns:** the bot replies "I don't have information about X" and asks the owner. It does not guess or give opinions.
- **Model:** Gemini for now. All model calls go through one function in one file. Model name and provider are set in `.env`. Switching model is a one-line change; switching provider is roughly 30–60 lines in that file.
- **Architecture rule:** core logic (facts, answers, confirm step) is separate from Discord. Discord is one front door; other front doors can be added later without rewriting the core.
- **Out of scope for now:** WhatsApp and other messaging apps.

## Data model — `facts` table (Supabase)

| column | purpose |
|---|---|
| `id` | unique id |
| `text` | one fact, e.g. "Built FPS-Mutation with a 5-person team" |
| `topic` | fixed topic list: projects, experience, education, skills, availability, contact, personal |
| `visibility` | `owner_only` or `public` |
| `status` | `active`, `pending`, `superseded`, or `rejected` |
| `source` | `owner`, `visitor`, or `interviewer` |
| `supersedes_id` | when a fact is updated, the new row points to the row it replaced (history chain) |
| `created_at` | timestamp |

- Updates never overwrite. The old row becomes `superseded`, so history is kept and changes can be undone.
- Row-level security stays on. The public site's key can only read rows where `visibility = 'public' AND status = 'active'`.
- One fact per row.

## Design choices

1. **Buttons for confirming facts.** The proposal message has buttons: **Save (owner only)**, **Save (public)**, **Edit**, **Cancel**. No typed replies needed.
2. **Proposals stored in the database**, not in bot memory, so a restart doesn't lose them. Unanswered proposals expire after 24 hours.
3. **Split long replies.** Discord limits messages to 2,000 characters; longer answers are split across messages.
4. **Lower temperature for factual answers.** Currently 0.75. Target about 0.2–0.3 so answers stick to the facts.
5. **Fixed topic list and one fact per row**, so facts are easy to review and to make public or private individually.
6. **Retire `!teach` and `twin_memory.json`.** Confirmed by the owner. They overlap with the new facts system. Useful entries in `twin_memory.json` are imported as facts during step 2, but the file and the `!teach` command are deleted only after everything is built (see "Cleanup after everything is built"). The existing `!log`, `!journal`, `!vault` and `!github` commands are kept, restricted to the owner, because they feed the public site's tabs.

## Which model to use for each step

Switch with `/model` before starting each step. The assistant should state the recommended model at the start of every milestone and step.

| Step | Model | Why |
|---|---|---|
| 1. Secure the basics | Sonnet 5.5 | Routine config and access-check work |
| 2. Facts table and bulk seed | Sonnet 5.5 | Schema plus an import script |
| 3. Model wrapper | **Opus 5.5** | Design-heavy; every later step depends on it |
| 4. Channel chat | Sonnet 5.5 | Straightforward once the wrapper exists |
| 5. Write path with buttons | **Opus 5.5** | Confirm flow and state handling are easy to get subtly wrong |
| 6. Interview mode | Sonnet 5.5 | Conversation loop on top of step 5 |
| 7. Tests | Haiku 5.5 for the question list, Sonnet 5.5 for the leak test | Cheap model for writing questions, stronger for the safety check |
| Milestone 2 (steps 8–11) | Sonnet 5.5, Opus 5.5 for step 9 and 10 reviews | Untrusted input and permission flows deserve a careful pass |

## Cleanup after everything is built

`!teach`, `twin_memory.py` and `twin_memory.json` are deleted only after all of Milestone 1 and 2 are built and working, not before.

## Working notes

- Build one milestone per session, and use `/clear` between steps so context doesn't grow.
- Use a cheaper model for routine work (test lists, data import, small edits) and a stronger model only for design-heavy steps (model wrapper, confirm flow, leak test).

## Build order

### Milestone 1 — private bot that knows the owner

1. **Secure the basics.** Move keys from `config.py` to `.env` and rotate any keys that were printed during planning. Turn on row-level security. Add owner-ID and channel-ID checks to `main_bot.py`.
2. **Facts table and bulk seed.** Create the `facts` table. Import from `CONTEXT.md`, the README, the résumé and GitHub READMEs. The owner picks visibility for each fact during import.
3. **Model wrapper.** One function for all model calls, with provider and model name from `.env`.
4. **Channel chat.** Answers from owner facts with labels and the "I don't have information" rule.
5. **Write path.** Add, update and delete, each with the confirm step and buttons. Commands: `!pending`, `!facts`, `!hide <id>`, `!share <id>`.
6. **Interview mode.** `!interview <topic>`: the bot asks one question at a time and proposes a fact from each answer.
7. **Tests.**
   - 15–20 questions with expected answers, including some that should get "I don't have that".
   - A leak test: no `owner_only` fact may ever appear in a public prompt.
   - Re-run both after every later change.

### Milestone 2 — public side

8. **Question forwarding.** Visitor and interviewer questions arrive in `#twin-console` with the bot's drafted answer. The owner approves, edits, or answers directly.
9. **Visitor text is untrusted.**
   - Marked as untrusted in the prompt; it can never change facts or instructions.
   - Submissions only enter the `pending` queue.
   - Forwarded questions show the visitor's original text so manipulation attempts are visible.
10. **Usage limits with owner permission.**
    - Per-visitor limit (e.g. 20 messages per session per day) and a global daily limit as a backstop.
    - When a limit is hit, the visitor sees: "You've reached the chat limit. A request for more has been sent to the owner."
    - The channel receives: "A visitor reached the daily limit (20 messages). Allow more? (yes +10 / yes for today / no)".
    - No reply means the visitor stays blocked. Default is "no".
    - A hard monthly budget that approvals cannot exceed.
11. **Deployment secrets.** Before the public site goes live, use the host's secrets manager instead of `config.py`. Never commit `.env`.

## Later (after Milestone 2)

- Backup and export (`!export`)
- Fact history (`!history <id>`)
- "Last verified" dates on time-sensitive facts, with a periodic "Is this still true?" prompt
- Conflict check when a new fact contradicts an existing one
- Always-on hosting for the bot
