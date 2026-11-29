import html

import streamlit as st


# ── Domain colour accents ──────────────────────────────────────────────────
DOMAIN_COLORS = {
    "AR & Spatial":        {"bg": "#EEF0FF", "accent": "#4F46E5", "icon": "🕶️"},
    "Game Dev & VR":       {"bg": "#FFF0F7", "accent": "#E056A0", "icon": "🎮"},
    "Mobile & Full-Stack": {"bg": "#F0FDF4", "accent": "#16A34A", "icon": "📱"},
}

def apply_styles():
    st.html(
        """
        <style>
        /* ── 1. Fixed viewport gradient backdrop ─────────────────────────── */
        .stApp {
            background: linear-gradient(135deg, #F6F5F1 0%, #EAE2F8 52%, #F6DFE9 100%);
            background-attachment: fixed;
            background-size: cover;
            color: #18181B;
        }

        /* Hide default Streamlit chrome */
        #MainMenu, footer, header[data-testid="stHeader"] {
            visibility: hidden;
        }

        /* Extra outer bottom space so the page can scroll past the board */
        [data-testid="stAppViewContainer"] > .main,
        [data-testid="stMain"] {
            padding: 2.5rem 1.5rem 14rem 1.5rem;
        }

        /* ── 2. Floating white interactive board ─────────────────────────── */
        .block-container {
            max-width: 1140px;
            background: #FFFFFF;
            border-radius: 24px;
            border: 1px solid rgba(24, 24, 27, 0.08);
            box-shadow: 0 24px 64px rgba(45, 30, 70, 0.10);
            padding: 3rem 3.25rem 6rem 3.25rem !important;
            margin: 0 auto 6rem auto;
        }

        @media (max-width: 768px) {
            [data-testid="stAppViewContainer"] > .main,
            [data-testid="stMain"] {
                padding: 1rem 0.75rem 10rem 0.75rem;
            }
            .block-container {
                border-radius: 18px;
                padding: 1.75rem 1.25rem 4.5rem 1.25rem !important;
                margin-bottom: 4rem;
            }
        }

        /* ── 3. Entrance animations ──────────────────────────────────────── */
        @keyframes fadeUp {
            from { opacity: 0; transform: translateY(14px); }
            to   { opacity: 1; transform: translateY(0); }
        }

        @keyframes shimmer {
            0%   { background-position: -400px 0; }
            100% { background-position: 400px 0; }
        }

        @keyframes badgeIn {
            from { opacity: 0; transform: scale(0.8) translateY(6px); }
            to   { opacity: 1; transform: scale(1)   translateY(0); }
        }

        @keyframes pulseGlow {
            0%, 100% { box-shadow: 0 0 0 0 rgba(109,74,255,0.25); }
            50%       { box-shadow: 0 0 0 8px rgba(109,74,255,0); }
        }

        /* ── 4. Hero section ─────────────────────────────────────────────── */
        .hero-wrap {
            animation: fadeUp 0.55s ease-out both;
            padding-bottom: 0.75rem;
        }

        .status-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: linear-gradient(90deg, #F3F0FF, #FDE8F5);
            color: #18181B;
            border: 1px solid rgba(109, 74, 255, 0.22);
            border-radius: 999px;
            padding: 0.32rem 0.9rem;
            font-size: 0.85rem;
            font-weight: 600;
            margin-bottom: 1.1rem;
            animation: pulseGlow 2.4s infinite;
        }

        .main-header {
            font-size: clamp(2.6rem, 5vw, 4.3rem);
            font-weight: 800;
            letter-spacing: -0.03em;
            line-height: 1.06;
            color: #141416;
            margin: 0 0 0.65rem 0;
        }

        .sub-header {
            font-size: 1.22rem;
            font-weight: 600;
            background: linear-gradient(90deg, #6D4AFF, #E056A0);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin: 0 0 0.9rem 0;
            animation: shimmer 3s linear infinite;
            background-size: 800px 100%;
        }

        .hero-desc {
            font-size: 1.02rem;
            line-height: 1.65;
            color: #3F3F46;
            max-width: 680px;
            margin: 0;
        }

        /* ── 5. Tech badge strip ─────────────────────────────────────────── */
        .badge-strip {
            display: flex;
            flex-wrap: wrap;
            gap: 8px;
            margin: 1.1rem 0 0.4rem 0;
        }

        .tech-badge {
            display: inline-flex;
            align-items: center;
            gap: 4px;
            padding: 4px 12px;
            border-radius: 999px;
            font-size: 0.82rem;
            font-weight: 600;
            letter-spacing: 0.01em;
            border: 1px solid rgba(0,0,0,0.08);
            cursor: default;
            transition: transform 0.15s ease, box-shadow 0.15s ease;
            animation: badgeIn 0.4s ease-out both;
        }

        .tech-badge:hover {
            transform: translateY(-2px) scale(1.04);
            box-shadow: 0 4px 12px rgba(0,0,0,0.12);
        }

        /* ── 6. Stat cards row ───────────────────────────────────────────── */
        .stat-card {
            background: linear-gradient(135deg, #F9F7FF 0%, #FFF0FA 100%);
            border: 1px solid rgba(109,74,255,0.15);
            border-radius: 16px;
            padding: 1rem 1.25rem;
            text-align: center;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }

        .stat-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 10px 28px rgba(109,74,255,0.12);
        }

        .stat-number {
            font-size: 2rem;
            font-weight: 800;
            background: linear-gradient(135deg, #6D4AFF, #E056A0);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            line-height: 1.1;
        }

        .stat-label {
            font-size: 0.82rem;
            font-weight: 600;
            color: #52525B;
            margin-top: 4px;
        }

        /* ── 7. High-contrast tabs ───────────────────────────────────────── */
        .stTabs [data-baseweb="tab-list"] {
            gap: 1.5rem;
            border-bottom: 1px solid rgba(24, 24, 27, 0.10);
        }

        .stTabs [data-baseweb="tab"] {
            font-size: 1.02rem;
            font-weight: 600;
            color: #52525B;
            padding-bottom: 0.7rem;
        }

        .stTabs [aria-selected="true"] {
            color: #18181B !important;
        }

        /* ── 8. Inner cards / expanders ──────────────────────────────────── */
        [data-testid="stExpander"],
        [data-testid="stVerticalBlockBorderWrapper"] {
            background-color: #FAFAFC;
            border: 1px solid rgba(24, 24, 27, 0.08);
            border-radius: 14px;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }

        [data-testid="stExpander"]:hover,
        [data-testid="stVerticalBlockBorderWrapper"]:hover {
            transform: translateY(-2px);
            box-shadow: 0 10px 24px rgba(38, 28, 56, 0.07);
        }

        /* ── 9. Project cards ────────────────────────────────────────────── */
        .proj-card {
            display: flex;
            border-radius: 16px;
            border: 1.5px solid rgba(24,24,27,0.09);
            overflow: hidden;
            background: #FAFAF9;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            margin-bottom: 1rem;
        }

        .proj-card:hover {
            transform: translateY(-4px);
            box-shadow: 0 16px 40px rgba(38,28,56,0.10);
        }

        .proj-accent {
            width: 6px;
            flex-shrink: 0;
            border-radius: 16px 0 0 16px;
        }

        .proj-body {
            padding: 1rem 1.25rem;
            flex: 1;
        }

        .proj-title {
            font-size: 1.0rem;
            font-weight: 700;
            color: #141416;
            margin: 0 0 2px 0;
        }

        .proj-domain-tag {
            display: inline-block;
            font-size: 0.74rem;
            font-weight: 700;
            padding: 1px 8px;
            border-radius: 999px;
            margin-bottom: 6px;
        }

        .proj-stack {
            font-size: 0.82rem;
            color: #71717A;
            margin-bottom: 6px;
        }

        .proj-summary {
            font-size: 0.9rem;
            color: #3F3F46;
            line-height: 1.55;
        }

        /* ── 11. Stack icon cards ────────────────────────────────────────── */
        .stack-card {
            background: #F9F7FF;
            border: 1px solid rgba(109,74,255,0.12);
            border-radius: 14px;
            padding: 0.9rem 1rem;
            margin-bottom: 0.6rem;
            transition: transform 0.16s ease, box-shadow 0.16s ease;
        }

        .stack-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(109,74,255,0.08);
        }

        .stack-card-title {
            font-size: 0.88rem;
            font-weight: 700;
            color: #3730A3;
            margin-bottom: 4px;
        }

        .stack-card-items {
            font-size: 0.84rem;
            color: #3F3F46;
            line-height: 1.5;
        }

        /* ── 13. Typography ──────────────────────────────────────────────── */
        .stMarkdown p,
        .stMarkdown li,
        [data-testid="stWidgetLabel"] p {
            color: #27272A;
            font-size: 0.98rem;
        }

        button p { color: inherit !important; }

        [data-testid="stCaptionContainer"] p {
            color: #4B5563 !important;
            font-size: 0.9rem !important;
            font-weight: 500;
        }

        .bottom-spacer { height: 220px; }
        </style>
        """
    )


# ── Helpers ────────────────────────────────────────────────────────────────

def _tech_badge(label: str, color: str, bg: str) -> str:
    return (
        f'<span class="tech-badge" style="background:{bg};color:{color};border-color:{color}33;">'
        f'{label}</span>'
    )


def render_hero():
    badges_html = "".join([
        _tech_badge("Unity", "#222222", "#F4F4F4"),
        _tech_badge("Unreal Engine 5", "#0D2335", "#EEF4FF"),
        _tech_badge("Swift & ARKit", "#FA7343", "#FFF3EE"),
        _tech_badge("Flutter/Dart", "#0175C2", "#E8F5FF"),
        _tech_badge("Python", "#3776AB", "#EEF5FF"),
        _tech_badge("Supabase", "#3ECF8E", "#EFFFF8"),
        _tech_badge("Streamlit", "#FF4B4B", "#FFF0F0"),
        _tech_badge("C#", "#9B4993", "#F8EEFF"),
        _tech_badge("Blender USDZ", "#EA7600", "#FFF3E0"),
        _tech_badge("Discord.py", "#5865F2", "#EEEEFF"),
    ])
    st.html(
        f"""
        <div class="hero-wrap">
            <div class="status-pill">🟢 Digital Twin Online · Open for Apr 2027 Internships</div>
            <h1 class="main-header">Gui Shi Jun</h1>
            <p class="sub-header">Interactive Game Development · AR/VR Engineer · iOS &amp; Full-Stack</p>
            <p class="hero-desc">
                Welcome to my live Digital Twin. Explore my AR/VR and game engineering builds,
                test interactive demos, and inspect real-time code pushes synced via Discord and Supabase.
            </p>
            <div class="badge-strip">{badges_html}</div>
        </div>
        """
    )
    st.divider()


def render_stat_row(repo_count: int, lang_count: int, phase: str):
    c1, c2, c3, c4 = st.columns(4)
    for col, num, label in [
        (c1, str(repo_count), "GitHub Repos"),
        (c2, str(lang_count), "Core Languages"),
        (c3, "Apr 2027", "Available From"),
        (c4, phase, "Dev Progress"),
    ]:
        with col:
            st.html(
                f"""
                <div class="stat-card">
                    <div class="stat-number">{html.escape(num)}</div>
                    <div class="stat-label">{html.escape(label)}</div>
                </div>
                """
            )


def render_project_card(proj: dict) -> None:
    domain = proj.get("domain", "")
    colors = DOMAIN_COLORS.get(domain, {"bg": "#F4F4F4", "accent": "#6D4AFF", "icon": "🔧"})
    icon = colors["icon"]
    accent = colors["accent"]
    bg = colors["bg"]
    tag_style = f"background:{bg};color:{accent};border:1px solid {accent}33;"
    st.html(
        f"""
        <div class="proj-card">
            <div class="proj-accent" style="background:{accent};"></div>
            <div class="proj-body">
                <div style="margin-bottom:4px;">
                    <span class="proj-domain-tag" style="{tag_style}">{icon} {domain}</span>
                </div>
                <div class="proj-title">{proj['name']}</div>
                <div class="proj-stack">🛠 {proj['stack']}</div>
                <div class="proj-summary">{proj['summary']}</div>
            </div>
        </div>
        """
    )
    if proj.get("repo"):
        st.link_button("Open GitHub Repo ↗", proj["repo"])


def render_stack_card(icon: str, title: str, items: list[str]) -> None:
    items_html = " · ".join(f"<b>{i}</b>" for i in items)
    st.html(
        f"""
        <div class="stack-card">
            <div class="stack-card-title">{icon} {title}</div>
            <div class="stack-card-items">{items_html}</div>
        </div>
        """
    )


def render_scroll_character_script():
    """Pins a compact circular bot button in the bottom-right corner and tracks scroll motion."""
    st.html(
        """
        <style>
        /* Keep popover trigger wrapper strictly circular & pinned to bottom-right */
        div[data-testid="stPopover"] {
            position: fixed !important;
            right: 28px !important;
            bottom: 28px !important;
            left: auto !important;
            top: auto !important;
            width: 64px !important;
            height: 64px !important;
            min-width: 64px !important;
            max-width: 64px !important;
            z-index: 9999 !important;
            transform: translateY(var(--scroll-bob, 0px)) !important;
            transition: transform 0.08s linear !important;
        }

        div[data-testid="stPopover"] > div,
        div[data-testid="stPopover"] > div > button,
        div[data-testid="stPopover"] [data-testid="stPopoverButton"] {
            width: 64px !important;
            height: 64px !important;
            min-width: 64px !important;
            max-width: 64px !important;
            border-radius: 50% !important;
            padding: 0 !important;
        }

        div[data-testid="stPopover"] > div > button,
        div[data-testid="stPopover"] [data-testid="stPopoverButton"] {
            background: linear-gradient(135deg, #6D4AFF 0%, #E056A0 100%) !important;
            color: #FFFFFF !important;
            border: 2px solid #FFFFFF !important;
            box-shadow: 0 14px 32px rgba(68, 38, 120, 0.28) !important;
            font-size: 1.6rem !important;
        }

        div[data-testid="stPopover"] > div > button:hover,
        div[data-testid="stPopover"] [data-testid="stPopoverButton"]:hover {
            transform: scale(1.06);
            box-shadow: 0 18px 38px rgba(68, 38, 120, 0.36) !important;
        }

        /* ── The chat panel inside the 🤖 popover (app.py `_twin_panel`) ── */
        /* The popover may use the screen's height (above the 🤖 button); everything in it except the
           chat has a fixed size, and the chat takes the rest, so only the chat scrolls. */
        div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) {
            max-height: min(720px, calc(100vh - 116px)) !important;
            overflow-y: auto;
        }
        /* The chat's height is set on its wrapper (Streamlit sizes scrolling containers there). */
        [data-testid="stLayoutWrapper"]:has(> .st-key-twin_chat) {
            --twin-chat-h: clamp(150px, calc(min(720px, 100vh - 116px) - 318px), 440px);
            height: var(--twin-chat-h) !important;
            flex: 0 0 var(--twin-chat-h) !important;
        }
        /* Phones: the header, quick prompts and Chat with Gui each wrap onto two lines. */
        @media (max-width: 640px) {
            [data-testid="stLayoutWrapper"]:has(> .st-key-twin_chat) {
                --twin-chat-h: clamp(140px, calc(min(720px, 100vh - 116px) - 440px), 440px);
            }
        }
        /* The chat itself: a tinted area of its own, the only part that scrolls. */
        .st-key-twin_chat {
            background: linear-gradient(180deg, #F7F3FF 0%, #FBF3F8 100%);
            border: 1px solid rgba(109, 74, 255, 0.16);
            border-radius: 14px;
            padding: 4px 10px !important;
        }
        .st-key-twin_head { min-height: 32px; }
        .st-key-twin_head [data-testid="stMarkdownContainer"] p { margin: 0; font-size: 1.05rem; }
        /* The top bar: quick prompts and the buttons, set apart by a thin line. */
        .st-key-twin_top {
            padding-bottom: 6px;
            border-bottom: 1px solid rgba(24, 24, 27, 0.07);
        }
        /* "Chat with Gui" while the visitor has to wait: still red, just faded. */
        .st-key-call_gui_btn button:disabled {
            background-color: rgb(197, 57, 72) !important;
            border-color: rgb(197, 57, 72) !important;
            color: #FFFFFF !important;
            opacity: 0.42;
            cursor: not-allowed;
        }
        /* The assistant "typing": three bouncing dots, like a messenger. */
        .twin-typing { display: inline-flex; align-items: center; gap: 5px; height: 26px; }
        .twin-typing span {
            width: 8px; height: 8px; border-radius: 50%;
            background: #8E7CC3; opacity: 0.45;
            animation: twin-typing 1.2s infinite ease-in-out;
        }
        .twin-typing span:nth-child(2) { animation-delay: 0.18s; }
        .twin-typing span:nth-child(3) { animation-delay: 0.36s; }
        @keyframes twin-typing {
            0%, 60%, 100% { transform: translateY(0); opacity: 0.45; }
            30% { transform: translateY(-5px); opacity: 1; }
        }
        @media (prefers-reduced-motion: reduce) {
            .twin-typing span { animation: none; opacity: 0.8; }
        }
        </style>
        """
    )
    st.html(
        """
        <script>
        (function() {
            const win = window.parent || window;
            const doc = win.document;
            if (win.__twinScrollBound) {
                if (typeof win.__twinUpdateScrollVars === 'function') {
                    win.__twinUpdateScrollVars();
                }
                return;
            }
            win.__twinScrollBound = true;
            win.__twinUpdateScrollVars = function() {
                const scrollTop = win.scrollY || doc.documentElement.scrollTop || 0;
                const docHeight = Math.max(
                    doc.documentElement.scrollHeight - win.innerHeight,
                    1
                );
                const progress = Math.min(Math.max(scrollTop / docHeight, 0), 1);
                const bob = Math.sin(scrollTop * 0.025) * 6;
                doc.documentElement.style.setProperty('--scroll-progress', progress.toFixed(3));
                doc.documentElement.style.setProperty('--scroll-bob', bob.toFixed(1) + 'px');
            };
            win.addEventListener('scroll', win.__twinUpdateScrollVars, { passive: true });
            win.__twinUpdateScrollVars();
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def render_bottom_space():
    st.html('<div class="bottom-spacer"></div>')
