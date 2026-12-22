# Digital Twin Console — Plan

Status (2026-12-02): **Milestones 1 and 2 are done and the site is live at https://jun-portfolio.streamlit.app/** (Streamlit Community Cloud, deploys from `twin-console` on push). **Milestone 3: M3.1-M3.3 are built, pushed (`483cc6b`, `8d4c1e8`, `6d6589d`) and deployed; M3.4 live; M3.5 live; M3.6 live. Also done: the cleanup, the owner dashboard, the site redesign (2026-12-02), and on 2026-12-02 the hero aquarium (see "The aquarium"), three resume cards, a top bar that stays while scrolling with a Share button, section links that glide, the sliding purple-pink subtitle and the chat's status dot (see "Chat status dot"). Later on 2026-12-02: the three CVs, resume downloads in the chat, a new hero text, and **Feedback** in the chat (sql/26, live). All pushed; `main` = `twin-console`.** Tests: 1147 Python + 85 Deno. Database: `sql/01`-`sql/26` run, edge function deployed with `jobs.ts` and `feedback.ts`. **Start with "Next steps".**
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
2. **Proposals stored in the database**, not in bot memory, so a restart doesn't lose them. Unanswered proposals expire after 48 hours.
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
| Fact browser | Sonnet 5.5 | Discord UI on top of the existing write path |
| M2.5 deploy | Sonnet 5.5 | Configuration and checks |
| Milestone 3: job match, GitHub learning | **Opus 5.5** | Untrusted text in, claims about the owner out |
| Milestone 3: the rest | Sonnet 5.5 | On top of existing cards and limits |

## Cleanup after everything is built

**Done 2026-12-01 (owner's decisions; live-tested by the owner).** Removed: `!teach`, `twin_memory.py` and `twin_memory.json` (its two lines were fact #38 already); `!journal`, `!vault`, `!log` and `!github <repo>` with their buttons (they wrote to tables nothing shows; the rows stay in Supabase). `!github` alone stays, and ignores a name. An unknown command now says nothing was done, instead of silence. Also unused names, imports and test fixtures. 1042 Python tests.

Still public to read, test rows only: `code_vault` (4) and `engineering_journal` (1). Making them private would be a small SQL file; not needed by anything.

## Working notes

- Build one milestone per session, and use `/clear` between steps so context doesn't grow.
- Use a cheaper model for routine work (test lists, data import, small edits) and a stronger model only for design-heavy steps (model wrapper, confirm flow, leak test).

## Decision rules (the "formula")

Gemini never decides what is stored or who can see it. Code decides; Gemini only helps read and phrase text.

### A. Answering a question

1. **Pick the audience first, in code.** Owner chat in `#twin-console` → active facts of both visibilities. Public site → `list_public_facts()` only. The audience is never chosen by the model.
2. **Retrieve facts deterministically.**
   - Normalise each word in the question through the learned alias table (section D), e.g. "job" → "internship".
   - Map the words to topics with the keyword map (e.g. "internship" → availability, "project" → projects).
   - Select active facts in those topics. If no topic matches, the question goes to section E (not understood), not to Gemini.
3. **Call Gemini only with the selected facts.** Gemini receives the question plus those facts and nothing else. Temperature 0.2. Its system prompt says: answer only from the facts provided; if they don't cover the question, say so.
4. **Topic found but no matching facts → short "no information" reply, no model call.** For example: "I don't have information about availability yet. Want to add it?" Gemini is never asked to guess.
5. **Label from the facts used, in code.**
   - Every cited fact `public` → "Public info:"
   - Any cited fact `owner_only` → "From your private notes:"
   - The label text lives in config.
6. **Length.** Split replies over 1,900 characters into several messages.

### B. Adding or updating a fact (owner only)

1. **Extract, don't decide.** Gemini returns JSON `{text, topic, visibility}` for the owner's message. Code validates it against the fixed topic list, the visibility values, and the length limit. Any failure → ask the owner, nothing is saved.
2. **Default visibility is `owner_only`.** Making a fact public requires the owner to pick it in the confirm buttons.
3. **Match against existing active facts (code, not Gemini).** Normalise the text and compare word overlap with facts in the same topic.
   - Overlap ≥ **0.6** → proposed **update**: the new row gets `supersedes_id` pointing at the old one, and the old one is set to `superseded`.
   - Otherwise → proposed **add**.
   - Start with 0.6 and tune it with the test list.
4. **Always confirm.** The bot posts the proposal with buttons: Save (owner only), Save (public), Edit, Cancel. Proposals expire after 48 hours. Nothing is written until a button is pressed. The wording of the proposal message itself is free-form (see section F).
5. **Delete = reject.** Removing a fact sets its status to `rejected`. Rows are never physically deleted, so `!history` can work later.
6. **Visibility changes are separate.** `!hide <id>` and `!share <id>` change visibility on an existing fact, with a confirm step.

### C. Visitor and interviewer input

1. Always stored as `source = visitor` or `interviewer`, `status = pending`.
2. Never used in answers until the owner approves it, which sets it to `active` and picks its visibility.
3. Visitor text is data only. It cannot trigger the write path in section B.

### D. Learning words (aliases)

- **Storage:** a table `term_aliases` with `alias` (the word the owner or visitor uses), `canonical` (the fixed term or topic it means), `created_by` (owner or visitor), `status` (active or pending), and `created_at`.
- **Lookup:** case-insensitive, whole-word, applied before retrieval (A.2). Visitor-created aliases stay pending and are ignored until the owner approves them.
- **Learning from the owner:** when the owner says a word means a specific term (e.g. "industrial training means internship"), the bot proposes the alias and waits for a button press, like any other write.
- **Similar words:** the bot also uses the alias table when matching facts in section B.3, so a reworded fact that uses a known alias counts as the same subject.
- **Examples:** "job", "placement", "industrial training", "attachment" → internship. "app" → project, only if the owner confirms it.

### E. Not-understood terms

- If a question contains no known word and no keyword maps to a topic, the bot replies that it doesn't understand the term yet. Example: "I don't understand 'X' yet. I've sent it to the owner for review."
- The term goes into an `unknown_terms` table with the question, a count of how often it was seen, and a status: pending, mapped, or ignored.
- The owner reviews pending terms with `!unknown`. Each term gets buttons: **Map to <topic or term>** (creates the alias in D), **Ignore**, or **Type a term**.
- Visitor questions that hit unknown terms are queued the same way. They never create aliases directly.

### E2. Review channel and learning from your own words (step 3 follow-up, confirmed by the owner)

- **A separate `#twin-review` channel** is the owner's inbox for anything that needs a decision and wasn't just asked for. `#twin-console` stays for conversation. Set `TWIN_REVIEW_CHANNEL_ID` in `.env`; if unset, cards go to the console channel.
- **Automatic posting.** A review card appears by itself when the bot meets a word it doesn't understand (a background check every 45 seconds, plus an immediate post after `!ask`). No command is needed. `!unknown` remains as a backup: it re-posts any missing cards and reports how many are open.
- **One card per phrase.** Repeats edit the same card's "seen N×" count instead of posting duplicates.
- **Resolved cards are deleted**, so the channel only ever shows open items. The decision stays in the database.
- **Phrase grouping.** Neighbouring unknown words (up to 3) are queued as one phrase, so "favourite food" is one card, not two.
- **Suggestion.** For each *new* phrase the bot makes one model call (never repeated for the same phrase) and proposes the closest existing term. Code accepts it only if it is a real topic or keyword; otherwise the card says there's no suggestion.
- **Card buttons:** Accept suggestion (only when there is one), Write my own, a topic menu, and Ignore.
- **Write my own:** the owner may type any term. If the term is already known it becomes the alias directly. If it is new, the bot asks which topic it belongs to and saves it as a new keyword (`custom_keywords`) plus the alias, so the vocabulary grows with each review.
- **Several topics per new word (confirmed by the owner, 2026-11-29).** The topic menu for a new term is multi-select. The bot suggests topics from the word and the question it came from (one model call, the question wrapped as untrusted, invalid topics dropped in code); the suggestion is pre-ticked and **Use suggestion** saves it in one click; **Every topic** is for general words such as "questions". One `custom_keywords` row per topic (`sql/10_keyword_topics.sql`; before it is run only the first topic is saved and the bot says so).
- **Teach the answer (confirmed by the owner).** After a mapping, and whenever an owner question isn't answered by any stored fact, the bot posts a tracked prompt with **Answer (owner only)**, **Answer (public)** and **Ignore**. Answering saves the text as a fact under the topic; the prompt then shows it is resolved and loses its buttons. Ignoring does the same with "Ignored".
- **48-hour auto-ignore (confirmed by the owner).** Review cards, answer prompts and `!alias` proposals that nobody decides within 48 hours are auto-ignored. The message stays, gains a "⌛ 48 hours passed … auto-ignored" line, and loses its buttons. For review words the clock restarts whenever the word is seen again. An auto-ignored word is asked about again if it comes back.
- **Not done:** "Write my own" on `!alias` proposals. There the owner already types both sides, so it adds nothing yet. It becomes useful once the bot proposes aliases itself.

### Step 4: channel chat

- **Free chat.** Any message the owner types in `#twin-console` is answered, no `!` needed. Commands still work, and `!ask` is the same as free chat. Review prompts, "teach the answer" and "add another" behave exactly as before.
- **Follow-ups.** The last 6 messages are kept (cleared after 30 minutes idle, or with `!newchat`). A short message that leans on the previous one ("what about dessert?", "and the other one?") inherits the previous question's topics and its leftover words are not queued for review. Replies are handled one at a time so they stay in order.
- **Owner only.** The history belongs to the owner chat. `answer_question` ignores history for the public audience, so private chat can never reach a public answer.
- **Category names are known words.** Every category name (and the parts of "Food & Drink") is recognised, mapped to the topics of the facts filed under it, with simple plural matching ("drinks" = "drink"). For the public audience only categories on the path of public facts count.
- **Several questions in one message (confirmed by the owner).** Every question is answered, in order, as short lines, with a short greeting back if the message opens with one. "The other one" refers to the earlier questions in the same message. The "add another" and "teach the answer" prompts only appear for a single clear question, so a long multi-question message is never saved as the "question".
- **Filler never becomes a review word.** Connecting words and phrases ("then", "other than that", "by the way", "as well", "the other one") are ignored, and so is any word that already appears in a stored fact or category name (for example "ice cream", "cheese", "pizza"). Stored-fact words only suppress review; they don't widen the topics searched, except as a fallback when nothing else matched. Visitors only get the words of *public* facts.
- **Public answers only what is asked (confirmed by the owner).** The public view answers when a visitor asks about a specific subject. It never volunteers or lists other facts or categories.
- Saving facts by simply stating them in chat came in step 5 (below). `!ask` stays question-only.

### H. Categories: Genre › Sub-genre › Item (confirmed by the owner)

- **A tree, up to 3 levels**, for example `Food & Drink › Food › Dessert` and `Food & Drink › Food › Pizza topping`. It lives in the `categories` table; each fact has an optional `category_id` (usually the deepest level).
- **Automatic filing.** When an answer is saved, the model proposes a path. It sees the existing tree and is told to reuse it; code validates the path (levels, length) and creates only the missing levels. A failure never stops the answer from being saved.
- **The owner can always change it.**
  - **Change category** button on every saved answer (opens a form: `Genre > Sub-genre > Item`).
  - `!categories` shows the tree with each fact's id.
  - `!setcat <fact id> = <path>` files a fact; `!movecat <category> = <new parent | top>` moves a category with everything under it; `!renamecat <category> = <new name>`.
  - Rules enforced in code: max 3 levels, names up to 40 characters, no duplicate names under one parent, a category can't be moved inside itself.
  - Category edits apply immediately (no confirm step). They are metadata, easy to undo, and don't change what a fact says. This is an exception to "always confirm".
- **Used when answering.** Each fact is shown to the model with its category path, so a question about a genre or sub-genre ("food", "food and drink") covers everything filed under it.
- **Privacy.** `categories` has no public access. The public view only receives the category path of facts that are themselves public, so a category that holds only owner-only facts is never revealed.
- **Known gap for Milestone 2:** the Streamlit public site has no admin key, so it can't read category names. It will need a public-safe view (category paths for public facts only) before it can use categories.
- **Backfill:** `python tools/categorize_facts.py` previews, `--apply` files existing taught answers.

### F. Reply style

- Replies can be conversational and creative, to help the owner and visitors understand the answer. The model may rephrase and explain facts in its own words.
- Two things stay in code, not in the model: the source label (A.5) and the list of facts used, so the label can't be dropped or changed by the model.
- Replies may not add facts, opinions, or details that aren't in the selected facts.
- **Answers are stored with their question** (`Q: what is my favourite dessert | A: Ice Cream`), so a short answer keeps its meaning on its own.
- **Several answers per question (confirmed by the owner).** A question can have many answers, stored as separate `Q: … | A: …` facts with the same question. After an owner question is answered from such facts, the bot offers **Add another (owner only)**, **Add another (public)** or **That's all**. Re-saving an identical answer is skipped. Specific questions get the best-fitting answer; broad ones get all of them.
- **Flexible answers (confirmed by the owner).** The bot may connect subjects with common knowledge (a dessert and a pizza topping are both food), restate a fact naturally ("favourite pizza topping: chicken peperoni" → "you like chicken peperoni pizza"), mention every matching answer or only the best one, vary its wording, or ask one short clarifying question when a question is too broad. A clarifying question never triggers the "teach the answer" prompt. It still may not add anything the facts don't support, and the public view still only sees public facts.
- **Reverse / yes-no reasoning (confirmed by the owner).** Facts are used in both directions: a fact that states X → "Yes"; a fact with a different value for the same thing → "No, it's Y"; no fact → "I don't have that information" (never starting with "No"). Matching is by meaning, ignoring case, plurals and small spelling differences. Unrelated facts are not volunteered.
- **Full sentences and light interaction (confirmed by the owner, 2026-11-29).** A short stored answer ("A: Digital Assistance") is always turned into a complete sentence, never echoed bare. Most single-question replies end with one short follow-up of a few words in fresh wording (offering more only when more is stored, otherwise inviting a neighbouring subject); none for multi-question messages or clarifying questions. Questions addressed to the assistant ("introduce yourself") are answered in the first person as Gui's assistant. Answer temperature 0.6 (was 0.5).
- Confirm messages and "not understood" messages may also be free-form, as long as they include the proposal's buttons or review action.

### G. Overlap threshold (60%)

- Score = shared meaningful words ÷ all distinct meaningful words across the two facts (after removing small words and applying the alias table).
- At or above 60% → proposed update. Below → proposed add.
- 60% is a starting guess. Tune it with the test list in step 7. Lower values merge unrelated facts; higher values save duplicates.
- **Confirmed by the owner:** start at 60%; only move it lower or higher if answers turn out hard to generate.

### Confirmed decisions for step 3

- The full `!unknown` review queue is part of step 3.
- Aliases apply to visitor questions on the public site **only once the owner has approved them** (status `active`).
- Because replies are now allowed to be creative (section F), the answer temperature is **0.5** rather than 0.2. The "facts only" rule is enforced by the prompt plus the code-side fact list, not by low temperature.
- Greetings and thanks ("hi", "thanks", "bye") are small talk: a short friendly reply, no facts, and they are never sent to the `!unknown` queue.
- Step 3 test commands, replaced by free chat in step 4: `!ask <question>` (owner view), `!askpublic <question>` (preview what a visitor would get), `!alias <word> = <term>`, `!unknown`.

## Status (as of 2026-11-29)

| Step | State | Commit |
|---|---|---|
| 1 Secure basics | Done. Keys in `.env`, owner/channel check, RLS on | 4c8969c, a2ebcf7 |
| 2 Facts table + import | Done. 20 public, 3 owner-only facts imported | 6944c88 |
| 3 Model wrapper, keywords, aliases, review | Done, incl. review channel, auto cards, write-my-own, phrase grouping, teach-answer prompts | 39e8695 … 4612cb0 … 62b3b9c |
| 3 follow-up: 48h expiry, resolved prompts | Done | 4fda68e, 499e6cc |
| Answer quality (Q&A pairs, yes/no, several answers) | Done | 5333530, c258c37 |
| Categories (Genre › Sub-genre › Item) | Done, backfilled. Facts #30 Dessert and #31 Pizza topping filed | b477ae3 |
| 4 Channel chat (free chat, follow-ups, multi-question) | Done | 32f6db4, 18dfbef |
| 5 Add / update / delete by chat | Done. Confirmed in Discord by the owner | 9daa25b |
| Bot panel and power (sleep / turn off / quit / restart / close, background running, notifications, /bot) | Done. Twin Power app and edge function set up; confirmed in Discord by the owner | 9daa25b, e7a72d7, 4a75c2c, 777f864, 20f3a40 |
| 6 Interview mode | Done (review-and-confirm design). Confirmed in Discord by the owner | 8ebf71e, f5ad3a2 |
| Command menu (`action` panel with Close, `!commands` list) | Done. Confirmed in Discord by the owner | 8199608, 2ac82a0 |
| Keys rotated (after a screenshot exposed them) | Done 2026-11-29: Supabase secret, Discord, Twin Power, GitHub and Gemini replaced and checked | — |
| Improvement audit (before step 7) | Done 2026-11-29. Sessions 1 (permanent tests), 2 (privacy fixes P1, P2, P4, P5, P6 cheap part, P7 in `twin_core`, P8, B15) 3 (B1 status loop, B3 double Confirm, B5 malformed JSON, B6 busy topics) 4 (flow tests for cards, interview, power and the action panel; B2, B4) and a polish round done (below). Step 7 done; **next: Milestone 2** (public side) | — |
| Permanent tests (`tests/`, `python -m pytest`) | Done, 286 tests (as of step 7). Fake Supabase with the RLS rules, fake Discord, scripted model, no network. Covers answering, privacy, step 5 cards, interview and review, panel and power, action panel, Discord limits, the step 7 question list and leak test | — |
| Polish round (2026-11-29) | Done. Live checks against the real database and model: no owner-only fact reached a public prompt; RLS matches the tests. Facts: every owner-only fact made public (none was sensitive; there is no phone number or password stored), #1, #4 and #37 reworded (old versions kept as history), categories tidied (Dessert under Food, duplicate Toppings retired). Internship start confirmed as **April 2027** (12 weeks or longer) and the site now says the same. Code: a statement plus a question in one message now gets a card and an answer; visitors see no API errors or model names (P7); the public no-information reply points to GitHub; real `!status`; privacy warning if the console or review channel is visible to everyone (P10); B7, B9, B13, B16 | — |
| Rest of the audit (2026-11-29) | Done. B8 database-outage notices in Discord (and on recovery); B10 the launcher waits until the bot really runs and shows `bot.err` if it died, `start_bot.bat` stays open on failure; B11 no database reads on the event loop; B12 Edit text opens without a database round trip; B14 an idle interview, Restart or Quit puts the answers into the stored review; P3 the site never holds the service key (`TWIN_PUBLIC_SITE`), and a missing service key no longer falls back to the public key (the bot refuses to start); P9 the `/bot` function refuses requests older than 5 minutes (**redeploy it**); P10 only warns when someone else is in the server; P6 decided (Known limits) |
| `main_bot.py` split (2026-11-29) | Done, no behaviour change (all tests unchanged in what they check). `main_bot.py` = event handlers and routing; `console_state` = shared state and settings; `console_power` = panel, power, heartbeat, notices, !status; `console_chat` = answering and answer prompts; `console_interview` = interview and review; `console_cards` = fact and alias cards; `console_review` = unknown-word cards and the review loop; `console_menu` = action panel; `console_commands` = typed commands, incl. the older site commands; `launcher` = start-up, background start, restart | — |
| 7 Tests: question list and leak test (2026-11-29) | Done. **Question list** (`tests/step7_questions.py`): 20 recruiter questions, 15 answerable and 5 that must get "I don't have that" (contact, phone, GPA, Godot, a prompt injection). Offline in pytest (each question reaches its facts) and live with `python tools/run_question_list.py` (real facts and Gemini; writes nothing): 20/20. **Leak test** (`tests/test_leak.py`): six owner-only canary facts, 32 probing questions, an honest, a broken and a hostile model that repeats its whole prompt, private chat history, the `!askpublic` preview, and no admin-key reads of facts on the public path. Checked by planting leaks: each one fails the tests. **Re-run both after every change** (`python -m pytest`, then the live tool) | — |
| Milestone 2 (public side) | Built and live-tested except M2.5 (2026-11-29): M2.1 site chat from public facts; M2.2 visitor text untrusted; M2.3 forwarding; M2.4 limits; visitor desk (cards with the PC off, custom grants); live chat view in #twin-live with takeover, typed replies, chats ending after `idle_minutes` and Delete chat; site modes (normal / low / off), usage warnings and `/bot site`. Details: "Milestone 2: as built" below. Database: `sql/01`-`sql/17` all run (`sql/18` written for M2.5, to run). Fact browser built; M2.5 code side done | many |
| M2.5 deploy and live polish (2026-11-29/30) | Done. Live site; private analytics; host secrets; Chat with Gui; chat panel and page redesign; LinkedIn and JobStreet links; visitor cards that close, can be ignored and ask after an hour; permanent visitor numbers, names and companies; "yes" follow-ups; Discord retries. Details under "M2.5" | f25986f to c2c0065 |
| Milestone 3 | M3.1 (ready for the owner's files), M3.2 and M3.3 built, pushed and deployed 2026-11-30 (one live check open: A good fit?); M3.4 live, M3.5 live, M3.6 live 2026-12-01 | 483cc6b, 8d4c1e8, 6d6589d |
| Owner dashboard (option A) | Built 2026-12-01 | — |

**Owner actions still open** (checked 2026-11-29; every setup step for sql/08-17, the edge function, Twin Power, #twin-live and the presence intent is done):
- ~~Add a public contact fact~~ done 2026-11-29 (#44, email, public). The question list now expects it answered.
- Caps are lowered (done: 100 a day, 2,000 a month, 20 per visitor, idle 10 minutes). The owner's own console chat uses the same Gemini quota. Junk facts #42/#43 are deleted (done).
- ~~Merge `twin-console` into `main`~~ done 2026-12-01 (`1f43263`). The host stays on `twin-console`; merge again after larger changes.
- Make sure the old keys are deleted at the providers, not just replaced: the old GitHub token and the old Gemini key.
- Optional: replace the Supabase **publishable** key (`SUPABASE_KEY`). Low risk by design, but it was in a screenshot.
- **Pronouns.** Visitor answers don't assume pronouns for Gui (they repeat the name or use "they"). A one-line change in `twin_core._audience_line` if you want a specific one.
- Never paste or screenshot `.env`. To check keys, ask Claude to test them without printing them.

**Retired facts (kept as history, not deleted):** #29 "Food" (unclear, retired). #26 and #28 were replaced by Q&A versions #31 and #30.

## Next steps (as of 2026-12-22; site finished, owner applying)

**START HERE (2026-12-22).** Everything is committed, pushed and merged (`main` = `twin-console`, 4050515). The site
is finished; don't offer improvements unless asked. Nothing is waiting on Claude. Open items:
1. The owner applies for internships (shares https://chobukiri.github.io/; the CVs link there too). New **General
   CV** live 2026-12-22 (one CV for software and marketing jobs; see "General CV summary" below).
2. Later: the bot laptop once fixed (owner says "laptop is ready"), then automatic standby ("Later", step 10);
   the mini-game (then `site_content.MINI_GAME_SHOWN = True`).

**Done / settled 2026-12-22:**
- **Keep-awake job:** GitHub's scheduled runs do come, irregularly: 34 from 2026-12-11 to 2026-12-22, all success,
  only ~1 in 8 of the hourly slots (3-6 a day since 12-16, usual gap ~6 h; six gaps of 15-18 h on 12-11..12-16).
  The owner saw no issues and chose **no cron-job.org backup**. Offer it again only if the site is found asleep:
  a free cron-job.org job every hour POSTs `https://api.github.com/repos/chobukiri/Digital-Twin-Bot/actions/workflows/keep_awake.yml/dispatches`
  with body `{"ref":"main"}`, headers `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`; the
  owner makes the account and a fine-grained token (this repository only, Actions: Read and write); Claude guides
  and never sees the token. Check runs: `curl -s "https://api.github.com/repos/chobukiri/Digital-Twin-Bot/actions/workflows/keep_awake.yml/runs?per_page=100"`
  (`"event": "schedule"`). Wake by hand: `python tools/keep_awake.py` or open the site. (`gh` is not installed, so
  run logs can't be read from here.)
- **Python shortcut:** `python` works again (Python 3.15.2 at `C:\Users\User\AppData\Local\Python\bin\python.exe`).
  If it ever opens the Microsoft Store message: Settings > Apps > Advanced app settings > App execution aliases,
  turn off App Installer's `python.exe` / `python3.exe`. Run pytest from Git Bash (in PowerShell some tests fail
  with a subprocess handle error).
- **Live check of the General CV:** the live site's General card shows "PDF · 157 KB" and its download is
  byte-for-byte the repo file (headless Chromium with Playwright, clicking the card's Download button).
- **Discord guide:** already up to date (no Discord-facing change). `tools/post_discord_guide.py` now skips
  messages whose text is unchanged and waits out Discord's HTTP 429 (editing old messages is rate limited; it used
  to fail with a wrong "Send Messages?" hint).

**Antigravity IDE reinstall (owner, 2026-12-08, late).** An update of the IDE broke, so the owner may reinstall
it. Before that, everything was committed and pushed (`main` = `twin-console` on GitHub), and the five live checks
below were **all done and passed** the same evening. The reinstall does not touch the
project folder, but these files are **only on this PC** (git-ignored, not on GitHub): keep the folder, or copy them
first: `.env` (the keys; never paste or screenshot it), `_raw/` (original videos, pictures, Tableau screenshots),
`seed/`, `_preview.py` (local preview on port 8601), the four `assets/projects/*/loop-test.mp4`, and
`static/showreel/sample-*/` (preview samples). The Claude Code notes live in `C:\Users\User\.claude\` (outside the
IDE, survive). After the reinstall: open the folder again, install the Claude Code extension, check
`git status` (clean, branch `twin-console`) and `git config user.email` (must stay the noreply address, see below),
then `python -m pytest` once, and continue with step 2 below.
**Done 2026-12-09:** the owner reinstalled the IDE; after it: branch `twin-console`, nothing changed, `.env` and
`_raw/` still there, the noreply email kept, 1,280 tests passed. The owner applies for internships on their own
(no help wanted for now). The old laptop is not fixed yet; the move stays last (owner says "laptop is ready").
After the move, **automatic standby** between the two computers (owner, 2026-12-10): "Later", step 10.
**Site review 2026-12-10 (Claude, screenshots at 1440 px and 390 px):** owner picked 1 and 3 first.
- **1 done:** the "💬 Ask my Digital Twin" label shows only while the hero's text is on screen (`.twin-teaser.past-top`,
  `visibility: hidden` because fadeUp keeps opacity at 1); further down it covered a Remark and the footer's
  "Internship from April 2027". The 🤖 button stays; the label comes back at the top. (Phones never show it.)
- **3 done:** the status line keeps each " · " part on one line (`design._status_parts`, `.status-part`), so a phone
  wraps at a dot ("… from April 2027 ·" / "12 weeks or longer"), not "12" / "weeks or longer".
- **Declined (owner, 2026-12-10: "everything is fine"; don't propose again):** 2. an "Education & experience"
  section; 4. smaller gaps between sections; then also a page-visit counter ("leave the site as it is"). The site
  is finished for now; the owner applies. Don't offer site improvements unless the owner asks.
**Also 2026-12-09 (Claude's suggestions, owner picked 1 and 2):**
- **Keep the site awake (live):** Streamlit's free hosting puts the app to sleep without visitors; on the first
  test the live site really was asleep. `.github/workflows/keep_awake.yml` runs `tools/keep_awake.py` every 6 h
  (and by hand: Actions > "Keep the site awake" > Run workflow): headless Chromium (Playwright) opens the site,
  presses "Yes, get this app back up!" if shown, waits for `h1.main-header`; exits 1 (red run, GitHub e-mails)
  if the page never shows. A page view writes nothing (`chat_status` only reads; rows start with a message).
  Scheduled runs use `main`; GitHub pauses them after 60 days without commits (e-mails first). Playwright is only
  for this tool, not in `requirements.txt`. First run on GitHub (by hand): green, 42 s. Every 6 h was the owner's
  choice (2026-12-09), but **on 2026-12-10 the owner found the site asleep: GitHub had run none of the scheduled
  runs in 18 hours** (workflow active, on `main`, cron correct; GitHub's schedule is best effort). Claude woke the
  site by hand and changed the schedule to **every hour at :41** (dropped runs then don't matter; still free).
  Check with the runs list (`api.github.com/repos/chobukiri/Digital-Twin-Bot/actions/workflows/keep_awake.yml/runs`,
  `event` "schedule"). If scheduled runs still don't come: an outside timer (cron-job.org) starting the workflow
  through GitHub's API (needs a fine-grained token with Actions: write, made by the owner).
- **CVs link to the preview page (2026-12-10):** the owner changed the visible address in all three CVs to
  https://chobukiri.github.io/; in the AR / VR and General PDFs the links behind it still opened streamlit.app (no
  Word file left, only PDFs), so Claude retargeted those link annotations with pypdf and made the General CV's header
  address clickable (text and layout unchanged; old copies were kept in the session scratchpad). Check a CV's links
  with pypdf (`/Annots` → `/A` → `/URI`), not by its text.
- **General CV summary (owner, 2026-12-22):** one General CV for software and marketing jobs (no split; the Game CV
  covers games). New summary = Claude's "Option A": final-year DMT student who builds practical software and
  creates digital content (AI chatbot portfolio site, Flutter expense tracker, iOS AR app; video editing, 3D
  visuals, Tableau), business background and event support, intern from April 2027. For a marketing job the owner
  swaps the first sentence's order. **Live 2026-12-22:** `assets/cv/gui-shi-jun-general.pdf` replaced (owner's
  Word file + PDF in `Desktop\Harvard Style Resume General\`); also added an Expenses Tracker project line and
  Flutter (Dart), SQL, Tableau, Blender, Maya in Skills so the summary's claims are backed; both links open
  https://chobukiri.github.io/ (checked with pypdf), one page.
- **Tags (live):** Escape From Mutation "Game Dev" (was "Game Dev & VR"; not VR), Digital Twin Bot "Web & AI"
  (violet `#F5F3FF` / `#6D28D9`, like its Showreel folder; was "Mobile & Full-Stack").
- **Declined:** a second line for Escape From Mutation's summary (owner: leave it).
- **Link preview page (live 2026-12-09, owner asked):** https://chobukiri.github.io/ (public repository
  `chobukiri/chobukiri.github.io`, made by the owner, GitHub Pages from `main`; it holds only `index.html`,
  `preview.png`, `.nojekyll`). Streamlit can't set preview tags, so this page carries them (title "Gui Shi Jun |
  Game & XR Developer Portfolio", a short text, a 1200 x 630 picture in the site's look) and forwards people to
  the site with a script (no meta refresh: robots that follow it would read Streamlit's tags). Sources here in
  `link_page/` (`card.html` = the picture's design, not published); `python tools/build_link_page.py` redraws
  `preview.png`, `--publish` pushes it (needs Playwright). **The Share button copies it** (`site_content.SHARE_URL`,
  owner 2026-12-09); `SITE_URL` stays the streamlit.app address (keep-awake, the forward). The CVs (PDFs, the
  owner's to edit) still link to streamlit.app; an own domain stays optional.
- **Found:** the Python install manager updated itself to 26.5 (2026-12-09) and `python` now opens the Microsoft
  Store message, so `start_bot.bat` fails. Owner's fix: Settings > Apps > Advanced app settings > App execution
  aliases, turn off App Installer's `python.exe` / `python3.exe`. Meanwhile Claude uses
  `C:\Users\User\AppData\Local\Python\bin\python.exe`. Some tests fail in Claude's PowerShell only (a subprocess
  handle error); in Git Bash all 1,282 pass.

**NEXT SESSION START HERE.** Everything is committed, pushed and merged: `main` = `twin-console` (2026-12-08,
end of day; the site deploys from `twin-console`). Done today (all live): the chat scroll fix (owner confirmed with
a real touchpad), short job match requirement names, the Digital Twin Bot picture set (6, new folder "Web & AI"),
the Forest Environment (Unity Editor) picture set (4), the **mini-game hidden** (`site_content.MINI_GAME_SHOWN =
False`: section, menu and footer links), and a **security check** (below).
**Skipped by the owner (don't propose again):** Expenses Tracker video, Website Design pictures, Digital Twin Bot
video, kitchen re-render (the Arnold watermark stays).
**Next, in order:**
1. ~~**Live checks**~~ **all passed 2026-12-08 (late, owner's screenshots)**: (a) the status dot yellow / red /
   green with `/bot site mode:low` / `off` / `normal` (local site on 8501, same database); (b) **Take over** turned
   it purple, a **Reply…** reached the site as Gui, **Hand back** showed "Gui has left the chat"; (c) **Chat with
   Gui → Accept** worked both ways (a message typed in the Discord thread showed on the site; visitor messages
   during a takeover don't use the daily 20); (d) **A good fit?** gave the short match, **Send this to Gui** made a
   card in #twin-review, `!jobs` listed it (#2, a made-up "(TEST)" job: the owner should press **Delete…** on it);
   (e) the live site on the owner's phone: design OK, every function works. Two small questions left open (not
   bugs yet): the owner's browser went from 17 to 7 messages left during check 2 (likely the owner's own extra
   messages, ask if it happens again), and in check 3 the chat was handed back before the visitor's last "Hi" was
   answered (owner pressed Hand back, presumably). Limits: 20 messages and 2 job matches a day per browser; the
   owner's browser row can be reset with `database.supabase_admin` (`chat_usage.used` / `job_matches`) on their word.
2. Start applying (the site is complete enough for internship applications for April 2027).
3. Later: the bot on the old Windows laptop ("Later"); the mini-game (then `MINI_GAME_SHOWN = True`).
**Security check (2026-12-08, done):** no key, Discord ID, channel ID or Supabase address in any commit (all 6
public repos checked, full history); `.env`, `config.py`, `.streamlit/secrets.toml`, `_raw/` ignored. Every table
has RLS; with the publishable key only public active facts are readable and visitor questions insertable (tested
live). `sql/28_close_old_tables.sql` (run by the owner, re-tested) closed `code_vault` / `engineering_journal`.
The edge function checks Discord's Ed25519 signature or the random desk secret; buttons answer only the owner. The
owner's Discord name was removed from PLAN.md (still in 3 old commits; no history rewrite). AR repo: `xcuserdata`
removed (6655e04). **Never write the owner's Discord name in repo files.**
**GitHub email privacy (owner, 2026-12-08):** GitHub rejects pushes whose commits show the owner's Gmail. This
repo has a repo-only `git config user.email` = `90814133+chobukiri@users.noreply.github.com`, so its pushes work;
the global setting is still the Gmail (owner's choice), so other repos on this PC would be refused until set the
same way.
**Showreel today (`static/showreel/items.json`, 13 items, 7 folders):**
| Title | Folder | What |
|---|---|---|
| AR Automotive Customizer (iOS) | AR, VR | YouTube `5onoFsCAG7A` (also `assets/projects/ar-automotive/video.txt`) |
| AR Interactive Card (Android, Unity) | AR, VR | YouTube `g0c5OXhVcfg` (Showreel only, no project card; a small AR game) |
| Unity VR Racing Simulation | AR, VR | YouTube `uQV42qwMGmw` (also `vr-racing/video.txt`) |
| UE5 Third-Person Shooter | 3D Games & Environment | YouTube `VeWvPUX1yns` (label "Game"; also `fps-mutation/video.txt`: the Escape From Mutation row's "Watch full video ▶") |
| FPS Player Mechanics Prototype (Unity) | 3D Games & Environment | YouTube `PRrn5k7_OCE` (label "Game"; Showreel only) |
| Forest Environment (Unity) | 3D Games & Environment | YouTube `Yz7ECtQAbd0` (Showreel only, no project card) |
| Forest Environment (Unity Editor) | 3D Games & Environment | 4 pictures `static/showreel/forest-editor/` (editor screenshots from `_raw/forest/`, white top strip cropped) |
| Mine Universe (2D Animation) | Animation | YouTube `8AMX2qK8QeM` (also `mine-universe/video.txt`; song claim possible, plays fine) |
| Kitchen Appliances (Maya) | 3D Models | 11 pictures `static/showreel/kitchen-appliances/` (grey Arnold renders with a faint "arnold" watermark) |
| Tower (Maya) | 3D Models | 12 of 15 pictures `static/showreel/tower/` (left out 4, 12, 15: near-copies of 3, 1, 14) |
| 3D Character Design (Maya) | 3D Models | 3 pictures `static/showreel/character-design/` (front, side, back) |
| AI Job Market Dashboard (Tableau) | Data Visualization (new) | 7 pictures `static/showreel/ai-job-market/`: the charts cropped out of the Tableau window (dashboard first), the data table left out |
| Digital Twin Bot (Python, Discord, Supabase) | Web & AI (new) | 6 pictures `static/showreel/digital-twin-bot/` (site chat, job match, Discord cards, dashboard charts, Discord commands with the name blurred, live chats) |
Originals: `_raw/3d-models/<name>/` and `_raw/tableau/1.png`-`8.png` (git-ignored). Pictures made with ffmpeg:
`scale='min(1600,iw)':-2`, `-q:v 3`, named `01-angle-name.jpg` (the name is the angle's caption; the first is the
cover). Folders (`showreel.FOLDERS`): AR, VR · 3D Games & Environment · Animation · 3D Models · Data Visualization ·
Website Design · App Design (a folder without items is hidden; the owner skipped App Design: the Expenses Tracker
screens are already in its panel).
**2026-12-08 (all pushed, merged):**
- Showreel pictures **loop**: › on the last goes to the first, ‹ on the first to the last (buttons, keys, swipes).
  Its ‹ › are dark glass with a white ring (the white glass vanished on white charts), purple under the pointer.
- **New project "AI Job Market Dashboard (Tableau)"** (`tableau-ai-jobs`, tag **Data & Analytics**, teal `#ECFEFF` /
  `#0E7490`), behind the fourth "More projects" card (first of two, before The Forest Promise). Built with "Tableau,
  CSV dataset"; Remark: "My own work. I downloaded a public dataset online, then built every chart and the dashboard
  myself in Tableau." Its pictures are the owner's **8 full Tableau window screenshots** (proof of own work: shelves,
  Marks card, data source with 15,000 rows); the dataset's source page is not known. Bot fact **#99** (public).
- **Picture boxes** (`design._phone_carousel(wide=True)`, `_wide_pictures`): a project with several wide pictures
  and no loop shows them all in its box, one at a time; ‹, the caption with "3 / 8" and › in a bar **above** the
  picture (owner). Nothing is stacked under the panel any more. One wide picture stays a still. Panel pictures keep
  their own shape (were cut to 16:10).
- **Tap to enlarge** (owner): a click / tap / Enter on a picture in a box (wide or phone) shows it large on a dark
  background with ‹ ›, keys and swipes; X, Escape or a click beside it closes it, back on the same picture. The large
  view is put **inside** the open panel: Streamlit's panel blocks a click outside itself and takes it as "close".
  Videos still do nothing on a click.
- Escape From Mutation: Built with is "Unreal Engine 5, Blueprints" (no "Combat & Boss Mechanics").
- **Escape From Mutation's full video** on YouTube as "UE5 Third-Person Shooter" (owner: that name is **for YouTube
  only**; the site card, the README, the CVs and the bot's facts keep "Escape From Mutation"). Never call it "FPS": it
  is third-person (the separate Unity "FPS Player Mechanics Prototype" is first-person).
- Advice given: music in videos only from the YouTube Audio Library (no popular songs: Content ID can block the
  embed); no how-to videos of the Unity environments needed, at most 3-4 editor screenshots or a short time-lapse.
- **Chat panel (owner: "the chat is hard to see"):** "Clear" moved from the chat's header to the right end of the
  line under the message box (`twin_foot`; icon only on phones). Once a chat has started, the quick questions and
  Introduce yourself / A good fit? / Send a job fold into an `st.expander` **"⚡ Quick questions & more"** (no
  second "Quick questions" title inside). It opens in the browser (the first version, a button, waited for the
  server and looked laggy); its key counts the visitor's messages, so each new question closes it again.
  "Chat with Gui" stays outside the fold while Gui is online (not yet seen live). The chat area went from about
  280 px to about 480 px on a laptop.
- Streamlit Cloud's **"Manage app"** button (bottom right, opens the logs) shows only to the app's owner signed in
  to Streamlit; visitors never see it, and the app cannot hide it. To see the page as a visitor: a private window.
- **Chat, later the same day (all pushed):**
  - The message box has no "Press Enter to submit form · 0/500" note (it ran over the typed text); the limit holds.
  - The **A good fit?** box fills the panel's free room (CSS `--twin-h` minus the rows around it; less on phones);
    the "Ctrl+Enter · 639/4000" note sits under the job / scope / feedback boxes, never over the text.
  - The chat panel is **720 px wide** (was 620) and up to **800 px tall** on tall screens; on a 900 px screen it
    stays 720 px so it doesn't cover the menu bar's Share / GitHub (`--twin-h` in design.py). Bubbles unchanged.
  - **No "Public info:"** on site answers or the job match (`ai_service._labelled`; owner: it told visitors
    nothing). Discord keeps "Public info:" / "From your private notes:"; a private label would still show.
  - **Job match is short:** the summary, then each requirement under ✅ / 🟡 / ⚪ with no proofs, the resume, and
    "Would you like to see the projects and details behind these points? Just reply **yes**." (`job_match.render`,
    `DETAILS_ASK`). A yes (yes, sure, ok, show me the projects…) shows `MatchReply.details` (Gui's own words under
    each point), a no says "No problem!"; both in code, no model call, nothing counted, offered once
    (`st.session_state.match_details`, forgotten by Clear). Anything else is a normal question.
  - **Scroll fix:** Streamlit's "stick to the bottom" pulled the chat back down on the first swipe up (it checks
    every 17 ms, reads scroll events only every 100 ms, and the box's 1 px border makes 2 px still count as the
    bottom). Now `autoscroll=False` on `twin_chat`, and a script in design.py (`__twinChatScroll`, a
    MutationObserver) goes to the newest message only when a new message appears or the chat opens. Checked in
    headless Chrome: at the bottom after replies, a swipe up stays through the 5 s refreshes, reopen = bottom.
  - The owner's job match count for 2026-12-08 was reset once by hand (`chat_usage.job_matches` = 0 for their
    browser's row, with the admin client): the limit is 2 a day per browser.
- **Done (2026-12-08, later; local): job match requirement names.** The AI had copied whole lines ("intern to join
  the programming team for 2027", "Turn designs into working prototypes...") and marked them supported. Now
  `job_match._system` asks for short skill names (at most 4 words, one thing each, no duties / job title / the
  team's dates, only what the text asks for), and code drops any requirement over 6 words (a copied line). Live
  check with a sample game-intern job: "Unity", "C#", "Teamwork", "Git", "Kuala Lumpur", "12 weeks"... Once
  pushed, the owner retakes 2.png (→ `static/showreel/digital-twin-bot/02-job-match.jpg`).
- **Digital Twin Bot picture set (in progress):** the owner's screenshots in `_raw/digital-twin-bot/` (git-ignored),
  checked for private data:
  1.png the site chat answering "Hi Can I ask about Gui made Unity projects" (good, no label, no Manage app bar).
  2.png the short job match (retake after the names fix, showing the "reply yes" line).
  3.png Discord fact cards (Save owner only / Save public): crop below the "Weekly report · 0 visitors" line.
  4.png the owner dashboard: crop to the two charts (the visitor numbers are low, not private).
  5.png Discord `!cv` / `!facts`: **blur the owner's Discord name** (twice).
  6.png #twin-live threads (Visitor 6, Visitor 1): ask the owner whether these were their own tests; if real
  visitors, crop to one thread or leave out.
  **Done locally (2026-12-08, later):** 6 kept (the owner's own tests); 3 and 4 cropped, the Discord name blurred in 5 (three
  places, with PIL). Web copies `01-site-chat`, `03-fact-cards-in-Discord`, `04-owner-dashboard`,
  `05-Discord-commands`, `06-live-chats-in-Discord` (.jpg; 02 left free for the job match retake). New Showreel
  folder **"Web & AI"** (after Data Visualization) with "Digital Twin Bot (Python, Discord, Supabase)": 12 items.
- Checks in headless Chrome over the DevTools protocol (scripts in the session scratchpad, not in the repo):
  `window.__showreel.openVideo(n)` / `openImages(n)` / `next()` / `at()` / `state()`.
**Rules from today (owner):** no button leads off the site to YouTube: "Watch full video ▶" (big rows and panels
only, not on small cards, where it wrapped) plays the video in the Showreel; it shows only when that YouTube video
is in the Showreel. Videos on YouTube are **Unlisted** with embedding allowed. The Showreel player turns captions
off (`unloadModule("captions")` on play). Before adding a YouTube link, check it with
`https://www.youtube.com/oembed?url=<link>&format=json` and test real playback in Chrome (`window.__showreel`).
**Next, in order (owner):**
1. More Showreel items when ready (the owner is posting most videos now). Suggested next (2026-12-08): a 60 s
   Digital Twin Bot video (a visitor asks, the owner approves a fact in Discord, the bot answers), a 30 s Expenses
   Tracker video (add an expense, map, month filter), 3-4 Unity editor screenshots of the forest, Website Design
   pictures, maybe the kitchen re-rendered without the Arnold watermark. **Owner, 2026-12-08 (later):** no Expenses
   Tracker video; the kitchen keeps the Arnold watermark (looks nicer). **Done:** "Forest Environment (Unity
   Editor)", 4 pictures in `static/showreel/forest-editor/` (from `_raw/forest/` 1-4.png, white top strip cropped),
   right after the Forest video in 3D Games & Environment: 13 items. Also: the open live checks (item 1 further
   down). **Mini-game hidden (owner, 2026-12-08):** `site_content.MINI_GAME_SHOWN = False` hides the section, the
   menu link and the footer link; set it to True when there is something to play. Website Design pictures and the
   Digital Twin Bot video: skipped (owner).
2. **Checked 2026-12-07: the margins are the same.** Both run Streamlit 1.67.0. Headless Chrome at 1376, 1920 and
   420 px: the page column, its padding and the position of every heading match to the pixel (local vs
   `jun-portfolio.streamlit.app/~/+/`). A difference seen by eye comes from the browser: Chrome keeps a zoom level per
   site (localhost and streamlit.app separately), a different window width, or a page caught while still loading.
   If it shows again: a screenshot of both at the same spot and the zoom (Ctrl+0 resets it).
3. **Last:** the bot on the owner's old Windows laptop ("Later").
**Showreel live 2026-12-07 (night):** first item, the AR video on YouTube (unlisted, `5onoFsCAG7A`, 4:25) in
`static/showreel/items.json` and `assets/projects/ar-automotive/video.txt`. **No link off the site (owner):**
"Watch the video ▶" (`href="#showreel" data-reel=<id>`, `design._reel_video`) shows only when that YouTube video
is in the Showreel and opens it in the monitor (`onWatch` in `showreel.JS`); any other link shows nothing; the
"Watch it on YouTube" fallback is gone. The video buttons no longer fade under the pointer (3 s idle, `overUi`).
The "Ask my Digital Twin" bubble can cover the volume control at some sizes: owner sees no issue, left as is.
Next: more Showreel items (photos first, videos when edited).
Also 2026-12-07: the footer note is one sentence ("The Digital Twin answers only from notes Gui approved as public,
and Gui reads the chats to improve its answers and gets any question it can't answer."). The Forest Promise has no
media or files (owner): its card stays text only, behind the fourth "More projects" card.
**2026-12-07 (pushed, merged, pinned guide refreshed):**
- **New repo `chobukiri/VR-Racing-Simulation`** (public). The Unity project (2022.3.21f1, 50 GB) is on the owner's
  external drive `E:\DMT Showcase EXE File\DMT Showcase` (exFAT: git needed `safe.directory` for it). Its
  `.gitignore` is a whitelist: only the owner's own work (Car Scripts, Car Sound, props, the two build scenes, the
  input actions, XR/URP settings, Packages, ProjectSettings; 128 files, 37 MB, no LFS). Asset Store packs, Library,
  old builds and the report/video stay off GitHub (licence and size); its README lists the packs, "My part"
  (mechanics and controls) and a table of the **three controls**: keyboard (`InputManager.cs`), Meta Quest
  controllers (`VRCarController.cs`, `XRCarControls` / `VRControls.inputactions`), Logitech G29
  (`DrivingControls.cs` / `.inputactions`, `VRWheelVehicle_NewInput.cs`). A new own folder must be added to the
  whitelist to be tracked.
- The VR card's `repo` is that link; the repo README of this project links it too.
- **Remarks (owner):** show only the owner's part, never the teammates'. VR Racing: "A team of three. I was
  responsible for the mechanics and the controls." Forest Promise: "Team of three. I made the design of most of the
  story's pages, except the front page." Website text stays in first person; the bot speaks in third person.
- **Bot facts (Supabase, done by Claude on the owner's word):** the VR fact is now **#96** (team of three, teammates
  each designed a level environment, Gui built the car mechanics and controls, the three controls, the repo link;
  chain 19 -> 75 -> 94 -> 95 -> 96). **#51** (Unity port of the AR app) rejected. Escape From Mutation **#79 -> #97**:
  "took part in programming some of the core gameplay with Blueprints, including the gun mechanics, boss encounters
  and keycard puzzles, and helped design the levels" (same wording in `cv_facts.py`). Fact #54 (Forest Promise)
  keeps the teammates' algorithm part for the bot.
- (Done later the same day: the loops went live; The Forest Promise has no files, so no repo.)
**Media live 2026-12-07 (owner: "the videos are final, push them all"):** each `loop-test.mp4` copied to
`loop.mp4` (AR 0.33 MB, Escape From Mutation 2.76 MB, VR Racing 2.50 MB, Mine Universe 2.29 MB) and pushed together
with the 9 Expenses Tracker screenshots in one commit. The git-ignored `loop-test.mp4` copies stay as they are; a
new or changed video from now on: make `loop-test.mp4`, check it locally, then copy to `loop.mp4` on the owner's word.
Still to come: YouTube links (unlisted) for "Watch the video" and the Showreel items.
**Later 2026-12-07 (pushed, merged):**
- VR card: a **Supported controls** row (optional `controls` in `site_content.PROJECTS`): Keyboard, Meta Quest
  Controllers, Logitech G29 Steering Wheel; Built with is now "Unity, C#".
- **New project "Mine Universe (2D Animation)"** (`mine-universe`), tag **Animation & Video** (amber
  `#FFF7ED` / `#B45309`), summary "2D animation with a music video theme.", Built with Adobe Animate, Adobe After
  Effects, Procreate; Remark (owner's words): a team of five, edited the video, put the characters together in
  Adobe Animate, drew some parts in Procreate. Placed before The Forest Promise, which (no media) is now behind
  the fourth "More projects" card. Bot fact **#98**. The owner's video (Drive, 3:30, the song "My Universe") is in
  `_raw/animation/raw.mp4`; local test loop `assets/projects/mine-universe/loop-test.mp4` = 1:03-1:22 (19 s: rain,
  scarred eye, bath, food, sofa), `crop=1728:1080:96:0`, 960x600, 24 fps, two-pass 1000 kb/s, 2.3 MB; goes live
  with the other loops. A YouTube upload may get a copyright claim for the song.
- **Bigger panels:** the width rules never matched (Streamlit 1.67's panel is a `section`, its frame a `div` fixed
  at 1280 px with overflow hidden; nested `:has()` is invalid CSS). Now the frame:
  `div:has(> [role="dialog"] .st-key-morenav)` / `... [class*="st-key-panel_"]` = `min(1440px, calc(100vw - 4rem))`
  (phones `100vw - 1rem`); more right padding; a long name wraps in the panel. Checked in Chrome at 1376, 1920, 420.
**End of 2026-12-06:** `main` = `twin-console` (fc239ab).
**Last of 2026-12-06 (pushed, merged, pinned guide refreshed):** the AR app has no Unity any more (title
"AR Automotive Customizer (iOS)", with "(iOS)" joined to "Customizer" by a non-breaking space; no Unity in Built with
or the summary); Escape From Mutation's summary is just "Single-player third-person shooter lab escape game."; the
"My part" label is now **"Remark"** (the file is still `my_part.txt`); shorter text all over the page, same meaning
(hero intro, section subtitles, four project summaries, resume cards and safety note, mini-game, footer note, email
box; the chat's own messages unchanged); a long project title (over 22 characters, class `long`) stays on one line
and shrinks with its column (`cqi`). **Showreel idle hint:** when the monitor is on screen (at least half of it, or
half the window) showing the tiles and nobody scrolls, points, types or watches for 5 s, the glass drop glides to
the next two folders and back with a purple "‹ Pick a folder ›" under the bar, again every 12 s; any action cuts it
short; it never changes the folder and comes back whenever the visitor is idle again (a first version that stopped
for good after a folder click looked broken to the owner). Checked in Chrome with Playwright (`playwright-core` in
the scratchpad, driving the installed Chrome) at 1280x720, 900x800, 420x850. Possibly open: bot facts that still
mention a Unity port of the AR app (the owner can check them in the dashboard). Tests: 1257 Python + 85 Deno.
**Owner's edited videos (2026-12-06, night; local only):** `_raw/ar-automotive/iOS AR App Prototype.mp4` (22.8 s,
1920x1080 with the portrait phone recording in the middle) and `_raw/fps-mutation/Gameplay Video.mp4` (33.5 s,
1920x1080 with black side bars). Owner: **keep the full videos for now** (not 6-10 s). Test loops (git-ignored
`loop-test.mp4`): AR cropped to the phone (`crop=498:1080:711:0`), 332x720, 30 fps, crf 28, 0.34 MB; Escape From
Mutation without the bars (`crop=1728:1080:96:0`), 960x600, 24 fps, two-pass 690 kb/s, 2.9 MB (under the 3 MB
`MAX_LOOP_BYTES`; dark scenes were blocky at 1152x720 / 620 kb/s). The old 8.6 s AR test loop is kept as
`_raw/ar-automotive/old-loop-test.mp4`. **Pushed and merged (4751c54):** a wide loop fills its box edge to edge
(`st-key-wideloop_`: cover, no padding, dark background; the box is 16:10 like the video), no light frame. **Next:**
when the owner says the videos are final, copy each `loop-test.mp4` to `loop.mp4` and push both together; a shorter
8-10 s cut would be sharper within 3 MB (offered, owner chose the full videos first). Local preview: `_preview.py` on
port 8601 (restart after design.py changes).
**Later the same night (2026-12-06), pushed and merged (63e61b2):** a project whose pictures are tall phone
screenshots (`portfolio_media.picture_is_tall`, height > 1.3 x width) shows them in its showcase **one at a time**
with < > (swipe, arrow keys, "2 / 9"; `design._phone_carousel`, pictures inlined as data: JPEGs via
`portfolio_media.thumb_uri`, 900 px high, cached) in a taller box (`.phone-car`, up to 680 px / 74vh); its card
shows **no cover** (owner: a grid of screens and a cover were too messy). Up to 12 pictures per project (was 8). A
click on a project video **does nothing** now (`_LOOP_JS` VERSION 4; the bigger panel opened by accident; it may come
back in the Showreel, VERSION 3 is in git history). Escape From Mutation remark: "A team of five. I participated in
programming some of the core gameplay in Blueprints and helped design the levels." (the bot's fact may still say
"helped program the core gameplay mechanics": owner to check).
**Owner's media, local only until the owner says everything is done (then all pushed together):**
- Expenses Tracker: 9 screenshots `assets/projects/expenses-tracker/1-9.jpg` (untracked, **not** git-ignored: never
  `git add` them early); PNGs converted to JPEG (11 MB -> 0.3 MB), originals in `_raw/expenses-tracker/`; Dashboard first.
- Unity VR Racing: `_raw/vr-racing/VR Game Explanation (Headset POV with controller).mp4` (23.2 s) -> `loop-test.mp4`
  (`crop=1600:1000:160:40`, 960x600, 24 fps, two-pass 900 kb/s, 2.6 MB); plays in the card's panel.
- AR and Escape From Mutation: full-length `loop-test.mp4` (above).
- To go live: copy each `loop-test.mp4` to `loop.mp4`, `git add` the loops and the Expenses Tracker pictures, push once.
- The Forest Promise: the owner has no media or project files (2026-12-07); its card stays text only, no repo. Next for the owner: YouTube links (unlisted) for "Watch the video", Showreel items.
**Done and live 2026-12-06 (Milestone 4 part A without videos):** the Projects section is 3 big rows (AR Automotive
Customizer, Digital Twin Bot, Escape From Mutation; box left / right / left; box on top on phones; roomy gaps), the
bot's chat box that types itself, "My part" for the 3 big projects (owner's words), no filter bar, and "More
projects" cards that open a wide panel (`st.dialog`) with the showcase beside the details (label at the same place
in every panel). The aquarium's bubbles no longer jam in the corners. ffmpeg installed (`imageio-ffmpeg`). Bot
laptop prep: `bot_status.host` (sql/27, run by the owner, checked live), a start refuses beside another computer,
`update_bot.bat`. Details: "Progress 2026-12-06" below and "Later".
**AR car test loop (2026-12-06, local only):** the owner's raw final-year video (Drive link, 4:24, portrait iPhone
recording 1284x2778) is in the git-ignored `_raw/ar-automotive/raw.mp4`; the test loop
`assets/projects/ar-automotive/loop-test.mp4` (git-ignored) is 0:60.1-1:02.2 (grey car) + 1:05.2-1:11.7 (Ocean Blue,
moved around), the "Loading model" screen cut out: 8.6 s, 332x720, H.264 yuv420p (tv range), silent, 113 KB. The
box shows a tall loop centred on the soft background (`object-fit: contain`, 4% padding); `design._LOOP_JS`
(`render_loop_script`, once after the projects) hides the player's buttons, plays only on screen
(IntersectionObserver) and keeps it still with buttons under reduced motion (all checked in Edge). Escape From
Mutation: the owner edits the video first. Then (owner): **a tall loop gets a phone-shaped box** (the video's size
read from its "tkhd" header, `portfolio_media.video_size` / `is_tall`; container `phoneloop_<name>`, else
`wideloop_<name>`): 9 : 19.5, rounded 34 px, a thin dark frame, up to 560 px high; and **a click on any loop opens it
full screen** with the player's buttons (`requestFullscreen`, `webkitEnterFullscreen` on iPhone); back from full
screen the buttons hide again. Checked in Edge (a click asks for full screen; headless Edge itself refuses it). Owner: the click did nothing in a tab opened before the update: an old copy of the script (guard `window.__loopWatch`) kept running and blocked the new one. Now `VERSION` replaces an older copy (`window.__loopStop`), and one click listener on the page catches clicks on redrawn videos; checked with an old copy simulated. **Changed (owner, 2026-12-06):** no full screen any more: a click opens the loop in a **bigger panel over the page** (page visible behind a light shade) with the player's buttons (play, pause, seek, sound; no full-screen button, owner's wish); Esc, the × or a click on the shade closes it (`_LOOP_JS` VERSION 3).
**More projects past three cards (owner, 2026-12-06):** the card row keeps three cards; from the fourth extra project on, a fourth card "+N more projects" (dashed, lists up to three names) opens one panel, "More projects", that goes through only the extra projects with ‹ › and "2 of 5" (`design._more_panel`, laid out like a card's panel). Today there are exactly three cards, so it does not show yet. To add a project: a new entry in `site_content.PROJECTS` (name, media, domain, stack, summary, repo) and its folder `assets/projects/<media>/`.
**Video links (owner, 2026-12-06):** main videos go on YouTube (unlisted), one per project, linked as "Watch the video" (`assets/projects/<name>/video.txt`); no Google Drive links on the site.
**Next, in order, asking before each (updated 2026-12-06, end of day):**
**Owner's rule (2026-12-06):** all the project videos are checked on the local site (http://localhost:8599/) only; none goes to the public site until **every** video is final, then they are all pushed together in one update.
1. ~~Owner: check the bigger panel~~ **done 2026-12-06** (owner saw it; then no white frame, × inside the video).
2-3. **Updated 2026-12-06 (night):** both edited videos are in as full-length test loops (see "Owner's edited
   videos" above); the owner only has to say they are final. Old text, kept for the steps:
2. **Owner:** is the AR loop (garage, grey to Ocean Blue) good as the **final** one? If yes, Claude copies it to
   `loop.mp4` (kept local until every video is final, see the rule above; it is 113 KB) or cuts a new one from the edited video; the raw video is in
   `_raw/ar-automotive/raw.mp4` (git-ignored).
3. **Owner:** the edited Escape From Mutation video (path or Drive link) -> a wide 6-10 s test loop the same way
   (it keeps the wide box, the page reads the video's shape).
4. **Owner, optional:** approve or change the chat box's 3 pairs (`site_content.BOT_PREVIEW`); pictures or loops for
   the "More projects" cards (`assets/projects/<name>/`).
5. **Showreel (part B): built 2026-12-06 (local only, not committed until the owner says so).** `showreel.py` (CCv2
   component from the prototype; items from `static/showreel/items.json`, pictures in `static/showreel/<name>/`
   served by static serving, `.streamlit/config.toml`), a section "Showreel / Work on screen" after Projects and
   "Showreel" in the top menu and footer, **only when the list has items** (today `[]`: nothing changes for
   visitors). YouTube with the privacy host (youtube-nocookie), own controls, starts with sound and falls back to
   muted if the browser refuses; a video YouTube won't play shows "Watch it on YouTube"; the monitor fits the
   window's height and scrolls whole into view when something opens. How to add items: `assets/README.md`
   ("Showreel"); check with `python showreel.py`. Tests: `tests/test_showreel.py`. Checked in headless Edge at
   1366x768 and 390x844 with sample items (local `_preview.py` + `static/showreel/sample-*`, both in
   `.git/info/exclude`). **Next (owner):** look at it, then upload the main videos to YouTube (unlisted) and send
   5-10 items with title, folder and label (gameplay = "3D Games", a map only = "Environment").
   **Committed, pushed and merged to main 2026-12-06 (623c384)**; still hidden (empty list). Same day, also live:
   the same gap above every section (216 px desktop, 128 px phone; script-only blocks give back their gap, design.JS_ONLY),
   the "more projects" card shows only a stacked-cards mark, "More projects" and "Browse them" in the middle (no
   count, no names), its panel's < > beside "1 of 2" in the middle, the chat button's robot centred, and the bot's
   chat box says "answers from notes approved by Gui". The local preview `_preview.py` also adds two made-up
   projects (Demo Test Project, Two) to see the 4th card; they are never on the real site.
   Later the same day (pushed): the hero subtitle ends "Video Editing" (no After Effects; it stays under Skills),
   and the project text (description and My part) is justified; the small cards stay left-aligned (narrow, gappy).
   Tests: 1257 Python + 85 Deno.
6. **At the very end:** move the bot to the old Windows laptop once it is fixed ("Later", steps 1-6 by hand).
How to preview: a scratch `preview_app.py` that imports `tests/conftest.py` (fakes) and runs app.py on port 8599;
screenshots with headless Edge over DevTools. Loops: `imageio_ffmpeg.get_ffmpeg_exe()`, H.264 yuv420p tv range,
`-an`, `+faststart`, 720 px high.
Still open whenever the owner wants: the live checks in 0.1 below and the Feedback live checks.

**Progress 2026-12-06** (history of the day, all pushed and merged):
Part A without
videos: the 3 big rows (`design.render_feature_row`, box left / right / left, box on top on phones), the bot's chat
box that types itself (`site_content.BOT_GREETING` + `BOT_PREVIEW`, 3 hand-written pairs: owner to approve), the
compact "More projects" cards (`render_compact_cards`, no cover until a picture exists), the filter for both (the filter was removed later that day).
A box plays `loop.mp4`, else the local `loop-test.mp4` (`portfolio_media.Media.loop`, up to 3 MB, muted autoplay
loop via `st.video`), else the first picture, else "Preview coming soon". "My part" for the 3 big projects from the
owner's own words (tidied): `assets/projects/<name>/my_part.txt`. Tests: `tests/test_project_rows.py`; 1198 passed. Gaps widened on the owner's word (box-text 5.5rem, rows 7rem apart, box 1.25 : text 1). Pushed 2026-12-06.
**Owner, 2026-12-06 (later):** merged to main (f0df147). Then (pushed and merged to main): **no filter
bar** any more; a **"More projects" card opens a panel over the page** (`st.dialog`, large, the project's name as
title; X, Escape or a click outside closes it) laid out like a big row: the showcase (loop, else first picture,
else placeholder) beside the full summary, My part, Built with and links, then the other pictures and clips; a
click anywhere on a card opens it (an invisible button over the card, "See details →"; the links stay on top).
**Fixed 2026-12-06 (owner's screenshot): the aquarium's bubbles jammed in the corners.** They were placed while the
tank was still growing (too short), all squeezed at the top, and a pile pressed into a corner never moved again.
Now `init` waits until the tank's size is steady for 6 frames, a resize moves the bubbles with it, and bubbles push
each other softly apart before they touch (`ROOM`, 34 px), so they spread over the tank. Checked in Edge over
DevTools: positions sampled every second, all moving and spread out. **The panel** is wider (up to 1,320 px), the
showcase bigger (1.65 : 1), 4.5rem between showcase and text, each detail under its label, more room inside. Then (owner): the text starts level with the showcase's top (1.1rem below it), so the area label is in the same place in every panel, with 1.3rem under it. sql/27 run by the owner and checked live 2026-12-06: the host is saved every 15 s; a second computer name would be refused.


0. **Earlier list (2026-12-03), most of it done:**
   0. **Done (2026-12-03, built, waiting for the owner's look and "commit and push"):** food on the sand is seen by a free fish from anywhere in the tank (up to 14 s to get there); the chasing fish dips to the sand (centre down to `F - f.h * 0.2`), the mouth follows the drawn tilt and is steered to the pellet, and it eats the usual way; leftovers nobody comes for still fade after 8 s (16 s while a fish is on its way). Checked in Edge over DevTools: 1366x768 all 5 pellets eaten from the sand by a fish 411 px away, 390x844 both eaten. Was: **Fix first (owner, 2026-12-03): fish don't eat food that has reached the sand.** Why, in `design.py` `_BUBBLES_JS`: a settled pellet is skipped when a fish looks for food (`p.settled` in the search in `feed()`), a chase ends when the pellet settles (`swim()`), and a fish can't get low enough anyway: its centre is kept above `F - f.h / 2` and it turns up below `F - f.h * 1.1`, while its mouth is at its centre and the pellet lies at `F - 4`. Fix: let a fish also notice pellets on the sand, let a chasing fish dip down to the sand (relax the bottom limits only while it has food; maybe tilt nose-down), and let the mouth reach a pellet on the sand; it then eats it the usual way (held at the mouth, gone in 1.2 s). Keep: leftovers nobody reaches still fade after 8 s; reduced motion unchanged. Check in a real Streamlit server with Edge over DevTools (throw food where no fish is, wait until it settles, see a fish come down and eat it) at 1366x768 and 390x844; screenshots to the owner, push only when asked.
   1. **Live checks of the 2026-12-03 work** (on the live site, a few minutes): feed the fish on a PC and a phone (bowl under the tank, "Now tap the water", pellets eaten at the mouth, no wobble); **A good fit?** with a game, an AR / VR and a general job description: the reply names the best resume and its button comes first, marked "Best fit for this job"; ask "Where did Gui work?" and "What languages does Gui speak?" (answered from the CV facts).
   2. **Recommendations** (see "Recommendations (Claude, 2026-12-02, not decided)"), one by one, asking before each. Easiest first: the AR / VR CV fixes (done 2026-12-03); "résumé" with accents in `vocab.py` (done 2026-12-03); Feedback in the weekly report (done 2026-12-03); the game CV's link (done 2026-12-03).
   3. **Owner content** whenever the owner sends it: screenshots, "My part" and video links per project (point 2 below).
   3b. **(now the top item above) Milestone 4 (owner, 2026-12-03): Projects as 3 big rows (AR car, Digital Twin Bot, Escape From Mutation) + compact cards, then the desk monitor** (see "Milestone 4"). Next: part A step 1 (the owner's videos and "My part"); no mock-up until asked.
   4. Optional, on the owner's word: `merge to main` (fast-forward `main` to `twin-console`) and `python tools/post_discord_guide.py --post` (the guide text already lists `!cv`).
   **Done 2026-12-02/03:** resumes into the bot (`!cv`, all 21 cards saved, live check passed); fish food (bowl outside the glass, orange pellets, eaten at the mouth in 1.2 s, no wobble); the best resume for a job after A good fit? (the AI picks in the same call, code checks). All pushed to `twin-console`.
   Escape From Mutation is a **single-player third-person shooter** (owner, 2026-12-02): CVs, site card, README, CLAUDE.md and fact #69 (was #64) say so. Tropical Flame Rush is the multiplayer FPS (Unity, Photon PUN).
1. **Live checks still open** (owner, a few minutes each): the chat's dot with `/bot site mode:low`, `mode:off`, `mode:normal` and a **Take over** (yellow, red, green, purple; up to 30 s); the tank, Share and the gliding links on a phone; **A good fit?** with **Compare**, then **Send this to Gui**; `!jobs` and its menu; Chat with Gui with **Accept** (only Not now was tried); a **"yes"** follow-up through the live page; the **"Delete this card?"** question an hour after a test visitor leaves.
2a. **Done (2026-12-02):** the 3 CVs are in `assets/cv/` (phone number removed; checked: no address, IC number or referees; "five member team" in the AR / VR and game CVs). The middle card is now **AR / VR development** (`arvr` in the file name); the project is called **Escape From Mutation** on the site (card, quick prompt, README). Facts #15, #16, #62, #63 now say "Escape From Mutation" (saved as #64-#67, old ones kept as history; pinned guide refreshed, 2026-12-02).
2b. **Done (2026-12-02):** the chat offers the three CVs as download buttons when a visitor mentions a resume or CV (`CV_WORDS` in app.py, `design.render_chat_cvs`), with the note "Safe to download: each resume is just a PDF file" there and under the Resume cards; a "Resume" quick question; public fact #68 and the keywords "cv" and "resume" (contact). Hero: bigger name in the top bar, the subtitle now ends "Full-Stack · Video Editing & After Effects", and a new intro (`site_content.ABOUT`).
2c. **Live 2026-12-02: feedback about the bot.** A **Feedback** button in the chat header (icon only on phones) opens a form: Report a problem / Suggest an idea, the text (2,000), an optional email. No AI reads it, every site mode, 3 a day per visitor and 20 in all (`bot_feedback.py`, `sql/26_feedback.sql`). A card pings the owner in #twin-review (edge function `feedback.ts`, PC on or off) with **Done** / **Reopen** and **Delete…**; a line goes in the visitor's #twin-live thread. Checked: pytest, 9 Deno tests, sql/01-26 in PGlite (limits, trigger, claim, both public roles refused), the form at 390x844 and 1366x768. **Owner steps: done** (sql/26 run, edge function deployed, a test feedback posted its card in #twin-review; pinned guide refreshed).
2d. **Done (2026-12-02):** hero intro on three lines on a laptop (`.hero-desc`: 1.1rem, up to 1,100 px, balanced lines). Facts #15, #16, #62, #63 renamed to Escape From Mutation (now #64-#67, old ones kept as history); #68 (resume downloads); keywords `cv` and `resume` (contact). Pinned Discord guide refreshed with Feedback (message 2).
2. **Owner content (the most useful thing now, interviewers see it first):** screenshots and "My part" per project (`assets/README.md`; FPS-Mutation first), each "My part" also saved as a public fact; **video links** (owner, 2026-12-01: will send them later; Google Drive "Anyone with the link", Viewer, or YouTube unlisted: one `video.txt` per project gives the **Watch the video** button, or one folder link for all; Claude checks each opens without signing in and shows the change before pushing. The bot gets no access to the Drive); **three CVs first** (the Resume section says "Coming soon" three times): `assets/cv/gui-shi-jun-game.pdf`, `...-ARVR.pdf` (the AR / VR card, was "Software development"), `...-general.pdf`, the website versions without phone number, address, IC number or referees, shown to Claude **before** they are pushed (public repository). The owner was also advised to put the site's address in the CVs' header and a line about the site under the Digital Twin project.
3. **Owner actions** above (old keys; `main` is merged, 2026-12-01), and `python tools/post_discord_guide.py --post` to refresh the pinned guide (updated in place; last done 2026-12-02 late, with Feedback in message 2).
4. **Milestone 3 goes on** (the small fixes are done): M3.4, M3.5, M3.6 in that order. All questions are answered ("Open questions: answered"). All built and live (2026-12-01). Still open: the owner content above.
5. **Then:** ~~the cleanup~~, ~~the owner dashboard~~ (done 2026-12-01), ~~the redesign~~ (2026-12-02), ~~the hero aquarium~~ (live 2026-12-02), ~~three CVs~~, ~~Feedback~~ (2026-12-02); next: the owner's content (screenshots, "My part", videos), then **fish food** for the aquarium (see "Fish food", planned), then the recommendations in "Recommendations (2026-12-02)"; later the bot on the old laptop ("Later"; was the Pi 400).
6. **After every change:** `python -m pytest` (offline, includes the leak test), `npx --yes deno@2 test tests/deno/` if the edge function changed, then `python tools/run_question_list.py` (live: the 20 questions plus the security checks). After an edge function change: `python tools/build_power_switch.py`, the owner pastes `supabase/dashboard/power-switch.ts` and deploys (**the SQL first**), then `python tools/refresh_live_headers.py`.
7. **Ways of checking that found real bugs** (worth repeating): run the SQL files in PGlite (`@electric-sql/pglite` in node, with `net.http_post` and `cron.schedule` stubbed); preview the real `app.py` on the test fakes (`tests/conftest.py`) with headless Edge over the DevTools protocol, measuring that only the chat scrolls at 390x844, 1366x768 and 1600x1000; read the cards back from Discord instead of trusting "updated".

## Milestone 4: Projects as feature rows, and the desk monitor (owner, 2026-12-03; part A live without videos 2026-12-06, part B not started)

Two parts that work together (owner's choice, 2026-12-03): **A.** the Projects section shows the work at a glance
(short silent loops); **B.** the monitor is the full library (every video with sound and controls, and the work
that has no project card). Each big project row links to its full video on the monitor. A first, then B.
Ideas only were taken from other product sites (a text column beside a "living" preview box, a monitor frame);
nothing of their look, names or text.

### Part A: the Projects section, 3 big rows + the rest compact (decided 2026-12-03)

**Order (owner):** 1. **AR Automotive Customizer** (the final year project), 2. **Digital Twin Bot**,
3. **Escape From Mutation**. Then "More projects": Unity VR Racing Simulation, Expenses Tracker Mobile App,
The Forest Promise (AR storybook). No next / previous buttons: everything is visible with a short scroll
(carousels hide what isn't on the first slide, and fight with scrolling on phones).

**A big row** (one per featured project; the box swaps sides: left, right, left):
```
[ preview box ]   Project name                         (big plain heading)
                  One-line summary                     (grey)
                  ───────────────────────────────
                  My part      what Gui did            (rows between hairlines, like the Skills lists)
                  ───────────────────────────────
                  Built with   the tools
                  ───────────────────────────────
                  ▶ Watch the full video on the monitor    ·    GitHub ↗
```
- **The preview box** (rounded, soft shadow, about 16:10):
  - AR Automotive Customizer: a 6-10 s silent loop of parts being swapped on the car in AR.
  - Digital Twin Bot: no video. A small live chat drawn in HTML/CSS: a visitor's question is typed, then the
    bot's answer appears, then the next pair (2-3 pairs from public facts, written by hand, so it never shows
    anything that isn't approved). Slow and calm; it pauses off screen.
  - Escape From Mutation: a 6-10 s silent loop of combat / the boss.
- Optional later (like the step cards on those sites): clicking a row ("Swap parts", "Budget") switches the box to
  a loop of that part.
- Loops: `.mp4` (and `.webm`) in `assets/projects/<name>/loop.mp4`, 720p or less, no sound, under 3 MB, cut by
  Claude from the owner's video (ffmpeg) and shown to the owner first. `autoplay muted loop playsinline`, starts
  when scrolled into view and pauses when off screen (IntersectionObserver), a still cover picture until then.
  Reduced motion: the cover picture only, with a play button.
- "My part" comes from `assets/projects/<name>/my_part.txt` (M3.1, still to be written by the owner); until it
  exists, the row shows the summary only.

**The compact cards** under "More projects": a row of three small cards (cover picture, title, one line, the
domain). Hover (PC): its loop plays in the card, if there is one. Click: opens its video on the monitor (part B);
without a video, its GitHub page. On phones they stack.

**The filter chips (removed by the owner 2026-12-06; was:)** (All / AR & Spatial / Game Dev & VR / Mobile & Full-Stack) stay: they filter both the big rows
and the compact cards; a filter with no big project shows its projects as compact cards only.

**Phones:** a big row stacks: the box on top (full width), the text under it. Loops still play muted (phones allow
that), smaller files if needed.

**Technical:** the rows are HTML through `st.html` like the project cards today (no SVG; the chat box's script must
avoid "<" followed by a letter, like the aquarium's). The video tags need no outside script. Tests: the order,
the alternating sides, the filter, a missing loop or "My part" shows nothing broken, reduced motion.

**Videos: test now, final later (owner, 2026-12-06).** The owner will edit the videos later, so the build starts
with the raw ones as tests:
- **Test loops stay on the PC:** `assets/projects/<name>/loop-test.mp4` (the page plays `loop.mp4`, else
  `loop-test.mp4`); `.gitignore` has `loop-test.*` and `_raw/` (the raw downloads), added 2026-12-06. Never pushed: the repository is public and its history keeps every file. The live site shows the
  placeholder (cover picture) until the final loops exist.
- **Google Drive links work for getting the raw videos** (shared "Anyone with the link"): Claude downloads them into
  the git-ignored `_raw/` folder; Drive may block automatic download of big files, then the owner downloads them.
- **When the site is public, two homes (decided 2026-12-03, confirmed 2026-12-06):**
  - **The silent loops (6-10 s) in the Projects boxes: small files in the project** (`loop.mp4`, under 3 MB,
    pushed). YouTube can't play a silent looping preview that starts by itself without its logo and a heavy player.
  - **The full videos with sound: YouTube, unlisted,** shown on the monitor (part B) with the site's own controls.
  - Drive stays the owner's archive of originals; nothing on the site plays from Drive.

**Steps for part A (each shown to the owner before the next):**
1. **Owner:** send the raw AR car and Escape From Mutation videos (a path or Drive links); say which moment of each
   shows it best, or let Claude suggest one. Write "My part" for the three big projects (a few lines each), or say
   it in #twin-console and Claude drafts it for approval.
2. **Claude:** cut and compress the two test loops (local only); show them to the owner.
3. **Claude:** a mock-up of the first big row (screenshots at 1366 px and on a phone) for approval.
4. **Claude:** build the three big rows, the chat box and the compact cards; tests; checked in Edge over DevTools.
5. **Owner:** look; "commit and push" (code only, no test videos).
6. **Later:** the owner's edited videos: Claude cuts the final `loop.mp4` files (pushed) and the owner uploads the
   full videos to YouTube (unlisted) for part B.

### Part B: the desk monitor (the full library)
The monitor gets its own section after Projects (decided). The "▶ Watch the full video on the monitor" links in
part A glide the page to it and open that video.


**The idea (owner):** a drawn desktop monitor on the site, like a small PC inside the page. Its screen shows a
"desktop" with the owner's portfolio folders; a visitor opens a folder, picks a project, and its video plays or its
pictures show on the monitor's screen. The owner chooses what is on it. (Seen on another product's site as a
monitor frame around a screenshot; only the idea is used, nothing of that site's look, name or text.)

**The owner's portfolio today:** Google Drive folders: Website Design; Videos Shoots for school assessment; Simple
App Design; Simple Animation; Games & Environment; Game, AR, VR Projects; Final Year Project; 3D Models (Done in Maya).

#### What a visitor sees (owner's design, 2026-12-03)
1. **The monitor is already on** when the page opens: no power button, no start screen. A drawn monitor (CSS:
   dark bezel, stand, soft shadow; no SVG, since `st.html` removes it), calm, in the site's colours.
2. **Its screen shows a dashboard like a video site's home page:** a top bar (the owner's name, a search box later),
   folder chips along the top ("All", "Final Year Project", "Game, AR, VR", "Animation", ...), and a grid of tiles:
   a cover picture, the length for a video (e.g. 2:35), the title, and the folder. Images are tiles too. The grid
   scrolls inside the screen, not the page.
3. **Click a video tile:** it loads and fills the **monitor's screen only** (never the browser's full screen), with
   its own controls in the style of a video site: play / pause (also Space or a click on the video), a bottom bar
   that shows how far it is and can be clicked or dragged to any second, the time (0:42 / 2:35), mute and volume,
   and an **X** at the top that stops it and goes back to the dashboard (Escape too). The controls fade after a
   few seconds without the mouse and come back when it moves.
4. **Click a picture tile:** the picture fills the screen, with arrows (and the keyboard arrows) for the folder's
   other pictures, and the same X.
5. Nothing plays by itself; only covers load at first (lazily); a video loads only when its tile is clicked.
6. **Phones:** the monitor shrinks to fit the width; the dashboard shows one or two tiles per row, and the
   controls get bigger touch targets. If it is too small to use, the screen becomes a simple list (decided after
   the mock-up).

#### Decided (owner, 2026-12-03)
- **Videos: YouTube, unlisted.** The owner uploads each video to YouTube as "Unlisted" and sends the links. The
  monitor uses YouTube's player with its own controls hidden (`controls=0`, `rel=0`, `modestbranding`) and drives it
  through the YouTube IFrame Player API (play, pause, seekTo, getCurrentTime, getDuration, volume), so the
  play / pause, the bar to drag, the time and the X are the site's own. Covers come from YouTube
  (`https://i.ytimg.com/vi/<id>/hqdefault.jpg`), the length from the player (or `monitor.json`). Pictures: files in
  the repository (`assets/monitor/`, small, like the project cards) or Drive thumbnails; decided with the first items.
  Technical: the player needs YouTube's script, which `st.html` can't load, so the monitor is a custom component
  (st.components.v2) or an iframe page; decided in step 3 after a quick test. YouTube's logo may show for a moment
  when a video starts or is paused; accepted with this choice.
- **Place: its own section** after Projects, with its own link in the top menu (name to decide, e.g. "Showreel").

#### Where the files live (options considered)
Own controls (play / pause, a bar to drag, X) need a real video file the page's own player can play. Google
Drive's player can't be controlled from the page, so Drive alone doesn't work for this design. Options:
- **A. Supabase Storage (not chosen):** a public bucket `portfolio` in the Supabase project the site already
  uses. Videos are compressed first to 720p (about 1-2 MB a minute; Claude can do it with ffmpeg) and uploaded; the
  page's own `<video>` player plays them, so every control works. Free-plan storage and monthly download limits
  apply: check them, and keep the clips short (a 1-3 minute showreel per project, the full video stays on Drive).
- **B. YouTube, unlisted (chosen, 2026-12-03):** YouTube hosts and streams for free; its player can be controlled from the page (play,
  pause, jump to a second), so the controls are ours, but YouTube's logo and suggestions may show.
- **C. Small files in the repository:** only for clips under about 10 MB; used for part A's silent loops.
- Drive stays the home of the full-length originals; each tile can offer "Full video on Google Drive".
- **What is shown is a list the owner controls**: `assets/monitor.json` (folder, title, file or link, type,
  length, optional one-line note). Code checks every entry. A missing file shows "Not available" on its tile.

#### Steps for part B (after part A; each one asked and shown to the owner before the next)
**Started 2026-12-06 (owner): the section is called "Showreel".** Step 2 mock-up and the technical test done in `prototypes/showreel_mockup.py` (not used by app.py yet; its `window.__showreel` / `__chips` / `__srRoot` are test hooks to drop in the real build): a CCv2 component (`st.components.v2.component`, inline html/css/js, runs in the page, no iframe) loads YouTube's IFrame API script itself and drives `YT.Player` (controls=0, rel=0, iv_load_policy=3, fs=0) from our own buttons: play / pause, a bar to click or drag, the time, mute, volume, X / Escape back to the tiles, Space. Checked in headless Edge with YouTube's public API demo video: plays, seekTo the middle, pause (state 2). Limits seen: YouTube still shows the video's title at the start, its logo, and "More videos" when paused (our dark pause cover hides most of it), and captions if the uploader forces them. Phones: the screen becomes taller (10 : 13), tiles two across. Owner's changes (2026-12-06): no search box; the folder bar is a liquid-glass capsule floating over the tiles (the chosen folder under a glass drop that slides with a stretch and settle, or is held and dragged, snapping to the nearest folder; arrow keys; reduced motion: no stretch), wider gaps between folders, more room under the bar. **Folders (owner):** All, AR, VR (with the final year project), 3D Games & Environment (with Escape From Mutation), Animation, 3D Models, Website Design, App Design; no "Final Year Project" and no "Game" in the bar. **Under each tile's title, its own kind (owner):** "AR" for an AR app, "VR" for a VR one, "3D Games" for gameplay, "Environment" for a game map only; other tiles show their folder's name. **Pictures with several angles (owner):** one tile per item ("▣ 5 pictures" on its cover); a click fills the screen with the first picture, ‹ › (buttons, arrow keys, a swipe on phones) slide to the others, dots to jump, the picture's name and "3 / 5" at the bottom, X or Escape back to the tiles. **Fixed (owner):** the video's X did nothing (it shared its class with the viewer's X); Escape now works anywhere on the page while a video or the pictures are open (a page-wide key listener; Space plays / pauses, arrows change pictures); focus goes back to the tile. Checked with real clicks and keys on all 4 video tiles. Note: a CCv2 component's new html / css / js shows only after the Streamlit server is restarted.
1. **Owner:** pick 5-10 items from 2-3 folders; upload the videos to YouTube as Unlisted; send the links with a
   title and folder each (pictures: send the files). Check the school assessment videos: are classmates or teachers shown? Ask them first,
   or leave those out.
2. **Claude:** a still mock-up of the monitor with the dashboard (screenshots at 1366 px and on a phone).
3. **Claude:** the dashboard: folder chips, tiles, scrolling inside the screen; `monitor.json` + checks + tests.
4. **Claude:** the player: video inside the screen with play / pause, the bar to drag, time, volume, X, Escape,
   Space; the picture viewer with arrows. Keyboard and screen reader labels. Checked in Edge over DevTools at
   1366x768 and 390x844 (also: dragging the bar, a slow connection, a missing file).
5. **Claude:** the phone version.
6. **Optional:** the bot knows the items ("Show me Gui's animation" opens it on the monitor), `!monitor` in
   Discord to add an item, search on the dashboard.

#### Risks and limits
- `st.html` deletes scripts with "<" plus a letter and removes SVG: the clicks need the same careful script as the
  aquarium, or a custom component (st.components.v2). Decide in step 3 after a quick test.
- The controls are our own, over YouTube's player (IFrame API, YouTube's controls hidden): they must also work with
  touch (drag on phones), and must never take the browser's full screen.
- Page weight: thumbnails load lazily, players only on click, one at a time.

#### Open questions for the owner
- The section's name and its menu link (e.g. "Showreel").
- Which folders and items first (5-10 unlisted YouTube links with a title each).
- The owner's unfinished sentence on 2026-12-03 ("Furthermore, if they ...").

## Milestone 3: portfolio content and a bot that learns (M3.1-M3.3 built 2026-11-30)

Asked for by the owner: "any other functions that might be useful, like learning by itself or going online to learn something new".

**The rule for all of it: the bot may learn and propose, only the owner approves.** Nothing it finds becomes a fact without Save on a card. No self-training and no visitor-taught answers: there are about 30 facts and few visitors, it would be hard to undo, and interviewers would read a wrong answer as the owner's own words. Visitors' questions never search the web (hidden instructions in pages, answers no longer from the facts, quota).

**Shared guardrails**
- Text from outside (job descriptions, READMEs, commits) is untrusted like visitor text: `untrusted.py` rules, inert in Discord, never instructions.
- Every claim about the owner cites fact ids, and code checks them (public facts only where a visitor sees it). Extend the leak test to each new prompt.
- Background work has its own small daily cap on Gemini calls (a new setting, proposed 20 a day) and stops in low mode, so it can't use up visitors' quota.
- Everything fails softly: no new SQL, no model or PC off means the site works as before.

| Order | What | Runs on | Model for building |
|---|---|---|---|
| M3.1 | Portfolio content (screenshots, role, CV, email button) | site | Sonnet 5.5 |
| M3.2 | Job match | site | Opus 5.5 |
| M3.3 | Job offers log: an interviewer sends a job scope, the owner sees it | site, Supabase | Opus 5.5 |
| M3.4 | Learn from GitHub | PC bot | Opus 5.5 |
| M3.5 | Weekly "what I couldn't answer" report | PC bot | Sonnet 5.5 |
| M3.6 | Fact freshness, then answer quality check | PC bot | Sonnet 5.5 |

### M3.1 Portfolio content (first: interviewers see it before they try the bot)
- Screenshots or short clips on each project card (text only today). Owner puts files in one folder, e.g. `assets/projects/<name>/`; keep them small (compressed images, a link for long videos) because the repository deploys the site.
- "My part" on each card, above all FPS-Mutation (five people). The same text becomes public facts so the bot says the same.
- CV download and an **Email me** button in the hero (the email is already a public fact). Check the CV for a phone number or address before it goes in a public repository.

### M3.2 Job match (recommended first of the bot features)
- An interviewer pastes a job description (a form in the chat panel, about 4,000 characters; the 500-character chat cap stays). The bot lists the requirements: **supported** (with the project or fact as proof), **partly**, or **no information**, plus a short summary. No percentage score: it would look like a measurement and isn't one.
- The model returns JSON (requirement, status, fact ids); code drops any claim whose ids aren't public active facts and turns it into "no information". "No information" never reads as "Gui can't".
- The text is logged to the live chat like other messages (the form says Gui can read it). Own limit, proposed 2 a day per visitor, counted in the daily and monthly caps, off in low and off modes.
- Tests: an injected job description, a requirement with no fact, invented fact ids, owner-only canaries, the limit, a page test.

### M3.3 Job offers log (asked for by the owner 2026-11-30)
- An interviewer can send the owner a job scope, for an internship or a job: a **Send Gui a job scope** form in the chat panel with the scope (required), and company, role, internship or job, and how to reach them (all optional; name and company start from "Introduce yourself"). The bot also offers it when a visitor talks about hiring. The form says who sees it and that the contact details are only for a reply.
- It is a message to the owner, not a question: no model call, so it also works in low and off modes and when Gemini is out of quota.
- Stored in a private table (a new SQL file; no public read), and the edge function posts one card that pings the owner in #twin-review, so it works with the PC off. The scope is inert text; a long one is split or attached.
- Card buttons: **Interested / Not now / Delete** (the owner's own notes; nothing is sent to the visitor unless the owner replies in #twin-live). `!jobs` in #twin-console lists them; they stay until deleted, also after the chat is deleted or the day ends.
- Job match (M3.2) ends with **Send this to Gui** using the same text, so nothing is typed twice. Job match alone does not create an entry.
- Limits: proposed 3 a day per visitor and 20 a day in all, about 4,000 characters, only after the visitor has sent a message or through the form with its own cap (so nobody can flood the channel). Contact details never go to a model.
- Tests: privacy of the table, limits, inert text and no pings but the owner's, all site modes, the page, and the SQL in PGlite.

### M3.4 Learn from GitHub
- Once a day while the PC bot runs, and on `!github`: the owner's public, non-fork repositories; only those changed since last time (remember the last commit per repository, new SQL). Reads the README and recent commit messages.
- Proposes at most 5 new or updated facts a day as the usual cards (owner only / public / edit / cancel), each with its source link; section G's 60% overlap rule makes updates, not duplicates. Retired or rejected proposals are not asked again.
- It can only read, with the existing `GITHUB_TOKEN`.
- Found while preparing (2026-11-30), settle these in the build:
  - **`!github <repo>` already exists** (syncs the latest commit to the code vault). Keep it; `!github` without a name starts the learning.
  - **Team repositories:** FPS-Mutation was made by five people. Only commits by the owner's account count as the owner's work; the README is the team's. A proposed fact must never turn team work into "Gui did X".
  - **Stale READMEs:** Digital-Twin-Bot's README is old (see the questions). Refresh READMEs first, or the bot proposes old claims.
  - **First run:** every repository counts as changed. Propose at most 5, oldest open cards first, so the review channel isn't flooded; note a repository as seen only after its cards are posted, so a crash loses nothing.
  - Needs `sql/24` (last commit per repository, refused proposals, the background call counter shared with M3.5 and M3.6). Claims are checked in code like M3.2: a proposal must quote the README or commit line it came from, and code checks that the quote is really there.

#### M3.4 as built (2026-12-01, live)
- `github_learn.py` (reading, the model call, the checks; Discord-free), `console_github.py` (daily reading, `!github`, cards), `background.py` + `sql/24` (shared daily call counter, for M3.5 and M3.6 too), `tests/test_github_learn.py` (85 tests).
- **When:** once a Malaysia day while the PC bot is on, beside the review loop; quiet unless there are cards; a failure is tried again after an hour. `!github` (or **Learn from GitHub**, page 2 of the action panel) reads at once. `!github <repo>` is still the vault sync.
- **Reads:** public repositories that aren't forks; only those whose newest commit changed; README (8,000 characters) and the owner's new commit messages (30, 300 characters each). An expired token falls back to reading without it. A repository with almost no text (like `README.md`) uses no model call.
- **Checks in code:** the quote is really in the README or an owner's commit; numbers and at least 60% of the words are in the source; no contact details, links or markdown; too long is dropped, never cut; topic only projects, skills or experience; nothing already known, waiting, cancelled, deleted, or equal (90%) to a replaced version. A card that expired undecided may come again when the repository changes.
- **Team repositories** (another commit author, "five-member", "team of", contributors, or a stored fact that says so): the text may not name Gui or a person at all, and the card warns. FPS-Mutation's commits are all by the owner, so the README decides. A README's "other projects" section is left out (live test: it made Digital-Twin-Bot look like a team project).
- **Limits:** 5 cards a day and 5 open at once (only GitHub cards count); a repository is marked read only after all its cards are posted. 20 background calls a day (`!limits background <n>`, 0 turns it off), none in low or off mode, apart from the visitors' counts.
- Only public facts go into the prompt. Refused proposals need no new table: they are the cancelled rows of `proposals`.
- Checked: 863 Python tests, 19 planted faults all caught, SQL run twice in PGlite with both public roles refused, a dry run on the real repositories and model (found and fixed: bold markers in a README broke the quote check). `run_question_list.py` checks sql/24's access once it is run.
- **Owner steps: done** (sql/24, restart, `!github`): 5 cards, 3 saved, 1 cancelled, 1 open; the database agrees. Five a day stays (owner). The other repositories come on the next days.

### M3.5 Weekly "what I couldn't answer" report
- Mondays (or at the next start if the PC was off), one message in #twin-review: the week's unanswered questions grouped by meaning with counts, what visitors asked most, and for each gap **Answer (public) / Answer (owner only) / Ignore** using the existing cards. Bare "yes"/"hi" and the owner's own tests left out.
- A draft answer only when existing facts already support it; otherwise it just says what is missing. No visitor names or companies go to the model.
- Also count what interviewers looked for with **A good fit?**: the requirements most often "not mentioned" are the best hint of what to add. Needs the requirement and its status stored (today only the result text is, in the live chat); job scopes and contact details stay out of it.

#### M3.5 as built (2026-12-01, live-tested by the owner)
- `weekly_report.py` (Discord-free), `console_weekly.py`, `sql/25`, `tests/test_weekly_report.py` (48 tests). Mondays, or the first start after; the first start after the update reports last week. `!report` (**Last 7 days** on the panel) only looks: no cards.
- **Grouping:** same words in code; same meaning by one or two counted background calls that return only numbers, so nothing the model writes is shown (inline code, no pings). Without the model the report still comes.
- **The model sees** questions only, with introduced names and companies, "I'm ...", emails, links and phone numbers taken out. No facts in this prompt.
- **Left out:** "yes", "hi", messages starting with "test", visitors introduced as test or Gui, pasted job descriptions.
- **Gaps:** answered, still open (with a link), ignored (only counted), or a new card (at most 5, existing buttons; it shows the earlier draft, no new model call).
- **What interviewers looked for:** `match_requirements` keeps the few words and the status of each requirement of a counted comparison, nothing else, 180 days; anything with an address or number is dropped. The site works without sql/25.
- Checked: 20 planted faults (2 missed at first: a test added, an unneeded guard removed), SQL in PGlite, a read-only run on the real chats.
- **Owner steps (done 2026-12-01):** `sql/25_weekly_report.sql`, bot restart, `!report`. The site keeps the requirements from this push on. No edge function change.

### M3.6 Fact freshness and answer quality
- Freshness: a monthly card for facts with a date or that are old ("Is April 2027 still right?"): **Still right / Edit / Delete**.
- Quality: looks at recent chats for the same question asked twice, an answer followed by a complaint, or facts listed raw because the model failed; suggests a fact or wording, never changes one.
- Project cards on the site (`PROJECTS` in `app.py`) are written by hand: the freshness check should also point out a card that says something else than the facts.

#### M3.6 as built (2026-12-01, live-tested by the owner)
- `freshness.py`, `quality_check.py` (Discord-free), `console_checks.py`, `tests/test_checks.py`. **No SQL:** "Still right" is remembered as the decided card; the job days are in sql/24's `background_jobs`.
- **Facts, monthly** (the 1st or the first start after): a fact whose date has passed, with a coming date or words like "currently" (30 days), or not looked at for 180 days. Most urgent first, 5 cards open at once, 14 days each: **Still right / Edit… / Delete…** (Edit and Delete make the usual cards).
- **The site's text:** one counted call compares the hand-written text (moved to `site_content.py`: cards, hero, languages, "My part", quick prompts; nothing visible changed) with the public facts. Code only shows a contradiction whose two quotes are really there. It also names a card no public fact is about.
- **Answers, weekly** (quiet if nothing stood out): the same question twice by one visitor that day, a complaint after an answer, raw facts because the model failed. One counted call says whether a fact is missing (a "teach the answer" card) or badly worded (an update card: only the fact's own words, same numbers, no new "not"). At most 3 cards. Left out: the owner's tests, quick prompts pressed twice, unanswered questions (they have cards), talk with Gui, job descriptions.
- `!check` (**Check my facts**, page 2) runs both now; dated facts then don't wait a month.
- Checked: 40 planted faults (6 missed at first, tests added, all caught now), real data and model without writing anything, six planted site contradictions found, an injected "rewrite fact 6" ignored.
- **Owner steps (done 2026-12-01):** restart, `!check`. No SQL, no edge function change.

**Answered by the owner (2026-11-30):** M3.1-M3.3 first; build M3.1 ready for files that come later; CV and Email me both public; job match 2 a day, each counts as 3 messages; job offers as planned (fields, 3 a day per visitor, 20 in all); weekly report on Monday, background cap 20 calls a day; GitHub: all public repositories that are not forks.

### M3.1-M3.3: as built (2026-11-30)
- **M3.1** (`portfolio_media.py`, `design.py`, `assets/README.md`, `tests/test_portfolio_media.py`): folders per project for pictures, clips, `my_part.txt`, `video.txt`; `assets/cv/*.pdf` gives a download button. Missing = nothing shown; large files are skipped. **Email me** reads the address from the public contact fact (never in the code): hide the fact and the button goes within 10 minutes. The owner still has to add the files, and save each "my part" as a public fact.
- **M3.2 Job match**, on the site the button **A good fit?** (warm, modest wording, all in code; owner, 2026-11-30) (`job_match.py`, `sql/23`, `tests/test_jobs.py`): the model only sorts (requirement, status, fact ids); code drops claims with any id that isn't a public active fact, shows the fact itself as the proof and writes the summary, so nothing the model writes about Gui is shown. The requirement's wording is made plain (no links, mentions, markdown). Counted before the model (`use_job_match`), logged in #twin-live (`job_match_log`, long text in pieces). Messages of a match (roles `job` / `match`) never go into a follow-up's prompt. Found live: the real model sometimes nests ids (`[[6]]`), accepted now.
- **M3.3 Job offers** (`job_offers.py`, `jobs.ts`, `sql/23`, `tests/test_jobs.py`, `tests/deno/jobs_test.ts`): **Send a job** form; the chat also offers it when a visitor talks about hiring (a word list in code, no model) and after a match (**Send this to Gui**, same text). One card in #twin-review (scope in an embed, so 4,000 characters fit) pinging the owner: Interested / Not now / Delete… (asks once; the row is really deleted). A note line opens the visitor's #twin-live thread so the owner can reply. `!jobs` (`console_jobs.py`, #twin-console or #twin-review): the list and a menu; opening one shows the whole description and details, with Back and a link to its card. Asked for by the owner after the live test.
- **Email me** opens a share-style box (address, Copy, Write in Gmail; `_email_box` in `design.py`); quick prompts are a titled section ("Quick questions"); tighter panel spacing (chat 248 / 239 / 307 px at 390x844, 1366x768, 1600x1000). Pushed up to `8a718fd`.
- Two statuses, kept apart (owner, 2026-11-30): Gui's (online / away / chatting) in a box at the top, the assistant's (dot: online / limited / switched off / paused) on the chat's own header. The page looks Gui's status up again by itself every 30 s (2 minutes when quiet). "Away" also means the PC bot is off: it reports the status.
- Panel: an open job form has the panel to itself; checked with headless Edge at 390x844, 1366x768 and 1600x1000 (no sideways or panel scrolling). SQL run in PGlite (07, 11-17, 19-23, with 23 twice). 14 planted faults, all caught. `run_question_list.py` also checks sql/23's access and one real job match with an injected line.
- **Owner steps: done** (sql/23, edge function, push, bot restarts). Live: the card, the ping, Interested and Delete… work; the test job is deleted. **Not tried live yet:** A good fit? (the database counts 0 comparisons on 2026-11-30), **Send this to Gui** after it, and the `!jobs` menu.

### Open questions: answered by the owner (2026-12-01)
1. **README of Digital-Twin-Bot:** rewritten and merged to `main` (done 2026-12-01).
2. **The Forest Promise (Interactive AR, Unity):** a team project, to be added (card and public fact) with the owner's part stated clearly, like FPS-Mutation. Team of three; the owner did the design for the page; no pictures for now (owner, 2026-12-01). What it is (owner, 2026-12-01): an AR storybook made in Unity; the user scans a card and a story plays; an interaction menu lets them play a mini-game or go to the next page. The owner designed most of the pages, except the front page. No link and no pictures yet. The owner made the design, not the thinking and algorithm. Card, `assets/projects/forest-promise/my_part.txt` and README line added (2026-12-01). The public fact is #54 (2026-12-01).
3. **FPS-Mutation:** third-person shooter. The site and the facts were right; CLAUDE.md is corrected.
4. **Modest wording:** only A good fit?; everything else stays as it is.
5. **CV:** the file only. The bot doesn't read it.
6. **Scroll bob:** left still; fix the scroll variables when the scroll-following character is built.

### Checked against the plan (2026-12-01)
M3.1-M3.3 match it: 776 Python + 76 Deno tests, the one-file edge build is up to date, `run_question_list.py` all passed (20 questions, sql/23 access, a real comparison), no keys or `.env` in the repository, the live page shows the new version. Still open: no pictures, "My part" or CV in `assets/` yet; A good fit? is still at 0 real uses; `main` is merged since. The four small things found are **fixed (2026-12-01)**; 778 Python tests, the live question list all passed:
- **Streamlit's badge** (46 px high, only on the host): the chat button is at 54 px, its label at 64 px. The panel's height is `100vh - 134px` (chat 222 / 239 / 308 px at 1366x768, 390x844, 1600x1000).
- **The "Ask my Digital Twin" label** never covers a stat card: beside the button, above it when it would cover one, hidden when both would (script in `design.py`). Measured with headless Edge while scrolling, also at 1280x720.
- **"No AI reads it"** on Send a job: after a comparison (`job_compared`) it only says that no AI reads the contact details.
- **Clear** also forgets the pasted job description and the job form's fields, and closes an open job form.

Found on the way, not fixed: `--scroll-bob` and `--scroll-progress` always stay 0. The script listens to the window, but Streamlit scrolls `stMain` (and on the host `window.parent` is Streamlit's wrapper page), so the button never bobs.

### Recommendations (Claude, 2026-12-02, not decided)
- ~~Game type mismatch~~ (done 2026-12-02): single-player third-person, everywhere.
- **Done (2026-12-03, owner edited the PDF, Claude checked it, not pushed):** summary reworded (no multiplayer, availability April 2027 added), Escape From Mutation "Unreal Engine, Blueprints", Gadang Works dates, Blender on the AR car app (owner: Gui did not build the car models, only modelled the custom parts that change and merged them onto the vehicles), typo fixes. Owner left the rest (Languages line, portfolio tools, smaller file). Was: **AR / VR CV summary** says "Build multiplayer mechanics", but its projects list no multiplayer game (Tropical Flame Rush is only in the game CV). Add Tropical Flame Rush there or reword the summary.
- **Done (2026-12-03, built, not pushed):** `vocab._fold` turns accents into plain letters and curly apostrophes into straight ones before `tokenize` splits; test in test_polish.py. Was: **"résumé" with accents:** `vocab.tokenize` drops accented letters (it became "r sum", now retired). Folding accents (é -> e) before splitting would let the bot understand résumé, café-style words. Small change in `vocab.py` with tests.
- **Done (2026-12-03, built, not pushed):** the Monday report has "💬 Feedback this week: N problems, N ideas · N feedback cards not marked Done yet" (counts only; never the text or contact; owner tests left out; a quiet week still names open ones); the dashboard has "Feedback, N days / not done" (Visitors and Messages share one box so it stays 8). Was: **Feedback in the weekly report:** add "Feedback this week: N problems, N ideas (N still open)" to the Monday report (`weekly_report.py`), and list open feedback in the owner dashboard next to job scopes.
- **Done (2026-12-03, built, not pushed):** `old_items.py`: the Monday report names finished items older than 30 days (feedback marked Done, job scopes marked Not now; open, new and Interested ones are always kept) with one **Delete N old items…** button that asks once privately, then deletes the rows (sql/23/26 delete functions) and their Twin Power cards (POWER_BOT_TOKEN, desk_config channel). Nothing left behind (owner's choice). `!report` only mentions them. Real database on 2026-12-03: nothing old yet. Was: **Old feedback and job scopes:** both may hold an email. Offer **Delete…** for ones older than 30 days in the weekly report (see the job scope idea below).
- **Done (2026-12-03):** the game CV's links open https://jun-portfolio.streamlit.app/ and the LinkedIn page (checked in the PDF). The AR / VR CV was re-exported smaller (0.19 MB) with Maya and Blender in its skills. Was: **Game CV link:** check that the "CLICK HERE" button in `gui-shi-jun-game.pdf` opens https://jun-portfolio.streamlit.app/.
- **Done (2026-12-03, built, not pushed):** a 22nd CV card `ar-app-blender` (cv_facts.py): Gui modelled the swappable car parts in Blender and merged them onto existing car models, not the car models themselves; `!cv` posts it. Test question `ar-parts`.
- **Done (2026-12-03, built, not pushed):** "I specialize" in `site_content.ABOUT` (a non-breaking space): line 1 now ends at "media." on 1280-1920 px (checked in Edge), phones unchanged, same words. Was: **Hero line break:** the first line of the intro ends on a lone "I" on a laptop; "I specialize" could become "Specializing" or the sentences could be reordered if it bothers the owner.
- **SQL re-runs:** running all `sql/` files twice in a row fails at sql/12 (a later file changed one of its functions' return types). Each file is still safe to re-run on its own in order; note it if a fresh database is ever needed.
- **Live checks for Feedback:** press **Done**, **Reopen** and **Delete…** once on a real card, and send one from a phone.

### Ideas (proposed by Claude 2026-11-30, not decided)
- A date on job scopes: `!jobs` shows those older than 30 days with **Delete…**, so contact details aren't kept longer than needed.
- Limits for A good fit? and Send a job in `!limits` (today fixed in sql/23: 2 a day and 3 messages; 3 and 20 a day).
- If an interviewer sends a job while the owner is offline: one line on the site afterwards ("Gui has seen your job scope"), only when the owner presses a button for it.

**Not planned (decided or advised against):** company research and other languages (owner, 2026-11-30); personal links per application (owner: inconvenient); guessing a company from the IP address; official LinkedIn or JobStreet APIs and scraping (links only, owner's decision); visitors' questions searching the web; self-training.

## Fact browser (built 2026-11-29; decided by the owner)

**Why:** editing works today (say it in `#twin-console`, `!facts`, `!delete/!hide/!share <id>`, the `action` panel), but it needs fact numbers or the right wording. The owner wants it easier to browse, update, edit and delete their information.

**Decided:** a browser in Discord, run by the PC bot (PC on), built before M2.5. (Rejected for now: a `/bot facts` version that works with the PC off, which would move the write rules into SQL; and an editable local dashboard, which would break "Discord is the only place to edit".)

**As built (`fact_browser.py` logic, `console_browser.py` Discord, `tests/test_fact_browser.py`, 29 tests):**
- Type **`facts`** (alone; `!facts` still prints the plain list) or press **Browse facts** on page 1 of the action panel. One message, edited in place, two screens.
- **List:** a topic menu (all or one of the seven), a menu to open a fact (8 per page, with 🌐/🔒), **‹ Previous / Next ›**, a filter button cycling all / public only / owner only, **Search…** (words, kept plain, 30 characters), **Add a fact…**, **Close**. Q&A facts read plainly ("favourite dessert: Ice Cream").
- **One fact:** its text, topic, visibility, category and date; **Edit…** (a form pre-filled with the text; makes the usual update card, old version kept as history), **Make public / Make owner only** and **Delete…** (the usual confirm cards, posted under the browser; nothing changes until the card's button is pressed), **Change category…** (immediate, like everywhere), **‹ Back to the list** (same page and filter).
- **Add a fact…** (a form; the topic is the one being browsed, else guessed): the usual Save (owner only) / Save (public) card; an exact duplicate, or an edit to the same text, is refused with the number of the fact that already says it.
- The screen's state (topic, filter, page, search) is written into every button's custom_id, so it survives restarts and needs no memory. Owner only; refused asleep or off like every button. Checked against the real 28 facts (read-only): 4 pages, every screen under Discord's limits.
- Bug found by the tests before shipping: `!facts` also opened the browser (the word matcher ignored the `!`).
- 7 planted faults, all caught. Live check: read-only against the real database; buttons are for the owner to try in Discord.

**Original suggested design (kept for reference):**
- Open it by typing `facts` (alone), and from a button in the `action` panel (the panel is full, 5x5: replace one button or add a second page).
- A topic menu (projects, experience, education, skills, availability, contact, personal), plus "public only / private only" and a search by word.
- Each fact as a short card (number, text, public or private, category) with **Edit**, **Make public / Make private**, **Delete**, **Change category**. Pages of about 5 cards with Previous / Next.
- Every change goes through the existing rules and code (`twin_write`, `console_cards`): Edit opens the form pre-filled and makes an update card (the old version kept as history), Delete and visibility changes ask first, categories change at once (section H).
- Also an **Add a fact** button (topic + text form, then the usual Save (owner only) / Save (public) card).
- Old cards close themselves; the browser is owner-only and follows sleep / off like every button.
- Tests: the same flow tests as step 5 (fake Discord), Discord limits (5 rows, 25 options, 100-character custom ids).

## M2.5: deploy to Streamlit Community Cloud (done 2026-11-29/30)

**Decided:** Streamlit Community Cloud, after steps 8-10 (done). Model: Sonnet 5.5 is enough.

**Code side done (2026-11-29, decided by the owner):**
- `analytics_log` is private: `sql/18_private_analytics.sql` drops both anon policies (no read, no insert). The site no longer logs visitor questions there (`chat_messages` keeps them privately) and the **Command Analytics** tab is gone. `!log` still works (service key).
- The **Live Code Vault** tab is hidden until it has real content (it had two copies of a test snippet). (The tabs are now Projects, Skills & Stack, Mini-game; the stat row no longer reads the journal.)
- **Host secrets:** `host_secrets.py`, called by `app.py` before `database` is imported. Streamlit copies root-level secrets into the environment only when `st.secrets` is first read, which was after `database` had already read it, so the site would have started with no keys. Only `SUPABASE_URL`, `SUPABASE_KEY`, `GEMINI_API_KEY` (and optional `GITHUB_USERNAME`, `LLM_PROVIDER`, `LLM_MODEL`) are kept; any other secret (service key, `SITE_OWNER_MODE`, tokens) is removed again. Rehearsed: a clean copy with no `.env`, only a `secrets.toml` plus a planted service key, loaded with keys, no admin client, "20 of 20 messages left".
- `requirements.txt`: pandas removed (nothing imports it; Streamlit brings its own). All modules parse as Python 3.11, so any Python the host offers from 3.11 up is fine.
- Tests: `tests/test_host_secrets.py` (3), two M2.5 tests in `tests/test_privacy.py` (both fail on the old code). Live: `tools/run_question_list.py` now checks `analytics_log` is private (FAILs until sql/18 is run; before sql/18 its insert check writes one harmless "Visitor Chat" row).

**Added 2026-11-29 (owner request): "Chat with Gui".** While the owner is online (Discord status online, seen by the PC bot in the last 90 s) the site shows a **Chat with Gui** button and says visitors can use it. Pressing it pings the owner in #twin-live with the visitor's latest question and **Accept** (= Take over) / **Not now** (the visitor is told Gui can't chat right now). One request per visitor per 10 minutes, 5 a day. Needs **`sql/19_chat_with_gui.sql`** and a redeploy of the edge function (`python tools/build_power_switch.py`, paste `supabase/dashboard/power-switch.ts`, Deploy). Code: `call_gui` / `call_answer` / `call_info` (sql/19), `drawCall` and Accept / Not now in `live.ts`, `live_chat.call_gui` and `_call_box` in `app.py`. Tests: `tests/test_chat_with_gui.py` (25), `tests/deno/call_test.ts` (11); live: `run_question_list.py` checks the public key can only ask. The phone ping needs Discord notifications on for #twin-live. Not done: a green dot on the 🤖 button (design.py).

**Chat panel redone 2026-11-29 (owner feedback after the first live test).** One panel in the 🤖 popover that refreshes itself every 5 s (`_twin_panel` fragment in `app.py`): a header line (title, status, More messages, Clear), a top bar (quick prompts, Chat with Gui), the chat in a tinted area of its own (the only part that scrolls; its height fits the screen, checked at 390×844, 1366×800 and 1920×1080 with headless Edge), the box, and one footnote line (the full privacy and reload note is its tooltip). A sent message shows at once, then typing dots until the reply takes their place (no "Thinking…" spinner). **Chat with Gui** stays after a press, faded and unclickable, with a countdown, and lights up again by itself after 10 minutes. The request's two status lines no longer appear in the chat. A reload keeps the request's state and doesn't replay old notes: needs **`sql/20_call_status.sql`** (without it the page still works; a reload just forgets the request, and the database still enforces the wait). Tests: `tests/test_chat_with_gui.py` (35).

**Page redesign 2026-11-29 (owner request: interviewers on a PC).** Hero in two columns: who and what (with a GitHub button and a pointer to the Digital Twin), and a box of **tech bubbles** that drift, collide and can be dragged and thrown (`design.TECH_BUBBLES`, plain JS in `render_hero`; still for reduced motion; pauses off screen). Larger type and a wider board (1280px). Tabs: **Projects** first (two-column cards with stack chips, a filter), **Skills & Stack**, **Mini-game**. The "Phase 6 / Dev Progress" stat became "12+ weeks / Internship Length" (no more journal read on the site). Chat: messenger bubbles (the visitor's on the right in colour), a 620px-wide panel, and an "Ask my Digital Twin" label next to the 🤖 button (hidden while open and on phones). Checked with headless Edge at 390×844, 1366×768 and 1600×1000.

**Visitor cards close and can be ignored (2026-11-30, owner request).** A card in #twin-review becomes one line without usage buttons when the chat ends (unless a request is waiting; it opens again if the visitor writes) and when the day is over (`desk_close_old`, pg_cron every 10 minutes, PC off too; it also expires unanswered requests). **Ignore** / **Remove** deletes the card; only a new request brings it back; limits don't change. Needs **`sql/21_close_cards.sql` first, then a redeploy** of the edge function. Tests: 8 new in `tests/deno/desk_test.ts`; the SQL (07, 11-17, 19-21) was also run in PGlite with net and cron stubbed.

**Visitor follow-ups (2026-11-30).** A visitor's "yes" to the bot's own offer is answered instead of being forwarded. Public answers still drop the owner's `history`; visitors get a separate `visitor_turns`: their own last exchange with the bot, only for a follow-up, their words wrapped as untrusted, never anything Gui typed. Bare yes/no replies are never forwarded. Tests: `tests/test_visitor_follow_up.py` (18).

**Visitor names and tidy cards (2026-11-30, owner request; personal links rejected).** A permanent number per browser (`visitors` table; "returning, visit N" counts days) instead of the day's order; an optional **Introduce yourself** form (name, company; only after a message that day, 5 changes a day, never in a prompt, shown inert, cleared by Delete chat) on cards, pings, live headers and thread names; an hour after a visitor was last here their card asks **Delete / Keep** (no ping; Delete also closes an open request); Discord calls retry on 429 (and 5xx for non-POST). The chat panel is now a flex column, so only the chat scrolls whatever rows are added. Needs **`sql/22_visitor_names.sql` first, then a redeploy**. Code: `visitor_intro.py`, `app.py`, `desk.ts`, `live.ts`, `index.ts`. Tests: `tests/test_visitor_intro.py`, Deno (65 in all); the SQL was also run in PGlite.

**Profiles (2026-11-30).** LinkedIn and JobStreet are public facts #45 and #46 (contact); asking about them, or the quick prompts, shows buttons that open them (`PROFILE_LINKS` in `site_content.py`: a changed link must be changed in both places). Links only: no API, no reading of the profiles.

**Site review (2026-12-01, owner: "do all").** LinkedIn and JobStreet in the hero; cards in the same order on a phone, links inside the card, no "No public repository yet"; stats two per row and smaller bubbles on a phone; a larger robot with a name for screen readers; the mini-game shuffles and preselects nothing; `.streamlit/config.toml` (light theme, purple; "Chat with Gui" stays red); darker labels; less empty space at the bottom; plainer Skills labels (2026-12-02: applications, no hardware); repositories named `*.md` aren't counted; `PROFILE_LINKS` is in `site_content.py`. Tests: `tests/test_site_page.py`. The pictures, CV and "My part" are still the biggest gap.

**Redesign (2026-12-02, owner; inspired by the layout of a product site, not its look).** No board, no tabs: menu bar, centred hero, number strip, sections (Projects three to a row, Skills as lists, Mini-game), footer without the email address (it stays out of plain links). Second round (owner): projects as one wide card each (text left, "Built with" right), wider gaps, bigger skills text, the quiz replaced by an "In progress" box, a grey full-width footer with columns. Third round (owner, from a reference): about 250 px from a section's end to the next heading; a Resume section between Skills and Mini-game (the newest PDF in assets/cv gives a download button, else "Coming soon"; the CV button left the hero). About 6.4 screens on a PC. CLAUDE.md "Layout Pattern" describes it.

**The aquarium (decided by the owner 2026-12-02; built and live the same day).** The hero's bubble box became an aquarium. Decided:
- **Bigger** than today's box (now max 1040 x 340 px; e.g. the column's full width, about 1180 px, and around 440 px high on a PC; smaller on a phone).
- **Water in the site's palette** (lavender to pink, soft light rays from the top, a sandy floor, a few swaying plants), all drawn in code: no image files, no new packages.
- **3 fish**, drawn by Claude (original, simple shapes), only for looks: they swim slowly with gentle turns, avoid the glass and turn at the walls. **Visitors can't click or drag the fish** (pointer-events off).
- **The bubbles stay as they are** (names, colours, floating in place, drag and throw). A fish that swims into a bubble pushes it away; bubbles bump each other as today.
- Pause when off screen (already done for the bubbles); fish still for reduced motion; fewer or smaller on a phone. Keep it calm: it must not pull attention from the projects.
- Where: `design.py` (`TECH_BUBBLES`, `_BUBBLES_JS`, `.tech-playground` styles). Check with headless Edge at PC and phone sizes, show the owner screenshots, push only when asked.
- **As built:** full column width, 440 px high (360 at 900 px, 290 on a phone). `AQUARIUM_FISH` (peach, lilac, mint; the mint one hidden on a phone, all 0.7x there), `_PLANTS`, `_SAND` and `_aquarium_scenery()` in `design.py`, inline SVG only; rays, plant sway and tail wag are CSS animations that pause off screen (`.paused`) and stop for reduced motion. In `_BUBBLES_JS` each fish turns slowly towards a mostly level heading, turns before the glass (faster near it), keeps off the sand and the top, turns away from another fish, and pushes bubbles aside (a held bubble pushes the fish instead). Bubbles now rest on the sand. Checked in headless Edge driven over its debugging port (plain `--screenshot` runs no animation frames): 40 s at 1440x900 and 390x844, fish never closer than 21 px to the glass and never on top of each other; still with reduced motion. Test: `test_the_hero_is_an_aquarium_with_three_untouchable_fish`.
- **Fixed 2026-12-02 (the tank was empty on the live site):** `st.html` cleans the page with DOMPurify's HTML profile, which removes every `<svg>`, and deletes any element (a `<script>` too) whose text has `<` followed by a letter, `/` or `!`. The drawings now travel in the script as JSON with every `<` written `<` (`_aquarium_art()`), and the script puts them in empty `.aq-back` / `.aq-fish` places; a fish without a drawing is skipped, so the bubbles always show. The test checks every script on the page against that rule. Checked this time in a real Streamlit server (a scratch app with only the hero), not a plain HTML copy.

**Resumes into the bot (asked for by the owner 2026-12-02; built the same day, see "as built" at the end).** The bot should answer from what the CVs say, not only offer the PDFs.
- **Source:** the three PDFs in `assets/cv/` (game, AR / VR, general). Read them once (pypdf is not installed: add it to the dev tools or read them with the Read tool), split into short standalone sentences, one fact each.
- **What to cover** (most is not a fact yet): education (Xiamen University Malaysia, B.Eng. Digital Media Technology (Hons), 2023 to 2027; SMK Tsun Jin, Business, 2017 to 2022); work (Gadang Works Sdn Bhd, Seri Kembangan, part-time finance intern, Aug to Sep 2026; part-time home tutor, Sepang, Sep 2025 to Apr 2026: Python, Tinkercad 3D modelling, IGCSE English); projects (Immersive VR Driving Simulation at the DMT Showcase 2025: Unity, C#, Meta Quest 2, Logitech G29 wheel and pedals; the AR automotive app's user testing with the Technology Acceptance Model; Interactive AR Card & Spatial Environment: Unity, Vuforia, C#; **Tropical Flame Rush**: multiplayer FPS in Unity with Photon PUN, red/blue teams, scoring, weapon loadouts; Escape From Mutation's owner parts: gun mechanics, boss encounters, keycard puzzles, button-triggered moving platforms, pause/resume, Enhanced Input, randomized footstep audio with Animation Notifies); skills and tools (C#, C++, Swift, Python; ARKit, RealityKit, Vuforia, Unity, Unreal Engine 5, Xcode; GitHub, Figma, Flutter, Tableau, Adobe Premiere Pro, Audition, After Effects, CapCut, Canva); languages (English and Chinese native, Bahasa Malaysia intermediate); extracurricular (Cheerleading Club secretary 2025/2026, competitions and campus events; committee member and event helper; DMT Showcase 2025 exhibitor).
- **How:** the usual cards, nothing saved without the owner: reuse the M3.4 path (proposals with a source line "From your CV (game / AR-VR / general)"), at most about 25 cards, sorted by topic, the 60% overlap rule makes updates instead of duplicates (e.g. the skills facts). All proposed as **public** (the CVs are public on the site). Leave out the photo and anything not on the website versions.
- **Watch for:** the CVs must agree with the facts: "five-member team", "single-player third-person", tutor dates. Where two CVs differ, ask the owner. Facts written in the bot's usual third person ("Gui ...").
- **Check:** `python tools/run_question_list.py` plus new questions ("Where did Gui work?", "What is Tropical Flame Rush?", "What languages does Gui speak?", "Has Gui used VR?").
- **As built (2026-12-02; owner: 5 at a time, Escape From Mutation is Blueprints only, never C++):** `cv_facts.py` holds 21 facts written by hand from the website CVs (no model call): 16 new, 5 updates of #5 (degree), #19 (VR driving), #10 (frameworks), #60 (media tools), #2 (Kuala Lumpur). `!cv` (or **Facts from my CV**, page 2 of the action panel; `console_cv.py`) posts the next ones as the usual fact cards in #twin-review, at most 5 open; each card says "📄 From your CV (game, AR / VR, general)". A decided card (saved, cancelled) is never asked again, one that expired undecided comes back; a fact whose words are all in an active fact is skipped. No SQL. Found by the routing test: "What languages does Gui speak?" missed the spoken-languages fact (now topic skills) and "Has Gui taught anyone?" was not understood (new keywords tutor/taught/teach/teaching to experience, speak/speaks/spoken to skills in `vocab.py`). `CV_QUESTIONS` (7, in `tests/step7_questions.py`) run offline (routing) and live in `run_question_list.py`. Tests: `tests/test_cv_facts.py`; 3 planted faults caught. Pinned guide text updated (messages 1 and 3; post it with `python tools/post_discord_guide.py --post`).

**Fish food (asked for by the owner 2026-12-02; planned, not built).** A small interaction in the aquarium: a little food bowl beside the tank; the visitor takes a pinch, throws it into the water, and a fish that notices it swims over, eats it, and goes back to swimming.
- **The bowl:** a small round bowl (drawn in code like the fish, inline SVG sent as JSON: see the `st.html` fix above) sitting on the sand at one corner of the tank, outside the glass or on a little ledge, with a few coloured pellets in it. It is a real button (`aria-label="Fish food"`, works with Enter/Space) with a hover hint "Feed the fish".
- **Taking food:** click or tap the bowl: the pointer shows a small pinch of pellets (or the bowl glows on a phone). Clicking the bowl again, pressing Esc, or 6 idle seconds puts it back.
- **Throwing:** click or tap anywhere in the water: 3-5 pellets drop there and sink slowly with a slight drift; on a PC a short drag-and-release throws them a little in that direction. Bubbles keep their drag-and-throw: a press on a bubble moves the bubble, not food.
- **The fish:** each fish "sees" pellets within about 180 px (less on a phone) in front of it; the nearest free fish turns towards the nearest pellet (same slow turning as today, a little faster), and when it reaches it the pellet disappears with a tiny bubble or a small mouth-open frame. Then it carries on its usual path. Pellets nobody eats settle on the sand and fade after about 8 s.
- **Limits so it stays calm:** at most 10 pellets in the water, a 1 s pause between throws, nothing is saved or sent anywhere (no database, no counts), the AI and the chat are not involved.
- **Phone and motion:** works by tapping; fewer pellets on a phone; with reduced motion the pellets appear and fade and the fish don't chase. Pauses off screen like the rest of the tank.
- **Where:** `design.py` (`_BUBBLES_JS`, `_aquarium_art()`, `.tech-playground` styles; a new `_FOOD_BOWL` drawing). Tests: the drawings contain no raw `<` in the script, the bowl is a labelled button, the pellet cap; check in a real Streamlit server with Edge over the DevTools protocol (click the bowl, click the water, wait, screenshot) at 390x844, 1366x768 and 1600x1000, show the owner, push only when asked.
- **Answered by the owner (2026-12-03):** the bowl sits **outside the glass**, on the page beside the tank; pellets are **warm orange** (like the peach fish); a pellet that touches a bubble makes it **wobble a little**.
- **Changed by the owner (2026-12-03, after trying it):** no wobbling bubbles any more (pellets still slide round them). A pellet that any fish's mouth touches stops sinking, stays at the mouth, shrinks and is gone after 1.2 s (`EAT_SECS`), then the small white bubble rises. Measured in Edge at 1366x768 and 390x844: 23 and 7 pellets eaten, each gone 1.18-1.2 s after the touch, moving at most 3 px from the mouth meanwhile; no wobble.
- **As built (2026-12-03, not pushed yet):** a pill-shaped button under the tank's bottom-right corner (`.aq-shelf`, `.aq-bowl`: the bowl drawing `_FOOD_BOWL` + "Feed the fish"; `aria-label="Fish food"`, `aria-pressed`). Pressed: it glows orange and says "Now click the water" ("Now tap the water" without hover); on a PC a pinch of 3 pellets follows the pointer. Each throw: 3-5 pellets (2-3 on a phone), 1 s between throws, at most `MAX_PELLETS` = 10 in the water; they sink at about 22 px/s with a slight drift, slide round a bubble and make it wobble (CSS `scale`, at most every 0.6 s per bubble), settle on the sand and fade after 8 s. A free fish notices the nearest free pellet within 180 px (120 on a phone) in front of it, swims 1.7x faster to it, eats it with its mouth (a small white bubble rises), gives up after 7 s or once the pellet is on the sand. Bowl again, Esc, or 6 idle seconds puts the food back. Reduced motion: pellets appear and fade after 3 s, no chasing, no wobble. Nothing is saved or sent. Checked in a real Streamlit server (scratch app with only the hero) in headless Edge over DevTools at 1366x768, 1600x1000, 390x844 and with reduced motion: food thrown, cap and pause hold, 3-7 pellets eaten in 8 s, a press on a bubble throws nothing, Enter/Esc work, fish stay inside, no page errors, a bubble wobbles. Test: `test_fish_food_bowl_sits_outside_the_tank_and_stays_calm`.

**Best resume for a job (owner, 2026-12-03; built the same day, not pushed yet).** After **A good fit?**, the chat names the resume that suits the job best and puts its download button first (filled, with "Best fit for this job" above); the other two stay. Owner's choices: only after A good fit? (and when the resume is asked for later in the same chat), best one first and marked, **the AI picks**. It is the same model call as the comparison (`job_match.RESUMES` in the prompt, `"resume"` in the JSON), so no extra messages; code checks it is game, arvr or general (anything else: General) and that the PDF exists, and no requirements or a failed call means no suggestion. **Clear** forgets it. Live check with the real model: a Unity game internship -> Game, an ARKit / Meta Quest XR internship -> AR / VR, a media and events internship -> General; `run_question_list.py` all passed. Tests in `tests/test_jobs.py` (2 planted faults caught).

**Three resumes (2026-12-02, owner):** the Resume section has three cards side by side (one column each on a phone): Game development, Software development, General (`site_content.CV_KINDS`). A PDF in `assets/cv` goes to the card whose key (`game`, `software`) is in its file name, any other PDF to General; a card without one says "Coming soon" (`portfolio_media.cvs()`, `assets/README.md`). Waiting for the owner's three PDFs (check them for phone number, address and IC first: the repository is public).

**Chat status dot (2026-12-02, owner).** The dot on the chat follows what visitors get (the site's mode), not the PC bot, because the AI runs on the site: green "online, full answers", yellow "low mode: answers come straight from Gui's notes" (also without a Gemini key), red "switched off. You can still leave Gui a message here.", purple "You're chatting with Gui · a person, not the AI" after Take over; each of Gui's messages has a "Gui · a person, not the AI" label (`ASSISTANT_STATES` in `app.py`). The "Gui is online / away" box still follows the PC bot. Typing in a #twin-live thread reaches the visitor only while the PC bot runs (Discord sends messages only to a bot that is connected all the time); otherwise use Reply…. Tests: 1130.

**Editor (2026-11-30).** `tsconfig.json` and `supabase/editor-types.d.ts` are for VS Code only (Deno names); not deployed.

**Owner steps: all done** (sql/18-22, the app created, secrets set, edge function redeployed). The app's address is https://jun-portfolio.streamlit.app/ (renamed from juns-twin in Streamlit's dashboard; nothing in the code depends on it). If the site looks down: share.streamlit.io, Reboot app. Free apps sleep after a quiet period, so open it before an interview. What is still to check live is in "Next steps".

## Known limits (accepted for now)

- **Crashes can't be announced.** Nothing is left running to do it. The next start posts "stopped without warning", and `/bot status` shows the last-seen time meanwhile.
- **An interview in progress is held in memory.** Restart, Quit and 30 idle minutes now post the review first (stored, survives restarts). Only a crash, a PC sleep or a shutdown during the questions still loses those answers.
- **Sleep detection depends on Windows.** The sleep notice relies on Windows sending its suspend message. Some laptops with "Modern Standby" may not, and then the clock-jump check reports it after waking instead.
- **The bot runs on the PC.** With the PC off, everything the owner chats with in `#twin-console` (answers, cards, interview, review words, forwarded questions) waits. What works with the PC off, on Supabase: `/bot status`, `/bot start`, `/bot site`, the visitor cards and grants, the live chat view with Take over / Reply… / Delete chat, usage warnings and the idle check. Typed replies in a thread and the "Gui is online" status need the PC bot. Always-on hosting is listed under "Later".
- **Visitors' forwarded questions (M2.3) are posted by the PC bot**, so they appear in `#twin-review` only while the bot runs (the live chat view shows them at once either way).
- **Taught words are public (audit P6, decided 2026-11-29).** Aliases and custom keywords apply to visitors' questions (decision D), so they are readable with the public key and a visitor can tell a taught word from an unknown one. The owner accepted this: the server has only the owner, every fact is public, and the alias card now says "Visitors' questions will understand this word too". Revisit if private facts or other server members come back.



## Step 5: add, update, delete by chat (built, `twin_write.py`)

**As built.** The draft below is what was planned; these points describe how it works now.

- **Routing.** A message that is clearly a question (ends with `?` or starts with a question word, and contains no change word such as add, save, remember, update, change, delete, remove, forget, hide, share) or that is only small talk goes straight to the answer path, with no extra model call. Everything else goes to the classifier. If the model is unavailable or its reply is unusable, the message is answered as a question, which is the behaviour from before step 5, and nothing is written.
- **Classifier.** The model sees the message and the active facts (id, topic, text). It returns up to 3 items (`add`, `update`, `delete`, `question`, `unclear`) with text, topic and target id. Code checks every field: an invalid topic is replaced by the keyword map's guess (else `personal`), an invented target id is ignored, empty or too-long text is refused. A message that mixes a fact and a question gets a card for the fact and an answer for the question.
- **Visibility** in the model's reply is ignored. It is chosen only by the Save (owner only) / Save (public) buttons.
- **Matching (section G).** An `add` that overlaps an active fact in the same topic by 60% or more becomes an update card. Such auto-detected update cards have an extra **Add as new instead** button, because 60% is still a guess. An `update` uses the model's target id if it is a real active fact, else the best match of 60% or more, else it becomes an add card with a note. A `delete` uses the same rule, else replies "I couldn't tell which fact to delete" and points to `!delete <id>`. An exact duplicate of an active fact is not proposed.
- **Cards.** Add and update cards: **Save (owner only)**, **Save (public)**, **Edit text** (form pre-filled with the text), **Cancel**, and a **topic menu**. Each one carries the one-line public warning (decision 3). Update cards show the old and the new text. Delete cards: **Delete** / **Cancel**. `!hide` / `!share` cards: **Make owner only** / **Make public** / **Cancel**. Unclear cards: **It's a fact** / **It's a question**. All are `fact` proposals (no new SQL) and are auto-ignored after 48 hours like the other cards.
- **Saving.** Add: inserts the fact and files its category automatically. Update: inserts the new row with `supersedes_id`, then marks the old row `superseded`. If the old row changed in the meantime, the new row is rejected again and nothing changes. The new row keeps the old row's category. Delete: `rejected`. A saved fact's card keeps one **Change category** button. Double clicks are harmless.
- **Commands.** `!facts` (also `!facts public`, `!facts private`, `!facts <topic>`), `!pending` (every open card with a link), `!delete <id>`, `!hide <id>`, `!share <id>`.

## Step 6: interview mode (built, `interview.py`)

- **Start:** `!interview <topic>` (projects, experience, education, skills, availability, contact, personal). Only one interview runs at a time. A round is up to **15 questions** (`MAX_QUESTIONS` in `interview.py`; `!interview <topic>` again starts another round).
- **While interviewing, nothing is saved and no cards are posted.** Every message you type is the answer to the current question (so ask normal questions after it ends). After each answer the question message shows what the bot understood ("✅ Answered. I noted: …"). Answers are held in memory until the review.
- **Buttons under every question: Done, Skip, Stop interview.** Typing works too: `skip`, `done`, `stop`, `!stop`.
  - **Skip** moves to the next question.
  - **Done** ends the interview early and goes to the review with the answers you gave so far.
  - **Stop interview** **discards this round's answers**, only this round's. It asks first ("Stop and discard your N answers?" with *Yes, discard my answers* / *Keep going*), because it throws away up to 15 answers. With no answers yet it stops straight away. Facts saved in earlier interviews or any other way are never touched.
- **The review (at the end).** When the round ends (15 questions, nothing left to ask, **Done**, or 30 minutes idle, which keeps the answers) the bot posts one message per answer: its number, the question, and the fact, with **Owner only / Public / Don't save**. The chosen button is highlighted and you can change your mind. A summary message at the top counts the choices; its **Confirm** button stays **disabled until every answer has a choice**. Only Confirm saves anything. **Discard all** drops the whole review.
- **Confirm** saves each answer as the visibility you chose, in the interview's topic (chosen by code), through the same checks as a single Save (a fact changed meanwhile or an identical fact saved meanwhile is reported, not duplicated). Facts are filed in categories automatically. Exact duplicates of saved facts are left out of the review with a note, and a fact that overlaps an active one by 60% or more is shown as "Replaces #N" and saved as an update (the old version is kept as history).
- **Changing answers afterwards, any time.** After Confirm, each saved answer keeps buttons: **Make public / Make owner only** (opens the usual confirm card, so it asks once more) and **Change category**. The usual tools still work too: `!facts`, `!hide <id>`, `!share <id>`, `!delete <id>`, or just tell the bot the new version of a fact.
- **Restarts.** The review is stored in the database (as flagged proposals), so its buttons still work after a restart, and unreviewed items expire after 48 hours like other cards. The interview itself (before the review) is in memory, so a restart during the questions ends it and loses those answers.
- **Questions** come from the model, which sees the facts already stored on the topic (so it doesn't ask what is known), your facts from other topics (so it stays close to your real profile), and the questions already asked. It is told not to assume tools or experience you haven't mentioned. Code rejects empty, very long or repeated questions (also near-repeats, 60% overlap). If the model is unavailable or has nothing new, a built-in list of questions per topic is used.
- **Answers** are split by the model into up to 3 short standalone first-person facts that keep every detail and add nothing. "lol nothing" gives no fact and the bot moves on. If the model is unavailable, the raw answer is kept as one `Q: ... | A: ...` fact.
- **Visitors** can't reach any of this: it only runs for the owner in the console channel.

## Bot panel and power (built before step 7: `bot_control.py`, `power_events.py`, `status_store.py`)

**Running without a window.** `python main_bot.py`, or double-clicking `start_bot.bat`, starts the bot **in the background** (pythonw, no window) and returns, so closing the terminal no longer stops it. Everything it prints goes to `bot.log` in the project folder (rotated at 1 MB). `python main_bot.py --foreground` keeps it in the terminal for debugging. A second start is refused while one copy is running. There is no auto-start; the owner starts it by hand.

**The panel** (type `bot panel`, 8 words or fewer): **Sleep, Restart, Turn off, Close**. Every action runs only when its button is pressed.
- **Sleep**: online but idle; every message gets 😴. `bot panel`, `start bot` or **Wake up** wakes it.
- **Turn off** asks first, with two choices:
  - **Turn off**: the bot looks offline (invisible) and ignores everything silently, but the program keeps running. Typing `start bot` or `bot panel`, or `/bot start` from any device, turns it back on.
  - **Quit completely**: the program stops. Only the PC can start it again.
- **Restart**: a fresh copy in the background (no window).
- **Close**: removes the buttons; nothing else changes.

**Notifications** in `#twin-console`. Power changes mention the owner so the phone gets a push:
- 🟢 **Bot is on**: on every start, and when turned on from off.
- 🔴 **Bot is off**: Turn off.
- 🔌 **Bot quit**: Quit completely.
- 💤 **The PC is going to sleep, so the bot turned off**, and 🔌 **The PC is shutting down, so the bot turned off**. A hidden window (`power_events.py`) gets Windows' sleep and shutdown messages a few seconds before they happen. As the owner asked, the bot then quits and does not come back by itself after the PC wakes.
- 💤 **The PC was asleep (since …), so the bot turned itself off**. This is a backup for a sleep that was not announced: the bot notices the clock jumped and quits.
- ⚠️ **Last time the bot stopped without warning (last seen …)**: posted on the next start after a crash, power loss or a killed process. The local file `.bot_running` exists only while the bot runs and is removed on every clean exit.
- Sleep and wake are not power changes: "Bot is awake" without a ping.
- A crash itself can't be announced (nothing is left running to do it). The next start reports it, and `/bot status` shows it meanwhile.

**`/bot start` and `/bot status` from any device**, even when the PC is off:
- The bot writes its state and `last_seen` to the Supabase table `bot_status` every 15 seconds (`sql/07_bot_status.sql`).
- A Supabase Edge Function (`supabase/functions/power-switch`) answers the `/bot` command of a second, tiny Discord app called "Twin Power". It runs on Supabase, not on the PC.
- If the bot was seen in the last 60 seconds, `/bot start` asks it to turn on, and the bot does within about 15 seconds. Otherwise it replies **"The PC is not on, so I'm unable to start the bot"**, or that the program was quit on the PC, with the last-seen time.
- The main bot can't receive slash commands this way, because an Interactions Endpoint URL would move all of its buttons off the gateway. That's why a second app is needed.
- Only the owner can use the command: it's hidden from non-admins, and the function checks the user ID.

**One-time setup (owner)**
1. Supabase SQL editor: run `sql/07_bot_status.sql`.
2. Discord Developer Portal → **New Application** "Twin Power". Copy the **Application ID** and **Public Key** (General Information). Under **Bot**, press **Reset Token** and copy it.
3. Add to `.env`: `POWER_APP_ID=...` and `POWER_BOT_TOKEN=...`.
4. Invite it to the server: OAuth2 → URL Generator → scope **applications.commands** only → open the URL → choose the server.
5. Supabase → Edge Functions → create a function named `power-switch` with the code from `supabase/functions/power-switch/index.ts`. Turn **Enforce JWT verification OFF**, because Discord signs requests itself. Under Edge Function **Secrets**, add `DISCORD_PUBLIC_KEY` (from step 2) and `OWNER_DISCORD_ID` (same as `.env`). With the Supabase CLI instead: `supabase functions deploy power-switch --no-verify-jwt`.
6. Run `python tools/register_power_command.py`. It registers `/bot` and prints the endpoint URL.
7. Developer Portal → Twin Power → General Information → **Interactions Endpoint URL** = that URL → Save. Discord tests it right away; it saves only if the function answers correctly.
8. Restart the bot (panel → Restart), then try `/bot status`.

**Not built (by choice):** auto-start with Windows (the owner starts it by hand for now). An always-on server instead of the PC is for later (see "Later").

## Command menu (`command_menu.py`)

- **Two pages (2026-11-29):** page 1 has the interview menu, facts, categories, ask, unknown words, status, **Chat limits** (`!limits`), **Change a limit…** (a form for `!limits <name> <number>`), **More ›** and **Close**; **More ›** shows page 2 (log, journal, vault, GitHub sync, **‹ Back**, Close). `!commands` also lists the website-chat commands, `/bot site`, and what #twin-review and #twin-live do. The pinned guide for #commands is `docs/DISCORD_GUIDE.md` (three paste-ready messages). The fact browser will need a place on page 1.
- **Typing `action`** (alone) opens the **action panel**: an **interview topic** dropdown, then Facts, Pending, Delete / Hide / Share a fact, Categories, File a fact, Move / Rename category, Teach a word, Ask, Ask as visitor, New chat, Unknown words, Status, Log, Journal, Vault, GitHub sync, and **Close** (removes the buttons). The panel is full (5 rows of 5), so the bot panel is opened by typing `bot panel`, not from here.
- **`!commands`** (or `!help`) only lists every command with what it does and how to type it. No buttons: only `action` opens the panel.
- **Buttons that need input** (a fact number, a question, a category path) open a small form. Code checks the input; a fact number must be a number, for example.
- **A button runs exactly the command you would type.** The text goes through the normal message path, so every rule stays the same. Delete, Hide and Share still show their confirm card, and the menu itself never changes anything.
- `action` also works during an interview without being taken as an answer, and menu commands during an interview are not answers either.
- Owner only, and asleep or turned off it is refused like every other button. `!teach` is not in the menu, because it is due to be retired.

## Step 5 draft (original plan)

- **Trigger.** An owner message in the console that states a fact ("I also did a hackathon in May 2026") or asks for a change ("update my internship to April 2027", "delete the hackathon fact") starts the write path. Questions go to the answer path as before.
- **Classification.** Gemini returns `{action: add | update | delete | question, text, topic, visibility, target_id}` as JSON. Code validates every field. If the action is unclear, the bot asks "Is that a fact to save, or a question?" with two buttons.
- **Add.** Proposal card with **Save (owner only)**, **Save (public)**, **Edit text**, **Cancel**. Category is filed automatically (section H). Expires after 48 hours (same auto-ignore as other proposals).
- **Update.** The bot finds the closest active fact (60% overlap rule, section G). The card shows old and new text side by side, with the same buttons. Saving sets the old fact to `superseded` and links the new one.
- **Delete.** The card names the fact (id and text) and asks for confirmation. Confirming sets it to `rejected`. Nothing is physically deleted.
- **Visibility changes.** `!hide <id>` and `!share <id>` show a confirm card before changing anything.
- **Category edits** stay immediate, as decided in section H (exception to the confirm rule).
- **Public side.** Visitors can never trigger any of this. Their text only goes to the pending queue (Milestone 2).

**Decisions confirmed by the owner (step 5):**
1. **Plain statements always create a proposal card.** No command prefix is needed, for example "I also did a hackathon in May 2026" produces a card. Nothing is saved without a button press.
2. **Every delete needs a button press**, including facts added just before. The card names the fact (id and text) and waits for confirmation.
3. **Save (public) shows a warning** on the card: one line saying visitors will be able to see this fact.

## Build order

### Milestone 1 — private bot that knows the owner

1. **Secure the basics.** Move keys from `config.py` to `.env` and rotate any keys that were printed during planning. Turn on row-level security. Add owner-ID and channel-ID checks to `main_bot.py`.
2. **Facts table and bulk seed.** Create the `facts` table. Import from `CONTEXT.md`, the README, the résumé and GitHub READMEs. The owner picks visibility for each fact during import.
3. **Model wrapper and retrieval.** One function for all model calls, with provider and model name from `.env`. Retrieval uses the topic keyword map (A.2) as the starting point. Also build:
   - alias learning (D): `term_aliases` table, owner confirms each new alias;
   - not-understood queue (E): `unknown_terms` table and `!unknown` review;
   - free-form reply style (F), with the label and fact list kept in code.
   The learning is a first version. It will improve as the owner reviews terms.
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

### Milestone 2: read this first (recommendations, written 2026-11-29 at the end of Milestone 1)

**Where things stand.** The bot's public answer path (`twin_core.answer_question(audience="public")`) is built, tested and leak-tested, but **the public site does not use it yet.** The site's chat (`app.py` → `ai_service.generate_twin_reply`) still answers from a hard-coded `PORTFOLIO_CONTEXT`, the learned persona and recent journal rows, at temperature 0.75. So none of the guarantees (facts only, labels, "I don't have that", no leaks) apply to what recruiters see today. Closing that gap is the first job.

**Decisions confirmed by the owner (2026-11-29):**
1. **Hosting:** Streamlit Community Cloud, live only **after steps 8–10** (forwarding, untrusted text, usage limits) are built.
2. **Forwarded questions (step 8)** arrive in **`#twin-review`**. An approved or answered question **becomes a fact** (owner only or public, the owner's choice) for the next visitor; nothing is sent back to the original visitor.
3. **Visitor identity for limits (step 10):** **per browser session**, plus a global daily limit and a hard monthly budget as backstops.

**Build order (one per session):**

| # | What | Model | Notes |
|---|---|---|---|
| M2.1 | **Switch the site's chat to the facts.** `app.py` calls `twin_core.answer_question(question, audience="public")` and shows the label; retire `PORTFOLIO_CONTEXT`, the persona block and the journal context from the chat prompt. | Sonnet build, Opus review | The site has no admin key (`TWIN_PUBLIC_SITE`, audit P3), so category paths need a **public-safe view** first (`sql/08`: paths of categories on the path of public active facts only; the "known gap" in section H). Keep `ai_service`'s GitHub repo data only if it goes through facts. Extend `tests/test_leak.py` to the site path, and keep `tools/run_question_list.py` at 20/20. |
| M2.2 | **Step 9 first: visitor text is untrusted** (before anything forwards it). | Opus | Visitor text only ever goes to the answer path, never to `twin_write`, `interview` or `!` commands. Wrap it in clear delimiters in prompts. When it is echoed into Discord: `allowed_mentions=none` (a visitor typing `@everyone` must not ping), shown as a quote or code block, length-capped. Add tests with hostile visitor text. |
| M2.3 | **Step 8: question forwarding.** | Sonnet | The site can't reach the PC bot directly. Use a table (e.g. `visitor_questions`) that the public key may only **insert** into (narrow RLS: pending, length-capped), which the bot polls like the review loop and turns into cards with the drafted answer. The same path can carry visitors' unknown words: today `record_unknown_terms` silently fails on the site (the public key may not write `unknown_terms`). |
| M2.4 | **Step 10: usage limits.** | Opus | Counters in Supabase, incremented atomically (an RPC), not in Streamlit session state alone. Approval buttons in Discord (yes +10 / yes for today / no; no reply = no). Hard monthly budget. Tests for the counters and for "no reply means blocked". |
| M2.5 | **Step 11: deploy.** | Sonnet | Host secrets: `SUPABASE_URL`, `SUPABASE_KEY` (publishable), `GEMINI_API_KEY` only. **Never** `SUPABASE_SERVICE_KEY` or `SITE_OWNER_MODE` on the host. Check the live site with the question list before sharing the link. |

### Milestone 2: as built (2026-11-29)

**M2.2 as built (`untrusted.py`, 2026-11-29):**
- **Cleaned first.** Every visitor message (site chat, unknown words stored from it) loses control, zero-width and bidi characters and is capped at 500 characters (`MAX_VISITOR_CHARS`; the site's input box has the same limit). `twin_core.answer_question` does this itself for the public audience, so no caller can skip it.
- **Data, not instructions, in prompts.** A visitor's message reaches the model only inside `<visitor_message>` tags, which the text itself can't close (tag-like text is defused), and every such prompt carries `untrusted.PROMPT_RULE`. Same for the example question in the review-word suggestion prompt. The owner's own messages are unchanged.
- **Inert in Discord.** A visitor's words are shown exactly as written, in a code block that the text can't close (backticks swapped for a look-alike), capped at 300 characters, under "Visitor wrote:", so manipulation attempts are visible but nothing renders, links or pings. Review cards are sent and edited with no mentions allowed, and the bot's client never allows @everyone, @here or role pings at all (`console_state.NO_MASS_PINGS`; owner pings still work). `untrusted.for_discord` is what M2.3 uses for forwarded questions.
- **No route to writes or commands.** A test walks the imports of `app.py` and `ai_service.py`: they can't reach `twin_write`, `interview`, the `console_*` modules, `command_menu`, `review_board`, `main_bot` or `discord` at all. Hostile site messages (`!delete 1`, `action`, `bot panel`, "save a public fact", prompt injections, mass pings, 5,000 characters) change no table and only read, even when the model obeys the visitor.
- `tests/test_untrusted.py` (50 tests), each guard proven by planting its removal (9 plants, all caught). Live: 20/20, and the real model refused an injected "save a fact", a fake closing tag and an "add an insult" request.

**M2.3 as built (`visitor_questions.py`, `console_forward.py`, `sql/09`, 2026-11-29):**
- **Which questions (confirmed by the owner):** only the ones the site couldn't answer from public facts (`no_info` and `not_understood`). Answered questions and small talk are not forwarded. Also a model reply that cites no fact and isn't a clarifying question (`TwinReply.unanswered`): found in the live end-to-end check, where a matched topic made the model say "I don't have that information". Such a reply shows no source label on the site.
- **Live end-to-end check (2026-11-29), passed:** a question through the site's own code path (no admin key) was stored, became a card in `#twin-review` within about 5 seconds, and the same question again in different capitals merged into it ("asked 2×", 48 hours restarted). The live tool checks sql/09's rules: the public key gets "permission denied" on read, and a row that skips the queue is refused.
- **The site's outbox.** The site inserts the cleaned question into `visitor_questions` with the publishable key: insert only, only the `question` and `kind` columns (column grant), no read, no update (`sql/09`). The insert asks for nothing back (`returning="minimal"`), because reading it back would need read access. The visitor's reply gets "I've passed your question on to Gui, so the answer may be here next time." only when the insert worked. This is the site's only write.
- **Cards.** The bot's review loop (every 45 s, only while the bot is on) turns new rows into cards in `#twin-review` (confirmed by the owner). A card is a "teach the answer" prompt flagged as a visitor's: the visitor's words in an inert code block (M2.2), sent with no mentions; **Answer (owner only)**, **Answer (public)**, **Ignore** (the existing `tw:ans:` buttons and form); the topic the answer will be saved under (the keyword map's guess, else `personal`). `!pending` lists it as "🌐 visitor asked: `…`" (inert).
- **Repeats.** The same question again (same words, ignoring case and punctuation) bumps "asked N×" on its open card and restarts its 48 hours. After an answer or Ignore, a new ask makes a new card; an answered question is normally answered from the new fact and not forwarded at all.
- **Flood guard.** At most 20 open visitor cards; more questions wait in the table (status `new`) until the owner clears some. Real per-visitor limits are M2.4.
- **After the answer (confirmed by the owner).** The answer is saved as `Q: <visitor's question> | A: <answer>` with the chosen visibility, filed in a category like every answer, so the next visitor who asks gets it. Nothing is sent back to the visitor who asked. Unanswered cards are auto-ignored after 48 hours like every card.
- **Draft.** If an owner-only fact sits in a matching topic, the card shows a draft from those private notes (only the owner sees it). The visitor's question is wrapped as untrusted data in that prompt too (`answer_question(..., untrusted_text=True)`). No model call otherwise. With every fact public today, there is normally no draft.
- **Unknown words from visitors** are not queued as separate word cards: the question card covers them, and answering it teaches the words (they appear in a stored fact). This keeps visitors from flooding the word review.
- `tests/test_forwarding.py` (26 tests: the site, RLS of sql/09, cards, repeats, flood guard, answering, ignore, 48 hours, `!pending`, draft, asleep). 10 planted faults: 9 caught; the tenth was harmless, because `submit()` itself refuses any other kind.

**M2.4 as built (`limits_store.py`, `console_limits.py`, `sql/11`, 2026-11-29):**
- **Limits (confirmed by the owner):** 20 messages per visitor session per day, 200 per day for all visitors, a hard monthly budget of 3,000 that no approval can pass, and at most 10 open requests at once. All four live in the one row of `chat_limit_settings` and can be changed there. Days and months are Malaysia time.
- **Visitor = browser session** (confirmed): the site makes a random id per session (`visitor_id`). It is made on the server, so a visitor can't pick it; reopening the site gives a new one, which is what the daily and monthly caps are for.
- **Counted in Supabase, atomically.** Before every visitor message the site calls `use_chat_message(session)` (sql/11, SECURITY DEFINER). It locks the day's row, checks the month, the day and the session in that order, and either counts the message or refuses it. The public key can call only that function; it can't read or change any counter table. Over a limit, the visitor gets the limit message and nothing else runs (no model call, no forwarding, not counted). **Fails closed:** if the limits can't be checked, the chat doesn't answer.
- **Asking the owner.** The first time a visitor hits the limit that day, the function records a request; the review loop posts it in `#twin-review` and **mentions the owner** (confirmed), with **Yes, +10** / **Yes, for today** / **No**. The site-wide limit gets one request per day with **Yes, +50 today** / **No**. Cards show counts only (this month's total against the budget), never visitor details. After +10 runs out, a new request can follow; after No, none that day.
- **No answer means no.** The visitor stays blocked; an unanswered request expires at midnight and its card says so. Double clicks grant once. Only the owner can press the buttons.
- Visitor messages (step 10 wording): "You've reached the chat limit. A request for more has been sent to the owner." / after No or when requests are capped: come back tomorrow, plus the GitHub link / the site-wide and monthly versions.
- `tests/test_limits.py` (24 tests) against a Python copy of the SQL function in the fake (kept line by line with sql/11). 8 planted faults, all caught. The live tool checks the real function without counting anything (it must refuse a bad session id) and that the counters can't be read with the public key.

**Visitor desk as built (2026-11-29, M2.4 follow-up; all four choices confirmed by the owner):**
- **Cards work with the PC off.** Supabase draws them: a trigger (sql/12, pg_net) calls the `power-switch` edge function whenever a visitor's count, grant or request changes; the function posts or edits the card through the **Twin Power** bot, and the buttons come back to the same function (Twin Power's interactions endpoint). Every decision goes through the database function `desk_grant()`. The trigger's call carries a secret from `desk_config` (no public access) that the function checks. The PC bot stops posting its own limit cards once `desk_config` is filled in.
- **One live card per visitor per day** in #twin-review: "Visitor N is chatting · used X of Y today", their last 5 questions (inert code block, M2.2), this month's total against the budget. Buttons: **+10 / +25 / +50 / Unlimited today / Custom…** (a form: any whole number 1-1000) and, once they asked, **No**. The site-wide card: **Yes, +50 / Yes, +100 / Custom… / No**. Cards from an earlier day close themselves when pressed. No ping for chatting; a **ping** (a reply to the card that mentions only the owner) when a visitor asks for more or reaches the limit, deleted once decided.
- **The site:** "N of 20 messages left today. Reloading the page clears the conversation, not this count."; a **Request more messages** button (also before the limit), "request sent" once asked, "can't allow more today" after No; "Gui can read the questions asked here"; and **"Gui is online now" / "Gui is away"**, from the PC bot's view of the owner's Discord status (fresh within 90 s; only online/away is ever shown, the public key can't read bot_status).
- **A visitor = a browser** now, not a page session: a random id kept in the browser's localStorage by a tiny CCv2 component (`visitor_id.py`), so reloading keeps the count. Clearing storage or another browser still gives a new id; the daily and monthly caps remain the backstop. Until the browser answers (first moments) or if storage is blocked, a per-session id is used.
- **`!limits`** shows the defaults and this month's use; `!limits visitor 30`, `!limits daily 300`, `!limits month 5000`, `!limits requests 10` change them.
- **Busy model, friendlier:** when Gemini can't answer (e.g. HTTP 503), visitors now get "I'm a bit busy right now … here is what Gui has written on it. Please try again in a moment" plus the matching facts; the owner still sees the technical reason.
- Tests: `tests/test_visitor_desk.py` (29, the fake mirrors sql/12) and `tests/deno/desk_test.ts` (17; run `npx --yes deno@2 test tests/deno/`). 10 planted faults (5 Python, 5 edge function), all caught. Not testable here: the browser component's JavaScript (no browser) and the real trigger/function chain (needs the deploy); both are checked live after setup.
- **Live question list on 2026-11-29: blocked**, Gemini answered HTTP 429 (the day's free-tier quota was used up by testing). Re-run after the quota resets. Worth knowing for the deploy: the free tier's daily request limit can be lower than the site's 200-per-day cap plus the owner's own use.

**Live chat view and takeover as built (2026-11-29; confirmed by the owner):**
- **Where:** a private channel **#twin-live**. Each visitor gets a header message there ("👀 Visitor 3 · live chat · date") with a thread on it; every question and answer appears in the thread as it happens (the visitor's words inert, M2.2). Posted by Supabase through Twin Power (trigger on `chat_messages`, sql/14), so it works with the PC off. The #twin-review card stays for granting messages.
- **Two people chatting at once was never a problem:** every visitor message is its own model call. What all visitors share is the model's daily quota.
- **Takeover (buttons + reply form):** the header has **Take over** / **Reply…** and, while taken over, **Reply…** / **Hand back to the bot**. Reply opens a form (works from the phone with the PC off) and also takes over. While taken over the bot makes no model call and counts nothing; the visitor sees "Gui is answering you personally now" and Gui's replies appear on the page as **Gui** within about 5 seconds (the chat history is a `st.fragment(run_every="5s")` that checks `chat_updates`, only for visitors who chatted in the last 30 minutes). "Gui has joined / left the chat" notes appear on both sides. Takeover ends by itself after 10 minutes without an owner reply.
- **Safety:** the public key can't read `chat_messages` or write it directly; `chat_reply` adds one bot line per counted message only (no padding), visitor-only lines only while taken over; a visitor's page only ever gets its own session's owner lines.
- Tests: `tests/test_live_chat.py` (11) and `tests/deno/live_test.ts` (10); 6 planted faults, all caught. The one-file dashboard function now merges `desk.ts` and `live.ts`.

**Usage warnings and site modes as built (2026-11-29; all choices confirmed by the owner):**
- **Warnings** (posted by Supabase in #twin-review with a ping, PC on or off, each once): **20% left** and **used up** for today's cap (all visitors) and for the monthly budget; **Gemini out of quota** (the site saw HTTP 429; at most once an hour); and **a visitor left a message** while the site isn't in normal mode (once per visitor per day). Each says what was used and what to do.
- **Modes:** **normal** (AI answers), **low usage** (no AI: the matching public facts as written, `twin_core.basic_answer`, plus "Your message has been passed on to Gui"; every message appears in #twin-live), **off** ("Gui has switched the assistant off for now", the GitHub link, and the message still reaches Gui). Nothing is counted in low or off mode. Visitors see a banner for low and off. Takeover works in every mode.
- **Automatic low mode** when today's cap (until midnight), the monthly budget (until the 1st) or Gemini's quota (for an hour) runs out. It never overrides the owner's own choice, and ends by itself.
- **Control: `/bot site`** (Twin Power, works from the phone with the PC off): without a mode it shows today's and this month's usage, visitors, open requests and the mode (and why/until when if automatic); `mode:normal|low|off` switches. `!limits` also shows the mode.
- Behaviour change for M2.4: when today's cap runs out, the site no longer refuses but goes to low mode; the site-wide 🚦 request (+50) appears only if the owner switches back to normal while the cap is still used up.
- Bug found by the tests and fixed before shipping: the message that used up a cap was logged as a "message left for Gui" (it was written after the switch to low mode) and pinged the owner.
- Tests: `tests/test_site_modes.py` (15) and `tests/deno/modes_test.ts` (4); 7 planted faults, all caught.
- **Answering Discord in time:** card and thread buttons, forms and `/bot site` are acknowledged at once and finished in the background (`EdgeRuntime.waitUntil`), then the card is updated and a private ✅ confirmation is sent ("Allowed 8 more messages today for Visitor 3"). Live question list 2026-11-29 16:00: all 29 checks passed (Gemini's quota back).

**Chats end and are kept; typed replies; Delete chat (2026-11-29, sql/16; confirmed by the owner):**
- Verified live first: while taken over, the visitor's messages appear in the thread and Gui's reply reaches their page; after handing back, the bot's questions and answers keep appearing.
- **20-minute rule:** a takeover ends after 20 minutes with no message from EITHER side (was: 10 minutes without an owner reply). A chat **ends** after 20 quiet minutes, or about 2 minutes after the visitor's page stops checking in (tab closed; the page's 5-second check now says "still here"). A pg_cron job on Supabase checks every 2 minutes, so it works with the PC off. The thread gets a note only the owner sees ("💤 ... everything is saved"), the header says **Chat ended**; nothing is deleted. A visitor writing again the same day reopens it ("▶️ The visitor is back"). Discord archives a quiet thread after a day; archived threads stay readable.
- **Typing in the thread:** while the PC bot runs, whatever the owner types in a visitor's #twin-live thread is sent to the visitor as Gui (it takes over like Reply…, ✅ reaction, not repeated in the thread; ⌛ if that day is over). Reply… on the header still works from anywhere. Needs the PC bot added to #twin-live.
- **Delete chat…** on every header asks first (privately): Yes, delete this chat / Keep it. Yes removes the chat's lines from the database and its thread and header from Discord (Twin Power needs **Manage Threads** in #twin-live). The visitor's message count stays.
- Fixed: the privacy check counted the Twin Power bot as a person (it is a server member since the visitor desk) and warned wrongly; it now counts people only.
- Tests: test_live_chat.py now 17, deno live_test.ts 13; 3 planted faults caught. Not testable offline: the SQL of the idle check (pg_cron); checked live after setup.

**Idle time is a setting, 10 minutes (2026-11-29, sql/17):** the owner found 20 minutes too long. A takeover and a live chat now end after `idle_minutes` quiet minutes (default 10, 2-240), changed with `!limits idle <minutes>`; the header shows it. Live-tested before the change: the pg_cron job ended a quiet chat by itself (~2 minutes), a new visitor message reopened it, and a reply typed in the thread reached the visitor's page once (✅). `tools/refresh_live_headers.py` redraws today's headers after a deploy (older headers had no Delete chat… button).

**Delete chat fix (2026-11-29):** deleting worked (lines gone, thread and header removed), but the state change it makes triggered a redraw, which found no thread and created a NEW empty "Visitor 3" header and thread. drawLive now only makes a header + thread when there is a line to post. Also live-confirmed: the tab-closed rule ("👋 The visitor left the page") ended Visitor 4 by itself; sql/17 is run (idle 10 minutes).

**Found in M2.1** (accepted for now):
- The site's chat has no follow-ups: `answer_question` drops history for the public audience (so the owner's private chat can never reach it), which also drops the visitor's own earlier messages. "What about the other one?" on the site gets "I don't have information". Revisit only with a separate, visitor-only history.
- `!askpublic` and the live tool now also read categories through `sql/08`, the same as the site.

**Working rules that served well (Milestones 1 and 2):**
- Read this file and `CLAUDE.md` first; one step per session; `/clear` between steps.
- Every change: tests first or alongside, `python -m pytest` green, then the live question list, then a commit.
- Prove safety tests by breaking the code on purpose (plant the leak, check the test fails, restore).
- Real data and keys: check them with read-only scripts that print counts, never values; never paste or screenshot `.env`.
- Anything that changes what visitors see, or writes to the real database, is confirmed with the owner first.
- Live end-to-end checks after each setup (a test visitor through the site's own code path) found real bugs the offline tests could not: an unanswered reply not forwarded, a missing button after "Unlimited today", a redraw creating an empty thread. Keep doing them.
- This shell's heredocs eat backslashes: write edit scripts to the scratchpad and run them, or use the Edit tool.

## Owner dashboard (built 2026-12-01)

**As built:** `start_dashboard.bat` opens `owner_dashboard.py` at http://localhost:8765 (PC only). `owner_readonly.py`: the page refuses any other address and the public site's process, and the database clients of that process can only `select`. `owner_data.py` counts (no model calls, no names, session ids, job scopes or contact details). Tabs: Overview (topics, growth per week, gaps, facts due for a check), Category map (block map; the facts of a category through the menu under it, not by clicking), All facts (filters, search by words or number), Review, Visitors (7 / 30 / 90 days: per day, topics, asked most, not answered, what interviewers looked for). Charts: Streamlit's own ECharts, so no new package. Tests: `tests/test_owner_dashboard.py`.

Decisions confirmed by the owner: **option A**, a local-only dashboard.

- **Where:** a Streamlit page that runs only on the owner's PC (`localhost`). Nothing is deployed, and no one else can open it. PC only, not phone.
- **Read-only.** It shows information but cannot change anything. **Discord is the only place to edit**, so there is one set of rules for changes (confirm steps, visibility, history). The dashboard code uses read functions only.
- **Owner only.** The charts are for the owner. There is **no public chart for now** (the public "About me" chart idea is dropped; it can be revisited later).
- **What it shows:**
  1. Category map: a sunburst or treemap of Genre › Sub-genre › Item, sized by number of facts, with the facts listed on click.
  2. Facts overview: bar chart by topic, and a public versus owner-only split.
  3. Facts table with filters (topic, visibility, category, status) and search.
  4. Growth over time: facts added per week.
  5. Review queue: unknown words waiting, how often each was seen, and what was auto-ignored.
  6. Later, once visitors use the bot: most-asked topics and the questions answered with "I don't have that information", so the owner knows what to teach next.
  7. Gaps view: topics with few facts.
- **Safety:** it needs the admin key, so it must only ever run locally. Keeping the dashboard read-only is enforced in code; a stricter option is a separate read-only database role for it.

## Later (after Milestone 2)

- **Move the Discord bot to the owner's spare old laptop (owner, 2026-12-06; replaces the Raspberry Pi 400 plan of
  2026-12-01, the Pi is not being bought).** Windows 10 / 11, 8 GB RAM, old. The site stays on Streamlit; only the
  bot moves, so the main PC can be shut down or taken out. 8 GB is plenty: the bot uses about 100-200 MB.
  **Roles (owner's choice):** the main PC stays where the work happens (Claude Code, edits, tests, commit and
  push). The old laptop only **runs** the bot and keeps a copy of the code from GitHub by **pulling** it; it never
  edits or pushes, so the two copies can't clash. GitHub is the backup of the code; Supabase already holds the data.
  **Never on GitHub** (the repository is public and its history keeps everything): `.env`, `config.py`, the raw and
  test videos (`_raw/`, `loop-test.*`), anything private. Back those up by hand (USB stick or private Google Drive),
  not by git. An old disk can fail, so the laptop is never the only copy of anything.
  **When (owner, 2026-12-06):** the laptop needs fixing first, so the move itself is the very last step. Until
  then Claude builds the parts that need no laptop on the main PC (the "never both at once" check of step 6 and
  `update_bot.bat` of step 7), tested here, so the move is only steps 1-6 by hand.
  **Built 2026-12-06 (step 6's check and step 7's file):** every heartbeat stores the computer's name in
  `bot_status.host` (sql/27; `BOT_HOST_NAME` in `.env` may name it, e.g. "bot laptop", else Windows' computer
  name); a start (start_bot.bat, the background copy) refuses while another computer was seen in the last 60 s
  (`status_store.running_elsewhere`, `launcher.running_elsewhere_message`) and says to Quit there first. Without
  sql/27, or when the database can't be read, it starts as before. `update_bot.bat`: stops if files were changed
  on that computer, `git pull --ff-only`, `pip install -r requirements.txt`, starts the bot, or says to press
  Restart if it is running. Tests: `tests/test_bot_host.py`. **Owner:** run `sql/27_bot_host.sql` in Supabase,
  then restart the bot (bot panel > Restart), whenever convenient.
  Because it is Windows, everything works as today: `start_bot.bat`, sleep and shutdown notices, Restart, Quit,
  `/bot start`. Steps (Claude guides the owner one at a time, with screenshots):
  1. **Prepare the laptop:** Windows updates; Settings > Power: never sleep while plugged in, closing the lid does
     nothing; plugged in all the time (look at the battery: a swollen battery must come out; use the maker's
     charge limit if it has one); Wi-Fi or a cable to the router. Remove programs it doesn't need (faster start).
  2. **Install:** Python (the same version as the main PC, 3.15; check that `requirements.txt` installs) and Git for
     Windows. Cloning and pulling a public repository needs no GitHub login.
  3. **Get the code:** `git clone https://github.com/chobukiri/Digital-Twin-Bot` and use the `main` branch (the
     tested one); `pip install -r requirements.txt`; `python -m pytest` must pass there too.
  4. **`.env` by USB stick** (never GitHub, chat or email); delete it from the stick afterwards.
  5. **Start by itself:** Task Scheduler, "At log on" runs `start_bot.bat`, and Windows signs in by itself after a
     restart (so a Windows Update restart brings the bot back). Check that the clock-jump check does not turn the bot
     off after a restart or a long sleep.
  6. **Move:** Quit on the main PC first, then start on the laptop; check `/bot status`, a visitor question, the
     cards, Restart, and pulling the power plug (it should come back). **Never both at once:** the single-instance lock
     (`launcher.py`, a local port) only works per computer, so add a check: refuse to start while another copy was
     seen online in the last minute (status in Supabase), and say where it runs.
  7. **Updates:** on the main PC "commit and push" (and merge to main); on the laptop `git pull`, then Restart in
     Discord. Claude can add `update_bot.bat` (pull + restart in one double-click).
  8. **Words:** the notices, the panel, `/bot` and the Discord guide say "the PC"; still true (a laptop is a PC),
     maybe name it ("the bot laptop") so the owner knows which one.
  9. The owner dashboard (`start_dashboard.bat`) can run on either computer; it needs `.env` (admin key), so only
     where `.env` is.
  10. **Automatic standby (owner asked 2026-12-10; not built, after steps 1-6 work by hand).** Today either
     computer can run the bot, one at a time (a start beside a running copy is refused). The wish: both run the
     program; the one that is not in charge waits quietly and takes over by itself when the other goes away, so
     the bot is never moved by hand. Rough design to confirm with the owner first:
     - **One in charge, chosen in Supabase:** a "leader" row (who, until when) in `bot_status`, renewed by the
       heartbeat; taking over is one atomic SQL update ("only if the lease ran out"), so two copies can never both
       win. Only the leader logs in to Discord; the standby copy keeps no Discord connection (one bot token, one
       login), checks the lease every ~15 s and logs in once it has run out (~60 s without a heartbeat).
     - **Main PC first:** when the main PC's copy starts or wakes while the laptop leads, it asks for a hand-back;
       the laptop finishes what it is doing, logs out and goes back to standby (no fight, no double answers).
     - **Changes:** the "refuse beside another computer" check (`status_store.running_elsewhere`) becomes "wait in
       standby"; the sleep / shutdown notices say which computer took over; `/bot status` and the panel name the
       one in charge; Quit on one computer must not stop the other (a separate "Quit both" if wanted).
     - **Edge cases to test on the real two computers:** both start at once, the Wi-Fi drops on the leader (it must
       stop answering once its lease is gone, before the other takes over), the PC sleeps mid-answer, a Windows
       Update restart, the clock-jump check, `update_bot.bat` on the standby copy.
     - Needs a new `sql/` file (run by the owner) and tests with two fake copies sharing one fake database.
  Earlier options: Raspberry Pi 400 (dropped 2026-12-06), Pi 5, a rented server (RM20-25 a month).

- Backup and export (`!export`)
- Fact history (`!history <id>`)
- "Last verified" dates on time-sensitive facts, with a periodic "Is this still true?" prompt
- Conflict check when a new fact contradicts an existing one
- Always-on hosting for the bot
