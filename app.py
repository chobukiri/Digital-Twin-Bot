# app.py
import os
import time

os.environ["TWIN_PUBLIC_SITE"] = "1"  # must come before `database` is imported: no service key here (P3)

import host_secrets  # noqa: E402
host_secrets.load()  # on the host: the allowed st.secrets into the environment, before `database` reads it

import streamlit as st  # noqa: E402
from database import supabase  # noqa: E402
import design  # noqa: E402
import ai_service  # noqa: E402
import limits_store  # noqa: E402
import live_chat  # noqa: E402
import visitor_id  # noqa: E402
import twin_memory  # noqa: E402  (only TWIN_PHASES, to hide persona rows from the stat row)

# 1. Page Config (Must remain at the very top)
st.set_page_config(
    page_title="Gui Shi Jun | Digital Twin",
    page_icon="🔮",
    layout="wide",
    initial_sidebar_state="collapsed",
)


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


# Chip label -> the question it asks. Phrased as full questions so they reach the right facts.
QUICK_PROMPTS = {
    "GitHub projects": "What projects has Gui built?",
    "AR iOS car app": "What is the AR iOS automotive app?",
    "FPS-Mutation": "What is FPS-Mutation?",
    "Apr 2027 internship": "When is Gui available for an internship?",
}


def _queue_quick_prompt() -> None:
    selected = st.session_state.get("floating_quick_q")
    if selected:
        st.session_state.pending_twin_query = QUICK_PROMPTS.get(selected, selected)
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

# 3. Main Interactive Tabs. The Code Vault and Command Analytics tabs were removed for M2.5:
# analytics_log is private (sql/18) and the vault had only test rows.
tab_stack, tab_lab = st.tabs([
    "🛠️ Hardware & Stack",
    "🎮 Interactive Lab",
])

# --- HARDWARE & STACK ---
with tab_stack:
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

# --- INTERACTIVE PROJECTS & MINI-GAME ---
with tab_lab:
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

# 4. Bottom-Right Floating Circle Bot: answers only from Gui's public facts (twin_core)
if "twin_messages" not in st.session_state:
    st.session_state.twin_messages = [{"role": "assistant", "content": ai_service.GREETING}]
if "pending_twin_query" not in st.session_state:
    st.session_state.pending_twin_query = None
# The chat limits count per BROWSER (an id kept in localStorage), so reloading doesn't reset them.
st.session_state.visitor_id = visitor_id.current()


def _refresh_usage() -> None:
    st.session_state.chat_usage_info = limits_store.status(st.session_state.visitor_id)


def _request_more() -> None:
    result = limits_store.request_more(st.session_state.visitor_id)
    _refresh_usage()
    st.session_state.request_more_result = result


CALL_TOASTS = {  # what a visitor is told when "Chat with Gui" doesn't send a request (sql/19)
    "wait": ("You asked a moment ago. Please try again in a few minutes.", ":material/schedule:"),
    "offline": ("Gui just went away. The assistant can still help.", ":material/info:"),
    "limit": ("You've used today's requests to chat with Gui. The assistant can still help.", ":material/info:"),
    "unavailable": ("Couldn't reach Gui right now. The assistant can still help.", ":material/error:"),
}


def _call_gui() -> None:
    """The "Chat with Gui" button: Gui gets a notification and answers Accept or Not now."""
    result = live_chat.call_gui(st.session_state.visitor_id)
    st.session_state.call_result = result
    if result in ("sent", "pending"):
        st.session_state.call_sent_at = time.time()
        st.session_state.call_declined = False
        st.session_state.last_chat_at = time.time()  # from now on, check for Gui's answer


def _call_box() -> None:
    """Tells visitors they can chat with Gui while Gui is online, and shows how the request is going."""
    result = st.session_state.pop("call_result", None)
    if result == "sent":
        st.toast("Gui has been notified.", icon=":material/notifications_active:")
    elif result in CALL_TOASTS:
        st.toast(CALL_TOASTS[result][0], icon=CALL_TOASTS[result][1])
    if st.session_state.get("gui_here"):
        return  # the chat itself is the answer
    if time.time() - st.session_state.get("call_sent_at", 0) < live_chat.CALL_WAIT_SEC:
        st.caption("🙏 Gui can't chat right now, but the assistant is here to help. You can ask again in a few minutes."
                   if st.session_state.get("call_declined")
                   else "📞 Gui has been notified and will answer here if available. Please stay on this page.")
        return
    usage = st.session_state.get("chat_usage_info")
    if usage is not None and usage.owner_online:
        st.info("🟢 **Gui is online right now.** Want to talk to Gui directly? "
                "Press the button and Gui gets a notification.", icon=":material/chat:")
        st.button("Chat with Gui", key="call_gui_btn", type="primary", icon=":material/call:", on_click=_call_gui)


# Also when the id changes: on a fresh load the first run has only the per-session fallback id, and
# the browser's kept id arrives a moment later. Without this the box showed "20 of 20" after a reload
# although the browser's real count was lower (found on the live site, M2.5).
if st.session_state.get("chat_usage_for") != st.session_state.visitor_id:
    _refresh_usage()
    st.session_state.chat_usage_for = st.session_state.visitor_id

LIVE_POLL_FOR_SEC = 30 * 60  # check for Gui's replies only while the visitor chatted recently


def _poll_gui_replies() -> None:
    """Gui's replies and joined/left notes from #twin-live (sql/14), added to this chat."""
    last_sent = st.session_state.get("last_chat_at")
    if not last_sent or time.time() - last_sent > LIVE_POLL_FOR_SEC:
        return
    got = live_chat.updates(st.session_state.visitor_id, st.session_state.get("live_after", 0))
    if got is None:
        return
    st.session_state.gui_here = got.taken_over
    for line in got.lines:
        if line["text"] == live_chat.CALL_DECLINED_TEXT:
            st.session_state.call_declined = True
        role = "gui" if line["role"] == "owner" else "note"
        st.session_state.twin_messages.append({"role": role, "content": line["text"]})
        st.session_state.live_after = max(st.session_state.get("live_after", 0), line["id"])


@st.fragment(run_every="5s")
def _chat_history() -> None:
    """The conversation. Reruns by itself every 5 seconds, so Gui's replies appear without a reload."""
    _poll_gui_replies()
    if st.session_state.get("gui_here"):
        st.caption("🙋 Gui is chatting with you now.")
    _call_box()
    with st.container(height=320, border=False):
        for msg in st.session_state.twin_messages[-20:]:
            if msg["role"] == "note":
                st.caption(msg["content"])
            elif msg["role"] == "gui":
                with st.chat_message("Gui", avatar=":material/person:"):
                    st.markdown(msg["content"])
            else:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

with st.popover("🤖"):
    st.markdown("### Digital Twin")
    has_key = bool(ai_service.get_gemini_api_key())
    if ai_service.site_owner_mode():  # .env hints are for the owner only (audit P7)
        status_text = "🟢 Gemini key loaded" if has_key else "🟡 No GEMINI_API_KEY in .env"
    else:
        status_text = "🟢 Online" if has_key else "🟡 Offline mode"
    st.caption(status_text)
    usage = st.session_state.get("chat_usage_info")
    if usage is not None and usage.mode in limits_store.MODE_BANNERS:
        st.info(limits_store.MODE_BANNERS[usage.mode], icon=":material/info:")
    if usage is not None:
        st.caption("🟢 Gui is online now, so requests are usually answered quickly." if usage.owner_online
                   else "⚪ Gui is away right now; requests are answered later.")

    _chat_history()

    with st.form(key="floating_twin_form", clear_on_submit=True):
        typed_q = st.text_input(
            "Ask a question",
            placeholder="Message Digital Twin (press Enter)...",
            label_visibility="collapsed",
            max_chars=ai_service.MAX_QUESTION_CHARS,
        )
        submitted = st.form_submit_button("Send", type="primary", width="stretch")

    if submitted and typed_q and typed_q.strip():
        st.session_state.pending_twin_query = typed_q.strip()

    if usage is not None:
        st.caption(limits_store.left_text(usage))
        if usage.request == "pending":
            st.caption("🙋 Your request for more messages has been sent to Gui.")
        elif usage.request == "denied":
            st.caption("Gui can't allow more messages today. Please come back tomorrow.")
        elif usage.left is not None and usage.status != "monthly_budget" and usage.mode == "normal":
            st.button("Request more messages", key="request_more_btn", type="tertiary",
                      icon=":material/add_comment:", on_click=_request_more)
    sent = st.session_state.pop("request_more_result", None)
    if sent == "pending":
        st.toast("Request sent to Gui.", icon=":material/send:")
    elif sent in ("none", "unavailable"):
        st.toast("Couldn't send a request right now. Please try again later.", icon=":material/error:")
    st.caption("Gui can read the questions asked here, to improve the answers.")

    st.pills(
        "Quick prompts",
        list(QUICK_PROMPTS),
        key="floating_quick_q",
        on_change=_queue_quick_prompt,
    )

    if len(st.session_state.twin_messages) > 1:
        if st.button("Clear Chat", key="clear_floating_chat"):
            st.session_state.twin_messages = st.session_state.twin_messages[:1]
            st.rerun()

    query = st.session_state.pop("pending_twin_query", None)
    if query:
        st.session_state.twin_messages.append({"role": "user", "content": query})
        st.session_state.last_chat_at = time.time()

        with st.spinner("Thinking..."):
            reply = ai_service.generate_twin_reply(query, st.session_state.visitor_id)

        st.session_state.twin_messages.append({"role": "assistant", "content": reply})
        _refresh_usage()
        st.rerun()

# 5. Extra Bottom Scroll Runway
design.render_bottom_space()
