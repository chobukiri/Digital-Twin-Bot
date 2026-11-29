# Digital Twin Bot & Portfolio — Project Context

> **Current work:** the private Discord console plan lives in [PLAN.md](PLAN.md). Read it before changing the bot. Status: Milestone 1 (steps 1–7) is done, plus the bot panel / power controls and the audit fixes (sessions 1–4 and a polish round; see the Status table in PLAN.md). Tests: `python -m pytest` (no network). Step 7: `python -m pytest` includes the question list and leak test; `python tools/run_question_list.py` runs the questions live. Milestone 2: M2.1 (site chat from public facts), M2.2 (visitor text untrusted) and M2.3 (question forwarding), M2.4 (usage limits), the visitor desk, the live chat view (#twin-live, takeover) and site modes (warnings, low/off, /bot site) done; next: owner setup (sql/15, redeploy the one-file function, register /bot site), then M2.5 (deploy). Edge function tests: `npx --yes deno@2 test tests/deno/`. Never paste or screenshot `.env`. Work happens on branch `twin-console`.

## Owner & Goal
- **Developer:** Gui Shi Jun (Malaysia; final-semester digital media and interactive development student)
- **Primary Objective:** Build and refine an interactive **Digital Twin** portfolio hub and AI assistant for **internship applications for a start in April 2027** (12 weeks or longer; confirmed by the owner on 2026-11-29), while establishing a foundation for future interactive/mini-game sections.
- **Active Environment:** Developing in **Claude Code** (moved from Google Antigravity), running Streamlit locally (`app.py`) with secrets stored in `.env` / `config.py` (ignored via `.gitignore`).

## Visual & UX Direction
- **Color Palette:** Warm cream / off-white (`#F6F5F1`) transitioning into a muted, low-saturation lavender-to-pink gradient (`#EAE2F8` → `#F6DFE9`).
- **Layout Pattern:** Fixed viewport gradient backdrop (`background-attachment: fixed`) with a **floating white interactive board** (`.block-container` with rounded corners, soft elevation shadow, extra bottom scroll runway, and high-contrast dark charcoal typography `#18181B` / `#27272A`) scrolling over the background.
- **Bot & Motion Goals:**
  - Floating circular bot trigger in the bottom-right corner that stays visible while scrolling.
  - Scroll-reactive CSS variables (`--scroll-progress`, `--scroll-bob`) to support a future scroll-following interactive character/companion.
  - Future planned section/mode: mini-car interactive playground (inspired by 3D driving/track/bowling sandbox portfolios), scoped after core portfolio and visitor chat stability.

## Core Projects & Repositories (`github.com/chobukiri`)
1. **`Digital-Twin-Bot`**: Python Discord bot (`main_bot.py`), Streamlit frontend (`app.py`, `design.py`, `ai_service.py`), and Supabase integration syncing commits, engineering notes, and telemetry.
2. **`AR-iOS-Automotive-Application`**: iOS AR automotive customization app built with Swift, SwiftUI, ARKit, and RealityKit using Blender USDZ assets, live customization/budget logic, and ongoing Unity cross-platform exploration.
3. **`FPS-Mutation`**: Three-level Unreal Engine 5 laboratory-escape shooter built with a five-person team, combining ranged/melee FPS combat, parry/dodge mechanics, and boss encounters.
4. **`Expenses-Tracker-`**: Flutter/Dart mobile expense tracker backed by local SQLite (`sqflite` + `path`), OpenStreetMap (`flutter_map` + `latlong2`) location selection, category/monthly filtering, and audio cues.
5. **Additional Builds & Rig:** Unity 2022.3 LTS / Unity 6 and Unreal Engine 5 workflows; driving/VR simulation work with a Logitech G29 steering wheel and Meta Quest; hardware setup spanning Windows PC, macOS, Galaxy S26 Ultra, iPad Mini 7, and repurposed iPhone 8.

## Data & Backend Architecture
- **Supabase Tables:**
  - `code_vault`: Code snippets, summaries, language tags, and GitHub commit/link updates.
  - `analytics_log`: Command telemetry and visitor interaction events.
  - `engineering_journal`: Development phases, core concepts, and key learnings.
- **Tracking Sheet:** *Digital Twin Development Log* (tracks phases, task descriptions, completion status, and overall progress).

## Current State & Immediate Priorities
1. **Bot & Chat Reliability (`ai_service.py` + `app.py` + `design.py`):**
   - Ensure `GEMINI_API_KEY` loads reliably from `.env` via `python-dotenv` with working Gemini model selection and clean fallback handling.
   - Support Enter-to-send submission, a visible loading indicator while generating replies, and a clean circular bottom-right bot trigger without layout artifacts.
2. **Polish & Data Sync (Next Steps):**
   - Refine scroll motion and interactive project cards.
   - Sync `Expenses-Tracker-` and recent journal entries into Supabase (`code_vault` and `engineering_journal`) and clean up duplicate vault entries when ready.