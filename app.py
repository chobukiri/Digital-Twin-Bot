# app.py
import os

os.environ["TWIN_PUBLIC_SITE"] = "1"  # must come before `database` is imported: no service key here (P3)

import pandas as pd  # noqa: E402
import streamlit as st  # noqa: E402
from database import supabase  # noqa: E402
import design  # noqa: E402
import ai_service  # noqa: E402
import twin_memory  # noqa: E402

# 1. Page Config (Must remain at the very top)
st.set_page_config(
    page_title="Gui Shi Jun | Digital Twin",
    page_icon="🔮",
    layout="wide",
    initial_sidebar_state="collapsed",
)


@st.cache_data(ttl=30, show_spinner=False)
def load_code_vault(limit: int = 5) -> tuple[list[dict], str | None]:
    if supabase is None:
        return [], "Supabase is not configured."
    try:
        response = (
            supabase.table("code_vault")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return response.data or [], None
    except Exception as exc:
        return [], f"Could not load code vault ({type(exc).__name__})."


@st.cache_data(ttl=30, show_spinner=False)
def load_analytics_log(limit: int = 50) -> tuple[list[dict], str | None]:
    if supabase is None:
        return [], "Supabase is not configured."
    try:
        response = (
            supabase.table("analytics_log")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return response.data or [], None
    except Exception as exc:
        return [], f"Could not load analytics ({type(exc).__name__})."


CORE_LANGUAGES = ["C#", "C++", "Python", "Swift", "Dart", "SQL"]

PROJECTS = [
    {
        "name": "AR Automotive Customizer (iOS & Unity)",
        "domain": "AR & Spatial",
        "stack": "Swift, SwiftUI, ARKit, RealityKit, Blender USDZ / Unity",
        "summary": (
            "Interactive car customization app with real-time part swaps, live budget "
            "calculation, and technical glossaries, with cross-platform Unity porting in progress."
        ),
        "repo": "https://github.com/chobukiri/AR-iOS-Automotive-Application",
    },
    {
        "name": "Escape From Mutation (FPS-Mutation)",
        "domain": "Game Dev & VR",
        "stack": "Unreal Engine 5, Blueprints, Combat & Boss Mechanics",
        "summary": (
            "Three-level third-person shooter lab-escape game with gun and knife combat, built with a five-person team."
        ),
        "repo": "https://github.com/chobukiri/FPS-Mutation",
    },
    {
        "name": "Expenses Tracker Mobile App",
        "domain": "Mobile & Full-Stack",
        "stack": "Flutter, Dart, SQLite (sqflite), flutter_map / OpenStreetMap",
        "summary": (
            "Cross-platform expense tracker with local SQLite persistence, monthly/category "
            "filtering, OpenStreetMap location picking, and audio feedback."
        ),
        "repo": "https://github.com/chobukiri/Expenses-Tracker-",
    },
    {
        "name": "Digital Twin Bot & Telemetry Hub",
        "domain": "Mobile & Full-Stack",
        "stack": "Python, Streamlit, Discord.py, Supabase, Git LFS",
        "summary": (
            "Autonomous portfolio bridge syncing Discord commands, GitHub commits, and "
            "engineering logs into Supabase with live Streamlit views."
        ),
        "repo": "https://github.com/chobukiri/Digital-Twin-Bot",
    },
    {
        "name": "Unity VR Racing Simulation",
        "domain": "Game Dev & VR",
        "stack": "Unity, C#, Logitech G29 Steering Wheel",
        "summary": (
            "Driving simulation integrating physical steering wheel and pedal input with "
            "vehicle handling and responsive camera feedback."
        ),
        "repo": None,
    },
]


@st.cache_data(ttl=600, show_spinner=False)
def load_repo_count() -> int:
    """Live public repo count from GitHub, falling back to projects with repo links."""
    count = ai_service.fetch_public_repo_count()
    if count is not None:
        return count
    return sum(1 for p in PROJECTS if p.get("repo"))


@st.cache_data(ttl=60, show_spinner=False)
def load_latest_phase() -> str | None:
    """Most recent engineering_journal phase (excluding Twin persona rows)."""
    if supabase is None:
        return None
    try:
        response = (
            supabase.table("engineering_journal")
            .select("development_phase")
            .not_.in_("development_phase", list(twin_memory.TWIN_PHASES))
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        if response.data:
            phase = (response.data[0].get("development_phase") or "").strip()
            return phase[:24] or None
    except Exception:
        return None
    return None


def _queue_quick_prompt() -> None:
    selected = st.session_state.get("floating_quick_q")
    if selected:
        st.session_state.pending_twin_query = selected
        st.session_state.floating_quick_q = None


# 2. Inject styles, hero, animated badge strip, stat row
design.apply_styles()
design.render_hero()
design.render_stat_row(
    repo_count=load_repo_count(),
    lang_count=len(CORE_LANGUAGES),
    phase=load_latest_phase() or "—",
)
st.write("")  # small spacer
design.render_scroll_character_script()

# 3. Main Interactive Tabs
tab1, tab2, tab3, tab4 = st.tabs([
    "🚀 Live Code Vault",
    "📊 Command Analytics",
    "🛠️ Hardware & Stack",
    "🎮 Interactive Lab",
])

# --- TAB 1: LIVE CODE VAULT ---
with tab1:
    st.subheader("Latest Autonomous Pushes")

    vault_rows, vault_err = load_code_vault()
    if vault_err:
        st.warning(vault_err, icon=":material/warning:")
    elif vault_rows:
        for item in vault_rows:
            design.render_code_vault_item(item)
    else:
        st.info("Vault is currently empty. Send a command in Discord to populate!")

# --- TAB 2: COMMAND ANALYTICS ---
with tab2:
    st.subheader("Discord Bot Telemetry")

    analytics_rows, analytics_err = load_analytics_log()
    if analytics_err:
        st.warning(analytics_err, icon=":material/warning:")
    elif analytics_rows:
        df = pd.DataFrame(analytics_rows)

        # ── Metric summary cards ────────────────────────────────────────
        total_events = len(df)
        top_cmd = ""
        last_date = ""
        if "event_type" in df.columns:
            top_cmd = df["event_type"].value_counts().idxmax()
        if "created_at" in df.columns:
            last_date = str(df["created_at"].iloc[0])[:10]
        design.render_analytics_summary(total_events, top_cmd, last_date)
        st.write("")

        if "event_type" in df.columns:
            st.bar_chart(
                df["event_type"].value_counts(),
                alt="Discord bot command and visitor chat event counts",
            )

        display_cols = [c for c in ["created_at", "event_type", "topic_tag"] if c in df.columns]
        if display_cols:
            st.caption("Recent Logged Events")
            st.dataframe(
                df[display_cols].head(10),
                width="stretch",
                hide_index=True,
                alt="Recent Discord bot and visitor chat events",
            )
        else:
            st.dataframe(
                df,
                width="stretch",
                hide_index=True,
                alt="Discord bot telemetry log",
            )
    else:
        st.info("Awaiting telemetry data...")

# --- TAB 3: HARDWARE & STACK ---
with tab3:
    col1, col2 = st.columns(2)
    with col1:
        st.markdown("### 💻 Development Stack")
        design.render_stack_card("🎮", "Game Engines", ["Unity 2022.3 LTS", "Unity 6", "Unreal Engine 5"])
        design.render_stack_card("📝", "Languages", CORE_LANGUAGES)
        design.render_stack_card("📦", "Frameworks & SDKs", ["ARKit", "RealityKit", "AR Foundation", "Flutter", "Streamlit", "Supabase"])
    with col2:
        st.markdown("### ⚙️ Command Center Hardware")
        design.render_stack_card("🖥️", "Primary Terminal", ["Custom VS Code IDE (Windows)"])
        design.render_stack_card("📱", "Always-On Interface", ["Repurposed iPhone 8"])
        design.render_stack_card("🔔", "Mobile Alerts", ["Galaxy S26 Ultra", "iPad Mini 7"])
        design.render_stack_card("🕹️", "VR & Testing Rig", ["Meta Quest", "Logitech G29 Wheel"])

# --- TAB 4: INTERACTIVE PROJECTS & MINI-GAME ---
with tab4:
    st.subheader("Interactive Project & Architecture Explorer")

    selected_domain = st.selectbox(
        "Filter by specialization",
        ["All", "AR & Spatial", "Game Dev & VR", "Mobile & Full-Stack"],
    )

    filtered = [p for p in PROJECTS if selected_domain == "All" or p["domain"] == selected_domain]
    for proj in filtered:
        design.render_project_card(proj)

    st.divider()
    st.subheader("Mini-Game: Quick Stack Match")

    challenges = [
        ("Real-time iOS 3D USDZ rendering & AR plane tracking", "RealityKit & ARKit"),
        ("Local relational mobile storage with SQLite in Dart", "sqflite"),
        ("Cloud tables for code_vault, analytics_log & journal", "Supabase"),
        ("Steering wheel & pedal input in a driving build", "Logitech G29"),
    ]
    options = [ans for _, ans in challenges]

    if "game_idx" not in st.session_state:
        st.session_state.game_idx = 0
        st.session_state.game_round = 0
        st.session_state.score = 0
        st.session_state.streak = 0
        st.session_state.feedback = ""

    prompt, correct_ans = challenges[st.session_state.game_idx]
    m1, m2, m3 = st.columns(3)
    m1.metric("Score", st.session_state.score)
    m2.metric("Streak", st.session_state.streak)
    m3.metric("Round", f"{st.session_state.game_idx + 1} / {len(challenges)}")

    st.info(f"**Match this requirement:** {prompt}")
    choice = st.radio(
        "Select the matching tool/tech:",
        options,
        key=f"stack_choice_{st.session_state.game_round}",
    )

    b1, b2 = st.columns([1, 1])
    with b1:
        if st.button("Submit Answer", type="primary"):
            if choice == correct_ans:
                st.session_state.score += 10
                st.session_state.streak += 1
                st.session_state.feedback = f"✅ Correct! `{correct_ans}` fits that requirement."
            else:
                st.session_state.streak = 0
                st.session_state.feedback = f"❌ Not quite — expected `{correct_ans}`."
            st.session_state.game_idx = (st.session_state.game_idx + 1) % len(challenges)
            st.session_state.game_round += 1
            st.rerun()
    with b2:
        if st.button("Reset Game"):
            st.session_state.game_idx = 0
            st.session_state.game_round += 1
            st.session_state.score = 0
            st.session_state.streak = 0
            st.session_state.feedback = ""
            st.rerun()

    if st.session_state.feedback:
        st.write(st.session_state.feedback)

# 4. Bottom-Right Floating Circle Bot (Gemini-Style Chat + Style Learning)
if "twin_messages" not in st.session_state:
    st.session_state.twin_messages = [
        {
            "role": "assistant",
            "content": "Hey! Chat with me like Gemini, or ask about Gui's projects & GitHub anytime.",
        }
    ]
if "gemini_model_cache" not in st.session_state:
    st.session_state.gemini_model_cache = {}
if "pending_twin_query" not in st.session_state:
    st.session_state.pending_twin_query = None

with st.popover("🤖"):
    st.markdown("### Digital Twin")
    has_key = bool(ai_service.get_gemini_api_key())
    active_model = st.session_state.gemini_model_cache.get("model")
    if ai_service.site_owner_mode():  # model names and .env hints are for the owner only (audit P7)
        status_text = (
            f"🟢 Gemini Live ({active_model})" if active_model
            else ("🟢 Gemini Ready" if has_key else "🟡 Offline Synthesis (no .env key)")
        )
    else:
        status_text = "🟢 Online" if has_key else "🟡 Offline mode"
    st.caption(status_text)

    chat_box = st.container(height=320, border=False)
    with chat_box:
        for msg in st.session_state.twin_messages[-20:]:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

    with st.form(key="floating_twin_form", clear_on_submit=True):
        typed_q = st.text_input(
            "Ask a question",
            placeholder="Message Digital Twin (press Enter)...",
            label_visibility="collapsed",
        )
        submitted = st.form_submit_button("Send", type="primary", width="stretch")

    if submitted and typed_q and typed_q.strip():
        st.session_state.pending_twin_query = typed_q.strip()

    st.pills(
        "Quick prompts",
        ["4 GitHub repos", "AR iOS car app", "FPS-Mutation", "Apr 2027 internship"],
        key="floating_quick_q",
        on_change=_queue_quick_prompt,
    )

    # Learning and teaching change what every later visitor is told, so they exist only for the
    # owner (SITE_OWNER_MODE=1 in .env). Visitors never see them and their chat is never learned.
    owner_mode = ai_service.site_owner_mode()
    learn_mode = False
    with st.container(horizontal=True, vertical_alignment="center"):
        if owner_mode:
            learn_mode = st.toggle(
                "Learn my style",
                value=False,
                key="twin_learn_mode",
                help="Owner only: learns your phrasing and preferences while you chat.",
            )
        if len(st.session_state.twin_messages) > 1:
            if st.button("Clear Chat", key="clear_floating_chat"):
                st.session_state.twin_messages = st.session_state.twin_messages[:1]
                st.rerun()

    if owner_mode:
        with st.expander("🧠 Teach how I reply"):
            mem = twin_memory.load_memory()
            st.caption(
                f"Learned: {len(mem['style_traits'])} style traits · "
                f"{len(mem['reply_examples'])} reply examples · "
                f"{len(mem['learned_facts'])} notes"
            )
            with st.form(key="teach_style_form", clear_on_submit=True):
                sample_prompt = st.text_input(
                    "If someone says (optional for style rule)",
                    placeholder="e.g. How do you handle tight deadlines?",
                )
                sample_reply = st.text_input(
                    "How I reply / style rule",
                    placeholder="e.g. I break it down fast and ship a working build first.",
                )
                teach_submitted = st.form_submit_button("Save Style / Example", width="stretch")
            if teach_submitted and sample_reply.strip():
                if sample_prompt.strip():
                    twin_memory.add_reply_example(sample_prompt, sample_reply, sync_supabase=True)
                else:
                    twin_memory.add_style_trait(sample_reply, sync_supabase=True)
                st.toast("Saved to Digital Twin memory!", icon=":material/check:")
                st.rerun()

            if mem["style_traits"] or mem["reply_examples"] or mem["learned_facts"]:
                for t in mem["style_traits"][-3:]:
                    st.caption(f"• Style: {t}")
                for ex in mem["reply_examples"][-2:]:
                    st.caption(f"• \"{ex.get('prompt', '')}\" → \"{ex.get('reply', '')}\"")
                for f in mem["learned_facts"][-2:]:
                    st.caption(f"• Note: {f}")
                if st.button("Reset Local Learned Style", key="reset_twin_memory"):
                    twin_memory.clear_local_memory()
                    st.rerun()

    query = st.session_state.pop("pending_twin_query", None)
    if query:
        st.session_state.twin_messages.append({"role": "user", "content": query})
        ai_service.log_visitor_question(query)

        with st.spinner("Thinking..."):
            reply, _ = ai_service.generate_twin_reply(
                query,
                chat_history=st.session_state.twin_messages[:-1],
                model_cache=st.session_state.gemini_model_cache,
                learn_from_user=learn_mode,
            )

        st.session_state.twin_messages.append({"role": "assistant", "content": reply})
        st.rerun()

# 5. Extra Bottom Scroll Runway
design.render_bottom_space()
