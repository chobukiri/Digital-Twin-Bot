# app.py
import math
import re
import os
import time
from dataclasses import replace

os.environ["TWIN_PUBLIC_SITE"] = "1"  # must come before `database` is imported: no service key here (P3)

import host_secrets  # noqa: E402
host_secrets.load()  # on the host: the allowed st.secrets into the environment, before `database` reads it

import streamlit as st  # noqa: E402
import database  # noqa: E402,F401  (loaded here, after TWIN_PUBLIC_SITE: no service key on the site)
import design  # noqa: E402
import ai_service  # noqa: E402
import job_match  # noqa: E402
import job_offers  # noqa: E402
import limits_store  # noqa: E402
import live_chat  # noqa: E402
import portfolio_media  # noqa: E402
import visitor_id  # noqa: E402
import visitor_intro  # noqa: E402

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
        "media": "ar-automotive",  # its folder in assets/projects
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
        "media": "fps-mutation",
        "domain": "Game Dev & VR",
        "stack": "Unreal Engine 5, Blueprints, Combat & Boss Mechanics",
        "summary": (
            "Three-level third-person shooter lab-escape game with gun and knife combat, built with a five-person team."
        ),
        "repo": "https://github.com/chobukiri/FPS-Mutation",
    },
    {
        "name": "Expenses Tracker Mobile App",
        "media": "expenses-tracker",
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
        "media": "digital-twin-bot",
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
        "media": "vr-racing",
        "domain": "Game Dev & VR",
        "stack": "Unity, C#, Logitech G29 Steering Wheel",
        "summary": (
            "Driving simulation integrating physical steering wheel and pedal input with "
            "vehicle handling and responsive camera feedback."
        ),
        "repo": None,
    },
    {
        "name": "The Forest Promise (AR Storybook)",
        "media": "forest-promise",
        "domain": "AR & Spatial",
        "stack": "Unity, AR",
        "summary": (
            "AR storybook made by a team of three. Scan a card and the story plays; an interaction "
            "menu lets you play a mini-game or go to the next page."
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


@st.cache_data(ttl=600, show_spinner=False)
def load_public_email() -> str | None:
    """From the public contact fact: hide that fact and the Email me button goes too."""
    return portfolio_media.public_email()


# Chip label -> the question it asks. Phrased as full questions so they reach the right facts.
QUICK_PROMPTS = {
    "GitHub projects": "What projects has Gui built?",
    "AR iOS car app": "What is the AR iOS automotive app?",
    "FPS-Mutation": "What is FPS-Mutation?",
    "Apr 2027 internship": "When is Gui available for an internship?",
    "LinkedIn": "What is Gui's LinkedIn profile?",
    "JobStreet": "What is Gui's JobStreet profile?",
    "My profiles": "Where can I find Gui's LinkedIn and JobStreet profiles?",
}

# Public profile pages. The bot answers from the matching facts (topic contact); these buttons open them.
PROFILE_LINKS = [
    ("LinkedIn ↗", "https://www.linkedin.com/in/shijun0909"),
    ("JobStreet ↗", "https://my.jobstreet.com/profiles/gui-shijun-gsckr8mz2v"),
]
PROFILE_WORDS = re.compile(r"linkedin|jobstreet|profile", re.IGNORECASE)


def _queue_quick_prompt() -> None:
    selected = st.session_state.get("floating_quick_q")
    if selected:
        st.session_state.pending_twin_query = QUICK_PROMPTS.get(selected, selected)
        st.session_state.floating_quick_q = None


# 2. Inject styles, hero (with the tech bubbles), stat row
design.apply_styles()
design.render_hero(email=load_public_email(), cv=portfolio_media.cv())
design.render_stat_row(repo_count=load_repo_count(), lang_count=len(CORE_LANGUAGES))
st.write("")  # small spacer
design.render_scroll_character_script()

# 3. Main tabs. Projects first: it is what interviewers come for. (The Code Vault and Command
# Analytics tabs were removed for M2.5: analytics_log is private (sql/18) and the vault had only test rows.)
tab_projects, tab_stack, tab_game = st.tabs([
    "🚀 Projects",
    "🛠️ Skills & Stack",
    "🎮 Mini-game",
])

# --- PROJECTS ---
with tab_projects:
    domain = st.segmented_control(
        "Filter by specialization",
        ["All", "AR & Spatial", "Game Dev & VR", "Mobile & Full-Stack"],
        default="All",
        key="project_filter",
        label_visibility="collapsed",
    )
    filtered = [p for p in PROJECTS if domain in (None, "All") or p["domain"] == domain]
    columns = st.columns(2, gap="medium")
    for i, proj in enumerate(filtered):
        with columns[i % 2]:
            design.render_project_card(proj)

# --- SKILLS & STACK ---
with tab_stack:
    col1, col2 = st.columns(2, gap="large")
    with col1:
        st.markdown("### 💻 Development Stack")
        design.render_stack_card("🎮", "Game Engines", ["Unity 2022.3 LTS", "Unity 6", "Unreal Engine 5"])
        design.render_stack_card("📝", "Languages", CORE_LANGUAGES)
        design.render_stack_card("📦", "Frameworks & SDKs", ["ARKit", "RealityKit", "AR Foundation", "Flutter", "Streamlit", "Supabase"])
    with col2:
        st.markdown("### ⚙️ Setup & Hardware")
        design.render_stack_card("🖥️", "Primary Terminal", ["Custom VS Code IDE (Windows)"])
        design.render_stack_card("📱", "Always-On Interface", ["Repurposed iPhone 8"])
        design.render_stack_card("🔔", "Mobile Alerts", ["Galaxy S26 Ultra", "iPad Mini 7"])
        design.render_stack_card("🕹️", "VR & Testing Rig", ["Meta Quest", "Logitech G29 Wheel"])

# --- MINI-GAME ---
with tab_game:
    st.subheader("Quick Stack Match")
    st.caption("Match each requirement to the tool Gui used for it.")

    challenges = [
        ("Real-time iOS 3D USDZ rendering & AR plane tracking", "RealityKit & ARKit"),
        ("Local relational mobile storage with SQLite in Dart", "sqflite"),
        ("A cloud database with row-level security behind a live site", "Supabase"),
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
#
# The popover holds one panel that refreshes itself every 5 seconds (a fragment), top to bottom:
#   * a top bar: quick prompts, "Chat with Gui", request more messages, clear chat;
#   * the chat: a tinted area of its own, the only part that scrolls;
#   * the message box, and one line with the count left.
# A sent message shows at once, then the assistant "types" (dots) until its reply replaces them.
if "twin_messages" not in st.session_state:
    st.session_state.twin_messages = [{"role": "assistant", "content": ai_service.GREETING}]
if "pending_twin_query" not in st.session_state:
    st.session_state.pending_twin_query = None
# The chat limits count per BROWSER (an id kept in localStorage), so reloading doesn't reset them.
st.session_state.visitor_id = visitor_id.current()

LIVE_POLL_FOR_SEC = 30 * 60  # check for Gui's replies only while the visitor chatted recently
STATUS_EVERY_SEC = 30        # how often Gui's online status is looked up while the chat is open
STATUS_IDLE_SEC = 2 * 60
CHAT_HEIGHT = 300            # px; design.py may shrink it on short screens
TYPING_DOTS = '<div class="twin-typing" aria-label="The assistant is typing"><span></span><span></span><span></span></div>'
CALL_TOASTS = {  # what a visitor is told when "Chat with Gui" doesn't send a request (sql/19)
    "wait": ("You asked a moment ago. Please try again in a few minutes.", ":material/schedule:"),
    "offline": ("Gui just went away. The assistant can still help.", ":material/info:"),
    "limit": ("You've used today's requests to chat with Gui. The assistant can still help.", ":material/info:"),
    "unavailable": ("Couldn't reach Gui right now. The assistant can still help.", ":material/error:"),
}


def _refresh_usage() -> None:
    st.session_state.usage_checked_at = time.time()
    st.session_state.chat_usage_info = limits_store.status(st.session_state.visitor_id)


def _refresh_if_old() -> None:
    """While the chat is open, look again by itself, so Gui's status and the Chat with Gui button don't
    need a reload: every 30 seconds, or every 2 minutes once the visitor has been quiet for a while."""
    now = time.time()
    last_active = st.session_state.get("last_chat_at") or st.session_state.setdefault("panel_opened_at", now)
    every = STATUS_EVERY_SEC if now - last_active < LIVE_POLL_FOR_SEC else STATUS_IDLE_SEC
    if now - st.session_state.setdefault("usage_checked_at", now) < every:
        return
    before = st.session_state.get("chat_usage_info")
    _refresh_usage()
    if st.session_state.chat_usage_info is None and before is not None:  # a hiccup: keep the count, but
        st.session_state.chat_usage_info = replace(before, owner_online=False)  # don't go on promising Gui


def _request_more() -> None:
    result = limits_store.request_more(st.session_state.visitor_id)
    _refresh_usage()
    st.session_state.request_more_result = result


def _load_call_status(sync_lines: bool) -> None:
    """Where this browser's "Chat with Gui" request stands (sql/20), so a reload keeps it.

    sync_lines: on a (re)load, skip the notes and replies already sent before it; the reloaded
    page starts a fresh conversation, so they must not reappear under the new messages."""
    status = live_chat.call_status(st.session_state.visitor_id)
    if status is None:
        return
    st.session_state.call_state = status.state
    st.session_state.call_ready_at = time.time() + status.wait_seconds
    st.session_state.calls_left = status.calls_left
    st.session_state.gui_here = status.taken_over
    if sync_lines:
        st.session_state.live_after = status.last_line_id
    if status.taken_over or (status.state == "pending" and status.wait_seconds > 0):
        st.session_state.last_chat_at = time.time()  # keep checking for Gui's answer


# Also when the id changes: on a fresh load the first run has only the per-session fallback id, and
# the browser's kept id arrives a moment later. Without this the box showed "20 of 20" after a reload
# although the browser's real count was lower (found on the live site, M2.5).
if st.session_state.get("chat_usage_for") != st.session_state.visitor_id:
    _refresh_usage()
    _load_call_status(sync_lines=True)
    st.session_state.intro = visitor_intro.me(st.session_state.visitor_id)
    st.session_state.chat_usage_for = st.session_state.visitor_id


def _poll_gui_replies() -> None:
    """Gui's replies and joined/left notes from #twin-live (sql/14), added to this chat."""
    last_sent = st.session_state.get("last_chat_at")
    if not last_sent or time.time() - last_sent > LIVE_POLL_FOR_SEC:
        return
    got = live_chat.updates(st.session_state.visitor_id, st.session_state.get("live_after", 0))
    if got is None:
        return
    st.session_state.gui_here = got.taken_over
    if got.taken_over and st.session_state.get("call_state") == "pending":
        st.session_state.call_state = "accepted"
    for line in got.lines:
        st.session_state.live_after = max(st.session_state.get("live_after", 0), line["id"])
        if line["text"] in live_chat.CALL_LINES:  # the request's own status line shows these
            if line["text"] == live_chat.CALL_DECLINED_TEXT:
                st.session_state.call_state = "declined"
            continue
        role = "gui" if line["role"] == "owner" else "note"
        st.session_state.twin_messages.append({"role": role, "content": line["text"]})


def _call_gui() -> None:
    """The "Chat with Gui" button: Gui gets a notification and answers Accept or Not now."""
    result = live_chat.call_gui(st.session_state.visitor_id)
    st.session_state.call_result = result
    if result == "sent":
        st.session_state.call_state = "pending"
        st.session_state.call_ready_at = time.time() + live_chat.CALL_WAIT_SEC
        st.session_state.calls_left = max(0, st.session_state.get("calls_left", live_chat.CALLS_PER_DAY) - 1)
        st.session_state.last_chat_at = time.time()  # from now on, check for Gui's answer
    elif result in ("pending", "wait"):  # another tab asked: the database knows best
        _load_call_status(sync_lines=False)
    elif result == "limit":
        st.session_state.calls_left = 0
    elif result == "chatting":
        st.session_state.gui_here = True
        st.session_state.last_chat_at = time.time()
    elif result == "offline":
        _refresh_usage()


def _clear_chat() -> None:
    st.session_state.twin_messages = st.session_state.twin_messages[:1]
    st.session_state.show_profiles = False
    # Nothing typed stays behind: an open job form closes, its text and contact details go too.
    st.session_state.update(show_job_offer=False, job_form=None, job_draft="", job_fields={}, job_compared=False)


def _toggle_intro() -> None:
    st.session_state.intro_open = not st.session_state.get("intro_open")
    st.session_state.job_form = None


def _save_intro() -> None:
    """The name and company the visitor typed. Before their first message they wait for it (sql/22)."""
    details = (st.session_state.get("intro_name", "").strip(), st.session_state.get("intro_company", "").strip())
    result = visitor_intro.save(st.session_state.visitor_id, *details)
    st.session_state.intro_result = result
    if result in ("saved", "no_chat"):
        st.session_state.intro = details
        st.session_state.intro_open = False
        st.session_state.intro_waiting = result == "no_chat"


def _intro_form() -> None:
    """In the chat's place, so the panel keeps its size."""
    name, company = st.session_state.get("intro", ("", ""))
    with st.form(key="intro_form", border=False):
        with st.container(horizontal=True, gap="small", key="intro_fields"):
            st.text_input("Your name", value=name, key="intro_name", placeholder="Your name (optional)",
                          max_chars=visitor_intro.MAX_CHARS, label_visibility="collapsed")
            st.text_input("Company", value=company, key="intro_company", placeholder="Company (optional)",
                          max_chars=visitor_intro.MAX_CHARS, label_visibility="collapsed")
        st.caption("Only Gui sees this, next to your chat. Leave a field empty to remove it.")
        with st.container(horizontal=True, gap="small"):
            st.form_submit_button("Save", type="primary", on_click=_save_intro)
            st.form_submit_button("Cancel", on_click=_toggle_intro)


def _toggle_job(form: str | None) -> None:
    """Open the "match" or "offer" form, or close it (None, or the same one again)."""
    st.session_state.job_form = None if form == st.session_state.get("job_form") else form
    st.session_state.intro_open = False


def _send_match() -> None:
    text = st.session_state.get("job_text", "").strip()
    st.session_state.job_draft = text
    if len(text) < job_match.MIN_CHARS:  # nothing is counted; the form stays open
        st.session_state.job_result = job_match.TOO_SHORT
        return
    st.session_state.pending_job_match = text
    st.session_state.job_compared = True  # an AI reads it: the job form must not say otherwise
    st.session_state.job_form = None


def _send_offer() -> None:
    draft = {k: st.session_state.get(f"job_{k}") or "" for k in ("scope", "company", "role", "contact")}
    kind = st.session_state.get("job_kind")
    result = job_offers.send(st.session_state.visitor_id, draft["scope"], draft["company"], draft["role"],
                             job_offers.KINDS.get(kind, ""), draft["contact"])
    if result == "sent":  # said in the chat itself
        st.session_state.twin_messages.append({"role": "note", "content": f"💼 {job_offers.MESSAGES['sent']}"})
        st.session_state.update(job_form=None, job_draft="", job_fields={}, job_compared=False,
                                show_job_offer=False)
        st.session_state.last_chat_at = time.time()  # from now on, check for Gui's reply
    else:  # keep what they typed
        st.session_state.job_result = job_offers.MESSAGES[result]
        st.session_state.job_draft = draft["scope"]
        st.session_state.job_fields = {**draft, "kind": kind}


def _job_match_form() -> None:
    with st.form(key="job_match_form", border=False):
        st.text_area("Job description", value=st.session_state.get("job_draft", ""), key="job_text", height=140,
                     max_chars=job_match.MAX_CHARS, placeholder="Paste the job description here",
                     label_visibility="collapsed")
        st.caption(f"Compared with Gui's public notes by an AI; Gui can read it too. Uses {job_match.COST} messages, "
                   f"{job_match.PER_DAY} times a day. Please leave out personal details.")
        with st.container(horizontal=True, gap="small"):
            st.form_submit_button("Compare", type="primary", on_click=_send_match)
            st.form_submit_button("Cancel", on_click=_toggle_job, args=(None,))


def _job_offer_form() -> None:
    name, company = st.session_state.get("intro", ("", ""))
    saved = st.session_state.get("job_fields") or {}
    with st.form(key="job_offer_form", border=False):
        st.text_area("Job scope", value=st.session_state.get("job_draft", ""), key="job_scope", height=120,
                     max_chars=job_offers.MAX_SCOPE, placeholder="Describe the role (required)",
                     label_visibility="collapsed")
        with st.container(horizontal=True, gap="small", key="job_fields_row"):
            st.text_input("Company", value=saved.get("company") or company, key="job_company",
                          placeholder="Company (optional)", max_chars=job_offers.MAX_FIELD, label_visibility="collapsed")
            st.text_input("Role", value=saved.get("role", ""), key="job_role", placeholder="Role (optional)",
                          max_chars=job_offers.MAX_FIELD, label_visibility="collapsed")
        st.segmented_control("Internship or job", list(job_offers.KINDS), default=saved.get("kind"), key="job_kind",
                             label_visibility="collapsed")
        st.text_input("How to reach you", value=saved.get("contact") or name, key="job_contact",
                      placeholder="Your name and how Gui can reach you (optional)",
                      max_chars=job_offers.MAX_CONTACT, label_visibility="collapsed")
        if st.session_state.get("job_compared"):
            st.caption("Only Gui sees this form, and no AI reads your contact details. They are used only to reply to you.")
        else:
            st.caption("Only Gui sees this, and no AI reads it. Contact details are used only to reply to you.")
        with st.container(horizontal=True, gap="small"):
            st.form_submit_button("Send to Gui", type="primary", on_click=_send_offer)
            st.form_submit_button("Cancel", on_click=_toggle_job, args=(None,))


def _job_buttons() -> None:
    usage = st.session_state.get("chat_usage_info")
    if usage is not None and usage.mode == "normal" and not st.session_state.get("gui_here"):
        st.button("A good fit?", key="job_match_btn", icon=":material/fact_check:", on_click=_toggle_job, args=("match",),
                  help="Share a job description, and I'll gently compare it with Gui's notes")
    st.button("Send a job", key="job_offer_btn", icon=":material/work:", on_click=_toggle_job, args=("offer",),
              help="Send Gui an internship or a job")


def _send_typed() -> None:
    typed = (st.session_state.get("twin_input") or "").strip()
    if typed:
        st.session_state.pending_twin_query = typed


def _intro_button() -> None:
    known = any(st.session_state.get("intro", ("", "")))
    st.button("Your details" if known else "Introduce yourself", key="intro_btn", icon=":material/badge:",
              on_click=_toggle_intro, help="Optional: tell Gui your name and company")


def _call_row() -> None:
    """Chat with Gui, offered while Gui is online. After a press it stays, dimmed, until the visitor
    may ask again (10 minutes), then lights up by itself (this panel refreshes every 5 seconds)."""
    result = st.session_state.pop("call_result", None)
    if result == "sent":
        st.toast("Gui has been notified.", icon=":material/notifications_active:")
    elif result in CALL_TOASTS:
        st.toast(CALL_TOASTS[result][0], icon=CALL_TOASTS[result][1])
    if st.session_state.get("gui_here"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small", key="twin_call_row"):
            _intro_button()
            _job_buttons()
        return
    usage = st.session_state.get("chat_usage_info")
    wait = max(0.0, st.session_state.get("call_ready_at", 0) - time.time())
    left = st.session_state.get("calls_left", live_chat.CALLS_PER_DAY)
    state = st.session_state.get("call_state")
    if not (usage is not None and usage.owner_online) and not wait:  # Gui is away: no chat to offer
        with st.container(horizontal=True, vertical_alignment="center", gap="small", key="twin_call_row"):
            _intro_button()
            _job_buttons()
        return
    minutes = max(1, math.ceil(wait / 60))
    if wait and state == "pending":
        note = "📞 Gui has been notified. Gui's answer appears in the chat below."
    elif wait and state == "declined":
        note = f"Gui can't chat right now. You can ask again in about {minutes} min."
    elif wait:
        note = f"You can ask to chat with Gui again in about {minutes} min."
    elif left <= 0:
        note = "You've used today's requests to chat with Gui."
    else:
        note = ""  # the box at the top says it
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="twin_call_row"):
        st.button("Chat with Gui", key="call_gui_btn", type="primary", icon=":material/call:",
                  on_click=_call_gui, disabled=bool(wait) or left <= 0)
        _intro_button()
        _job_buttons()
        if note:
            st.caption(note)


def _show_message(msg: dict) -> None:
    if msg["role"] == "note":
        st.caption(msg["content"])
    elif msg["role"] == "gui":
        with st.chat_message("Gui", avatar=":material/person:"):
            st.markdown(msg["content"])
    elif msg["role"] in ("job", "match"):  # a job match: the visitor's text is never shown as markdown
        with st.chat_message("user" if msg["role"] == "job" else "assistant"):
            st.markdown(msg["content"])
    else:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])


@st.fragment(run_every="5s")
def _twin_panel() -> None:
    """The whole chat panel. Reruns by itself every 5 seconds, so Gui's replies and the Chat with
    Gui button's state update without a reload."""
    _poll_gui_replies()
    if not st.session_state.get("pending_twin_query") and not st.session_state.get("pending_job_match"):
        _refresh_if_old()
    usage = st.session_state.get("chat_usage_info")

    query = st.session_state.pop("pending_twin_query", None)
    intro_result = st.session_state.pop("intro_result", None)
    if intro_result == "saved":
        st.toast("Thanks! Gui can see your details.", icon=":material/badge:")
    elif intro_result == "no_chat":
        st.toast("Thanks! Gui will see your details with your first message.", icon=":material/badge:")
    elif intro_result == "limit":
        st.toast("You've changed your details a few times today. Please try again tomorrow.", icon=":material/info:")
    elif intro_result == "unavailable":
        st.toast("Couldn't save your details right now.", icon=":material/error:")
    if query:  # shown at once; the reply is worked out at the end of this run
        st.session_state.twin_messages.append({"role": "user", "content": query})
        st.session_state.last_chat_at = time.time()
        if PROFILE_WORDS.search(query):  # the visitor asked about profiles: offer the links below the chat
            st.session_state.show_profiles = True
        if job_offers.about_hiring(query):  # the visitor talks about hiring: offer the form below the chat
            st.session_state.show_job_offer = True
    job_text = st.session_state.pop("pending_job_match", None) if not query else None
    if job_text:  # role "job" / "match": never part of a follow-up's conversation (ai_service.visitor_turns)
        st.session_state.twin_messages.append(
            {"role": "job", "content": f"📋 Job description to compare ({len(job_text):,} characters)"})
        st.session_state.last_chat_at = time.time()
    job_result = st.session_state.pop("job_result", None)
    if job_result:
        st.toast(job_result, icon=":material/work:")

    _gui_status(usage)
    if usage is not None and usage.mode in limits_store.MODE_BANNERS:
        st.info(limits_store.MODE_BANNERS[usage.mode], icon=":material/info:")

    # --- top bar: quick prompts and Chat with Gui ------------------------------------------------
    busy = bool(query or job_text)
    intro_open = bool(st.session_state.get("intro_open")) and not busy
    job_form = st.session_state.get("job_form") if not (busy or intro_open) else None
    form_open = intro_open or bool(job_form)
    if not job_form:  # a job form needs the room: it has the panel to itself until sent or cancelled
        with st.container(key="twin_top", gap="small"):
            with st.container(key="twin_quick", gap="xsmall"):  # a section of its own, with a title
                st.caption("**Quick questions** · press one to ask")
                st.pills("Quick questions", list(QUICK_PROMPTS), key="floating_quick_q",
                         on_change=_queue_quick_prompt, label_visibility="collapsed")
            _call_row()
    sent = st.session_state.pop("request_more_result", None)
    if sent == "pending":
        st.toast("Request sent to Gui.", icon=":material/send:")
    elif sent in ("none", "unavailable"):
        st.toast("Couldn't send a request right now. Please try again later.", icon=":material/error:")

    # --- the chat's own header: the assistant's state (a green dot), and the two small tools -------
    with st.container(horizontal=True, vertical_alignment="center", gap="small", key="twin_head"):
        _assistant_status(usage)
        st.space("stretch")
        if (usage is not None and usage.request == "none" and usage.left is not None
                and usage.status != "monthly_budget" and usage.mode == "normal"):
            st.button("More messages", key="request_more_btn", type="tertiary",
                      icon=":material/add_comment:", on_click=_request_more,
                      help="Ask Gui to allow you more messages today")
        if len(st.session_state.twin_messages) > 1:
            st.button("Clear", key="clear_floating_chat", type="tertiary",
                      icon=":material/delete_sweep:", on_click=_clear_chat, help="Clear this conversation")
    # --- the chat --------------------------------------------------------------------------------
    with st.container(height=CHAT_HEIGHT, border=False, key="twin_chat", autoscroll=False if form_open else None):
        if intro_open:
            _intro_form()
        elif job_form == "match":
            _job_match_form()
        elif job_form == "offer":
            _job_offer_form()
        else:
            for msg in st.session_state.twin_messages[-30:]:
                _show_message(msg)
        typing = st.empty()
        if busy:
            with typing.container():
                with st.chat_message("assistant"):
                    st.html(TYPING_DOTS)
        if st.session_state.get("show_job_offer") and not form_open:  # hiring, or after a job match
            st.button("Send this to Gui" if st.session_state.get("job_draft") else "Send Gui a job scope",
                      key="job_offer_hint_btn", icon=":material/send:", on_click=_toggle_job, args=("offer",))
        if st.session_state.get("show_profiles") and not form_open:  # the visitor asked about profiles
            with st.container(horizontal=True, gap="small", key="twin_profiles"):
                for label, url in PROFILE_LINKS:
                    st.link_button(label, url, icon=":material/open_in_new:")

    # --- the message box -------------------------------------------------------------------------
    if not job_form:
        with st.form(key="floating_twin_form", clear_on_submit=True, border=False):
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                st.text_input("Ask a question", key="twin_input", placeholder="Message Digital Twin…",
                              label_visibility="collapsed", max_chars=ai_service.MAX_QUESTION_CHARS)
                st.form_submit_button("Send", type="primary", icon=":material/send:", on_click=_send_typed)
    footnote = st.empty()

    if query:
        before = ai_service.visitor_turns(st.session_state.twin_messages[:-1])  # without this message
        reply = ai_service.generate_twin_reply(query, st.session_state.visitor_id, before)
        st.session_state.twin_messages.append({"role": "assistant", "content": reply})
        with typing.container():  # the reply takes the typing dots' place
            _show_message({"role": "assistant", "content": reply})
        if st.session_state.get("intro_waiting"):  # typed before the first message: save them now
            if visitor_intro.save(st.session_state.visitor_id, *st.session_state.intro) == "saved":
                st.session_state.intro_waiting = False
        _refresh_usage()
        usage = st.session_state.get("chat_usage_info")
    if job_text:
        reply = job_match.run(st.session_state.visitor_id, job_text)
        st.session_state.twin_messages.append({"role": "match", "content": reply.text})
        st.session_state.show_job_offer = True  # "Send this to Gui", with the same text
        with typing.container():
            _show_message({"role": "match", "content": reply.text})
        _refresh_usage()
        usage = st.session_state.get("chat_usage_info")
    _footnote(footnote, usage)


def _gui_status(usage) -> None:
    """Gui, the person: a box of its own at the top, so it can't be mixed up with the assistant's state."""
    if st.session_state.get("gui_here"):
        state, text = "here", "**Gui is chatting with you now.**"
    elif usage is None:
        return  # unknown: say nothing rather than something wrong
    elif usage.owner_online:
        state, text = "online", "**Gui is online now.**"
        waiting = st.session_state.get("call_ready_at", 0) > time.time()
        if not waiting and st.session_state.get("calls_left", live_chat.CALLS_PER_DAY) > 0:
            text += " Want to talk to Gui directly? Gui gets a notification."
    else:
        state, text = "away", "**Gui is away.** The assistant below can still help you."
    with st.container(key=f"twin_gui_{state}"):
        st.caption(text)


def _assistant_status(usage) -> None:
    """The Digital Twin, on the chat itself: a coloured dot (design.py) and its state in words."""
    has_key = bool(ai_service.get_gemini_api_key())
    mode = usage.mode if usage is not None else "normal"
    if st.session_state.get("gui_here"):
        state, text = "limited", "assistant paused while Gui answers"
    elif mode == "off":
        state, text = "off", "assistant switched off"
    elif mode == "low" or not has_key:
        state, text = "limited", "assistant limited"
    else:
        state, text = "online", "assistant online"
    if ai_service.site_owner_mode():  # .env hints are for the owner only (audit P7)
        text += " (Gemini key loaded)" if has_key else " (no GEMINI_API_KEY in .env)"
    with st.container(key=f"twin_bot_{state}", width="content"):
        st.caption(f"**Digital Twin** · {text}")


def _footnote(slot, usage) -> None:
    """One short line under the box; the longer explanations are in its tooltip."""
    parts = []
    if usage is not None:
        parts.append(limits_store.left_text(usage, short=True))
        if usage.request == "pending":
            parts.append("Your request for more messages has been sent to Gui.")
        elif usage.request == "denied":
            parts.append("Gui can't allow more messages today.")
    parts.append("Gui can read these chats.")
    slot.caption(" ".join(parts), help="Reloading the page clears the conversation, not the count of messages "
                 "left. Gui can read the questions asked here, to improve the answers.")


with st.popover("🤖"):
    _twin_panel()

# 5. Extra Bottom Scroll Runway
design.render_bottom_space()
