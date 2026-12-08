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
import showreel  # noqa: E402
import ai_service  # noqa: E402
import bot_feedback  # noqa: E402
import job_match  # noqa: E402
import job_offers  # noqa: E402
import limits_store  # noqa: E402
import live_chat  # noqa: E402
import portfolio_media  # noqa: E402
import visitor_id  # noqa: E402
import visitor_intro  # noqa: E402
from site_content import CORE_LANGUAGES, FEATURED, MINI_GAME_SHOWN, PROFILE_LINKS, PROJECTS, QUICK_PROMPTS  # noqa: E402

# 1. Page Config (Must remain at the very top)
st.set_page_config(
    page_title="Gui Shi Jun | Digital Twin",
    page_icon="🔮",
    layout="wide",
    initial_sidebar_state="collapsed",
)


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


PROFILE_WORDS = re.compile(r"linkedin|jobstreet|profile", re.IGNORECASE)
CV_WORDS = re.compile(r"\b(?:r[eé]sum[eé]s?|cvs?|curriculum vitae)\b", re.IGNORECASE)


def _queue_quick_prompt() -> None:
    selected = st.session_state.get("floating_quick_q")
    if selected:
        st.session_state.pending_twin_query = QUICK_PROMPTS.get(selected, selected)
        st.session_state.floating_quick_q = None


# 2. One open page, no tabs (owner, 2026-12-02): hero, numbers, projects, skills, mini-game, footer.
design.apply_styles()
reel = showreel.items()  # the Showreel's items (static/showreel/items.json); none: no section, no menu link
design.render_hero(email=load_public_email(), showreel=bool(reel))
design.render_stat_row(repo_count=load_repo_count(), lang_count=len(CORE_LANGUAGES))
design.render_scroll_character_script()

# --- PROJECTS ---
design.render_section("projects", "Projects", "Things I've built",
                      "Games, AR, mobile and web.")
# No filter bar (owner, 2026-12-06): the featured projects as big rows in the owner's order, the box swapping
# sides (Milestone 4), then the others as compact cards that open a panel.
big = [p for name in FEATURED for p in PROJECTS if p["media"] == name]
for i, proj in enumerate(big):
    design.render_feature_row(proj, flip=i % 2 == 1)
rest = [p for p in PROJECTS if p not in big]
if rest:
    st.html('<h3 class="more-title">More projects</h3>')
    design.render_compact_cards(rest)
design.render_loop_script()

# --- SHOWREEL (Milestone 4 part B) ---
showreel.render(reel)

# --- SKILLS ---
design.render_section("skills", "Skills", "Tools I work with",
                      "Engines, languages and the apps I use.")
col1, col2 = st.columns(2, gap="large")
with col1:
    design.render_stack_list("Development stack", [
        ("Game engines", ["Unity 2022.3 LTS", "Unity 6", "Unreal Engine 5"]),
        ("Languages", CORE_LANGUAGES),
        ("Frameworks and SDKs", ["ARKit", "RealityKit", "AR Foundation", "Flutter", "Streamlit"]),
        ("Databases", ["Supabase", "SQLite"]),
    ])
with col2:
    design.render_stack_list("Applications and tools", [  # what Gui works with, not Gui's hardware (owner, 2026-12-02)
        ("Development environments", ["Xcode", "Visual Studio", "Code::Blocks"]),
        ("3D modelling", ["Blender", "Maya"]),
        ("Design and media production", ["Canva", "Figma", "Adobe Premiere Pro", "Adobe After Effects",
                                         "Adobe Animate", "Adobe Audition"]),
        ("Version control and hosting", ["Git", "GitHub", "Streamlit Community Cloud"]),
    ])

# --- RESUME ---
design.render_resume(portfolio_media.cvs())

# --- MINI-GAME --- (hidden until there is a game: site_content.MINI_GAME_SHOWN)
if MINI_GAME_SHOWN:
    design.render_section("play", "Mini-game", "A small game, in progress",
                          "Being built. Until then, browse the projects above.")
    design.render_in_progress()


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
    st.session_state.show_cvs = False
    st.session_state.best_cv = None  # the resume suggested for a compared job
    st.session_state.pop("match_details", None)  # and its details, offered with "yes"
    # Nothing typed stays behind: an open job form closes, its text and contact details go too.
    st.session_state.update(show_job_offer=False, job_form=None, job_draft="", job_fields={}, job_compared=False,
                            feedback_fields={})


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
    """Open the "match", "offer" or "feedback" form, or close it (None, or the same one again)."""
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
        st.text_area("Job description", value=st.session_state.get("job_draft", ""), key="job_text", height=300,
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
        st.text_area("Job scope", value=st.session_state.get("job_draft", ""), key="job_scope", height=200,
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


def _send_feedback() -> None:
    text = st.session_state.get("feedback_text") or ""
    contact = st.session_state.get("feedback_contact") or ""
    kind = st.session_state.get("feedback_kind") or next(iter(bot_feedback.KINDS))
    result = bot_feedback.send(st.session_state.visitor_id, bot_feedback.KINDS.get(kind, "problem"), text, contact)
    if result == "sent":  # said in the chat itself
        st.session_state.twin_messages.append({"role": "note", "content": f"🛠️ {bot_feedback.MESSAGES['sent']}"})
        st.session_state.update(job_form=None, feedback_fields={})
        st.session_state.last_chat_at = time.time()  # from now on, check for Gui's reply
    else:  # keep what they typed
        st.session_state.job_result = bot_feedback.MESSAGES[result]
        st.session_state.feedback_fields = {"text": text, "contact": contact, "kind": kind}


def _feedback_form() -> None:
    name, _company = st.session_state.get("intro", ("", ""))
    saved = st.session_state.get("feedback_fields") or {}
    with st.form(key="feedback_form", border=False):
        st.segmented_control("Problem or idea", list(bot_feedback.KINDS), key="feedback_kind",
                             default=saved.get("kind") or next(iter(bot_feedback.KINDS)), label_visibility="collapsed")
        st.text_area("Your feedback", value=saved.get("text", ""), key="feedback_text", height=120,
                     max_chars=bot_feedback.MAX_TEXT, label_visibility="collapsed",
                     placeholder="What went wrong, or what would make the bot better?")
        st.text_input("How to reach you", value=saved.get("contact") or name, key="feedback_contact",
                      placeholder="Your email, if you'd like a reply (optional)",
                      max_chars=bot_feedback.MAX_CONTACT, label_visibility="collapsed")
        st.caption("Only Gui sees this, and no AI reads it. Contact details are used only to reply to you.")
        with st.container(horizontal=True, gap="small"):
            st.form_submit_button("Send to Gui", type="primary", on_click=_send_feedback)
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


def _quick_questions(title: bool = True) -> None:
    with st.container(key="twin_quick", gap="xsmall"):  # a section of its own, with a title
        if title:  # inside "Quick questions & more" the fold's own label says it (owner, 2026-12-08)
            st.caption("**Quick questions** · press one to ask")
        st.pills("Quick questions", list(QUICK_PROMPTS), key="floating_quick_q",
                 on_change=_queue_quick_prompt, label_visibility="collapsed")


def _call_offered() -> bool:
    """Chat with Gui is on show: Gui is online, or a request is still counting down."""
    usage = st.session_state.get("chat_usage_info")
    wait = st.session_state.get("call_ready_at", 0) > time.time()
    return not st.session_state.get("gui_here") and (wait or (usage is not None and usage.owner_online))


def _call_row(part: str = "all") -> None:
    """Chat with Gui, offered while Gui is online. After a press it stays, dimmed, until the visitor
    may ask again (10 minutes), then lights up by itself (this panel refreshes every 5 seconds).
    Once a chat has started the row is split: part "call" (Chat with Gui, kept in sight) and part
    "rest" (the other buttons, inside "Quick questions & more")."""
    if part != "rest":
        result = st.session_state.pop("call_result", None)
        if result == "sent":
            st.toast("Gui has been notified.", icon=":material/notifications_active:")
        elif result in CALL_TOASTS:
            st.toast(CALL_TOASTS[result][0], icon=CALL_TOASTS[result][1])
    if part == "rest" or (part == "all" and not _call_offered()):
        row = "twin_call_rest" if part == "rest" else "twin_call_row"
        with st.container(horizontal=True, vertical_alignment="center", gap="small", key=row):
            _intro_button()
            _job_buttons()
        return
    if not _call_offered():  # part "call" while Gui is away: nothing to show
        return
    wait = max(0.0, st.session_state.get("call_ready_at", 0) - time.time())
    left = st.session_state.get("calls_left", live_chat.CALLS_PER_DAY)
    state = st.session_state.get("call_state")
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
        if part == "all":
            _intro_button()
            _job_buttons()
        if note:
            st.caption(note)


def _show_message(msg: dict) -> None:
    if msg["role"] == "note":
        st.caption(msg["content"])
    elif msg["role"] == "gui":
        with st.chat_message("Gui", avatar=":material/person:"):
            st.caption("**Gui** · a person, not the AI")  # visitors always know who is talking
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
        if CV_WORDS.search(query):  # the visitor asked for the resume: offer the downloads below the chat
            st.session_state.show_cvs = True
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
    # Once a chat has started, the quick questions and the buttons fold into "Quick questions & more",
    # so the chat gets the room (owner, 2026-12-08). It opens and closes in the browser, at once and
    # smoothly (no trip to the server); each new message makes a new one, closed again.
    started = len(st.session_state.twin_messages) > 1
    if not job_form:  # a job form needs the room: it has the panel to itself until sent or cancelled
        with st.container(key="twin_top", gap="small"):
            if started:
                _call_row("call")  # Chat with Gui stays in sight while Gui is online
                asked = sum(m["role"] in ("user", "job") for m in st.session_state.twin_messages)
                with st.expander("Quick questions & more", icon=":material/bolt:", key=f"twin_more_{asked}"):
                    _quick_questions(title=False)
                    _call_row("rest")
            else:
                _quick_questions()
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
        st.button("Feedback", key="feedback_btn", type="tertiary", icon=":material/feedback:",
                  on_click=_toggle_job, args=("feedback",), help="Report a problem with the bot, or suggest an idea")
        # "Clear" is on the line under the message box (owner, 2026-12-08: here it took a line of its own)
    # --- the chat --------------------------------------------------------------------------------
    # autoscroll off: Streamlit's "stick to the bottom" pulled a visitor back down on the first swipe up
    # (owner, 2026-12-08). design.py's script goes to the newest message only when a new one appears.
    with st.container(height=CHAT_HEIGHT, border=False, key="twin_chat", autoscroll=False):
        if intro_open:
            _intro_form()
        elif job_form == "match":
            _job_match_form()
        elif job_form == "offer":
            _job_offer_form()
        elif job_form == "feedback":
            _feedback_form()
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
        if st.session_state.get("show_cvs") and not form_open:  # the visitor asked for the resume
            design.render_chat_cvs(portfolio_media.cvs(), best=st.session_state.get("best_cv"))

    # --- the message box -------------------------------------------------------------------------
    if not job_form:
        with st.form(key="floating_twin_form", clear_on_submit=True, border=False):
            with st.container(horizontal=True, vertical_alignment="center", gap="small"):
                st.text_input("Ask a question", key="twin_input", placeholder="Message Digital Twin…",
                              label_visibility="collapsed", max_chars=ai_service.MAX_QUESTION_CHARS)
                st.form_submit_button("Send", type="primary", icon=":material/send:", on_click=_send_typed)
    footnote = st.empty()

    # Right after a job match the bot asks "see the details?": a yes shows them, a no says fine, both
    # without a model call or a message counted (owner, 2026-12-08). Anything else is a new question.
    details = st.session_state.pop("match_details", None) if query else None
    after_match = bool(details) and len(st.session_state.twin_messages) > 1 \
        and st.session_state.twin_messages[-2]["role"] == "match"
    said = job_match.details_answer(query) if after_match else None
    if said:
        reply = details if said == "yes" else job_match.NO_DETAILS
        st.session_state.twin_messages.append({"role": "match", "content": reply})
        with typing.container():
            _show_message({"role": "match", "content": reply})
        query = None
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
        text = reply.text
        if reply.ok and reply.resume and portfolio_media.cvs().get(reply.resume):  # the AI's pick, checked in code
            st.session_state.update(best_cv=reply.resume, show_cvs=True)
            text += (f"\n\n📄 **The resume that suits this role best: {job_match.resume_title(reply.resume)}.** "
                     "It's the first download button below the chat; the others are there too.")
        if reply.ok and reply.details:  # asked last, so it's the line the visitor reads before typing
            st.session_state.match_details = reply.details
            text += "\n\n" + job_match.DETAILS_ASK
        st.session_state.twin_messages.append({"role": "match", "content": text})
        st.session_state.show_job_offer = True  # "Send this to Gui", with the same text
        with typing.container():
            _show_message({"role": "match", "content": text})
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


# Who answers and how, as the visitor gets it (the site's mode; the AI runs on the site, not on the PC bot):
# state -> (dot colour in design.py, the words). Green full AI, yellow notes only, red off, purple Gui.
ASSISTANT_STATES = {
    "online": "**Digital Twin (AI)** · online, full answers",
    "limited": "**Digital Twin (AI)** · low mode: answers come straight from Gui's notes",
    "off": "**Digital Twin (AI)** · switched off. You can still leave Gui a message here.",
    "gui": "**You're chatting with Gui** · a person, not the AI",
}


def _assistant_status(usage) -> None:
    """Who answers, on the chat itself: a coloured dot (design.py) and the mode in words."""
    has_key = bool(ai_service.get_gemini_api_key())
    mode = usage.mode if usage is not None else "normal"
    if st.session_state.get("gui_here"):
        state = "gui"
    elif mode == "off":
        state = "off"
    elif mode == "low" or not has_key:
        state = "limited"
    else:
        state = "online"
    text = ASSISTANT_STATES[state]
    if ai_service.site_owner_mode():  # .env hints are for the owner only (audit P7)
        text += " (Gemini key loaded)" if has_key else " (no GEMINI_API_KEY in .env)"
    with st.container(key=f"twin_bot_{state}", width="content"):
        st.caption(text)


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
    # "Clear" at the end of this line (owner, 2026-12-08: in the chat's header it took a line of its own)
    with slot.container(horizontal=True, vertical_alignment="center", gap="small", key="twin_foot"):
        st.caption(" ".join(parts), help="Reloading the page clears the conversation, not the count of messages "
                   "left. Gui can read the questions asked here, to improve the answers.")
        if len(st.session_state.twin_messages) > 1:
            st.space("stretch")
            st.button("Clear", key="clear_floating_chat", type="tertiary",
                      icon=":material/delete_sweep:", on_click=_clear_chat, help="Clear this conversation")


with st.popover("Open the Digital Twin chat", icon=":material/smart_toy:"):
    _twin_panel()

# 5. The footer comes last, so nothing leaves a gap under its grey box.
design.render_footer(email=bool(load_public_email()), showreel=bool(reel))
