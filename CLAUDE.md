# Digital Twin Bot & Portfolio — Project Context

> **Current work:** the plan lives in [PLAN.md](PLAN.md); read "Next steps" and "Milestone 3" before changing anything. Milestones 1 and 2 are done and the site is live at https://jun-portfolio.streamlit.app/ (deploys from `twin-console` on push). **Milestone 3:** M3.1-M3.6 are live (owner content still open); the cleanup, the owner dashboard (`start_dashboard.bat`), the site redesign, the hero aquarium, three resume cards, the fixed top bar with Share, and the chat's status dot are done and live (2026-12-02). Also live (2026-12-02): the three CVs, resume downloads in the chat, the new hero text, and **Feedback** in the chat (sql/26). Also live (2026-12-03): CV facts in the bot (`!cv`), fish food in the aquarium, and the best resume for a job after **A good fit?**. Also done (2026-12-03): fish eat food on the sand, accented words (résumé), Feedback in the weekly report and the dashboard, a Delete button for old finished feedback / job scopes, the hero's lone "I", the Blender CV card, updated AR / VR CV. **Live 2026-12-06: Milestone 4 part A without videos** (Projects as 3 big rows with a self-typing bot chat box, "More projects" cards that open a wide panel, no filter bar), the aquarium's bubbles no longer jamming, ffmpeg (`imageio-ffmpeg`), and the bot-laptop prep (sql/27 run, `update_bot.bat`). **Next session: PLAN.md "Next steps" top: the owner's raw test videos -> silent test loops (local only, never pushed); then part B, the desk monitor (YouTube unlisted, own controls).** Later: run the bot on the owner's old Windows laptop (PLAN.md "Later"; it only pulls from GitHub, the main PC stays where work happens; the Pi 400 plan was dropped 2026-12-06). Tests: `python -m pytest` (no network) and `npx --yes deno@2 test tests/deno/` (the Supabase edge function); live: `python tools/run_question_list.py`. SQL files in `sql/` are run by the owner in Supabase; the edge function is deployed by pasting the one-file build `supabase/dashboard/power-switch.ts` (`python tools/build_power_switch.py`), after the SQL. Never paste or screenshot `.env`. Work happens on branch `twin-console`; commit or push only when the owner asks.

## Owner & Goal
- **Developer:** Gui Shi Jun (Malaysia; final-semester digital media and interactive development student)
- **Primary Objective:** Build and refine an interactive **Digital Twin** portfolio hub and AI assistant for **internship applications for a start in April 2027** (12 weeks or longer; confirmed by the owner on 2026-11-29), while establishing a foundation for future interactive/mini-game sections.
- **Active Environment:** Developing in **Claude Code** (moved from Google Antigravity), running Streamlit locally (`app.py`) with secrets stored in `.env` / `config.py` (ignored via `.gitignore`).

## Visual & UX Direction
- **Color Palette:** Warm cream / off-white (`#F6F5F1`) transitioning into a muted, low-saturation lavender-to-pink gradient (`#EAE2F8` → `#F6DFE9`).
- **Layout Pattern (owner, 2026-12-02):** one open page that uses the whole width (column up to 1,240 px), no white board and no tabs. A soft lavender-pink wash behind the top only, over `#FBFAF8`. A menu bar that stays at the top while scrolling (clear at the top, frosted once scrolled; name, Projects · Skills · Resume · Mini-game, Share (copies the link, "Link copied" note), GitHub), a centred hero with a large plain name, the bubble panel, a strip of four numbers, then sections with a small purple label and a big plain heading (projects as one wide card each, skills as lists between hairlines, a Resume section with the CV download, the mini-game marked "In progress"), and a grey full-width footer with columns. Calm styling: no glow or emojis in headings, and no gradient text except the hero's subtitle (a purple-pink gradient sliding through it, owner's wish 2026-12-02); dark charcoal type `#18181B` / `#52525B`; accent `#6D4AFF` / `#4F35C7`.
- **Bot & Motion Goals:**
  - Floating circular bot trigger in the bottom-right corner that stays visible while scrolling.
  - Scroll-reactive CSS variables (`--scroll-progress`, `--scroll-bob`) to support a future scroll-following interactive character/companion.
  - Future planned section/mode: mini-car interactive playground (inspired by 3D driving/track/bowling sandbox portfolios), scoped after core portfolio and visitor chat stability.

## Core Projects & Repositories (`github.com/chobukiri`)
1. **`Digital-Twin-Bot`**: Python Discord bot (`main_bot.py`), Streamlit frontend (`app.py`, `design.py`, `ai_service.py`), and Supabase integration syncing commits, engineering notes, and telemetry.
2. **`AR-iOS-Automotive-Application`**: iOS AR automotive customization app built with Swift, SwiftUI, ARKit, and RealityKit using Blender USDZ assets, live customization/budget logic, and ongoing Unity cross-platform exploration.
3. **`FPS-Mutation`**: Three-level Unreal Engine 5 laboratory-escape single-player third-person shooter built with a five-person team, combining ranged/melee combat, parry/dodge mechanics, and boss encounters.
4. **`Expenses-Tracker-`**: Flutter/Dart mobile expense tracker backed by local SQLite (`sqflite` + `path`), OpenStreetMap (`flutter_map` + `latlong2`) location selection, category/monthly filtering, and audio cues.
5. **Additional Builds & Rig:** Unity 2022.3 LTS / Unity 6 and Unreal Engine 5 workflows; driving/VR simulation work with a Logitech G29 steering wheel and Meta Quest; hardware setup spanning Windows PC, macOS, Galaxy S26 Ultra, iPad Mini 7, and repurposed iPhone 8.

## Data & Backend Architecture
- **Supabase Tables:**
  - `facts`: what the assistant may say (public or owner only); `proposals`: cards waiting for the owner's decision.
  - `chat_usage`, `chat_messages`, `visitors`, `visitor_questions`, `job_offers`: the website chat (see `sql/`).
  - `code_vault`, `analytics_log`, `engineering_journal`: old tables, nothing writes or shows them any more (2026-12-01).
- **Tracking Sheet:** *Digital Twin Development Log* (tracks phases, task descriptions, completion status, and overall progress).

## Current State & Immediate Priorities
See PLAN.md ("Next steps", "Milestone 3"). In short: finish the few live checks and small fixes, portfolio content (screenshots, the owner's part in each project, CV), then learning from GitHub, the weekly report and the freshness checks (one part per chat). The bot may learn and propose; only the owner approves.
