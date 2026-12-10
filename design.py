import html
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

import streamlit as st

import portfolio_media
import site_content


# ── Domain colour accents ──────────────────────────────────────────────────
DOMAIN_COLORS = {
    "AR & Spatial":        {"bg": "#EEF0FF", "accent": "#4F46E5"},
    "Game Dev":            {"bg": "#FFF0F7", "accent": "#B3266F"},
    "Game Dev & VR":       {"bg": "#FFF0F7", "accent": "#B3266F"},
    "Web & AI":            {"bg": "#F5F3FF", "accent": "#6D28D9"},
    "Mobile & Full-Stack": {"bg": "#F0FDF4", "accent": "#15803D"},
    "Animation & Video":   {"bg": "#FFF7ED", "accent": "#B45309"},
    "Data & Analytics":    {"bg": "#ECFEFF", "accent": "#0E7490"},
}

def _status_parts() -> str:
    """The hero's status line with each " · " part kept on one line (a phone wraps at a dot, not mid-part)."""
    return " · ".join(f'<span class="status-part">{html.escape(part)}</span>'
                      for part in site_content.STATUS_LINE.split(" · "))


def apply_styles():
    st.html(
        """
        <style>
        /* ── 1. Fixed viewport gradient backdrop ─────────────────────────── */
        .stApp {
            background:
                radial-gradient(ellipse 70% 520px at 30% 0%, rgba(234, 226, 248, 0.95), rgba(234, 226, 248, 0) 100%),
                radial-gradient(ellipse 60% 460px at 85% 0%, rgba(246, 223, 233, 0.9), rgba(246, 223, 233, 0) 100%),
                #FBFAF8;
            color: #18181B;
        }

        /* Hide default Streamlit chrome */
        #MainMenu, footer, header[data-testid="stHeader"] {
            visibility: hidden;
        }

        /* Extra outer bottom space so the page can scroll past the board */
        [data-testid="stAppViewContainer"] > .main,
        [data-testid="stMain"] {
            padding: 0 1.5rem 0 1.5rem;
        }

        /* ── 2. The whole width: no board, a wide column with air around it ── */
        .block-container {
            max-width: 1240px;
            padding: 0 2rem 0 2rem !important;
            margin: 0 auto;
        }

        @media (max-width: 768px) {
            [data-testid="stAppViewContainer"] > .main,
            [data-testid="stMain"] {
                padding: 0 0.75rem 0 0.75rem;
            }
            .block-container { padding: 0 0.5rem 0 0.5rem !important; }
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
            padding-bottom: 0.5rem;
        }

        .hero-center { display: flex; flex-direction: column; align-items: center; text-align: center;
                       padding: 4.5rem 0 0 0; }

        .status-pill {
            display: inline-flex;
            align-items: center;
            gap: 6px;
            background: linear-gradient(90deg, #F3F0FF, #FDE8F5);
            color: #18181B;
            border: 1px solid rgba(109, 74, 255, 0.22);
            border-radius: 999px;
            padding: 0.4rem 1rem;
            font-size: 0.98rem;
            font-weight: 600;
            margin-bottom: 1.6rem;
        }
        /* Each part ("12 weeks or longer") stays on one line: a narrow screen wraps at a dot (2026-12-10). */
        .status-part { white-space: nowrap; }
        .status-dot { flex: none; width: 9px; height: 9px; border-radius: 50%; background: #16A34A;
                      box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.18); }

        .main-header {
            font-size: clamp(3rem, 6.4vw, 5.6rem);
            font-weight: 700;
            letter-spacing: -0.04em;
            line-height: 1.0;
            color: #141416;
            margin: 0 0 1rem 0;
        }

        .sub-header { /* purple to pink and back, sliding through the words (the owner's favourite, back 2026-12-02) */
            font-size: clamp(1.2rem, 2vw, 1.5rem);
            font-weight: 650;
            letter-spacing: -0.01em;
            color: #4F35C7; /* if the browser can't clip a background to text */
            background: linear-gradient(90deg, #6D4AFF 0%, #D6448E 50%, #6D4AFF 100%);
            background-size: 200% 100%;
            -webkit-background-clip: text; background-clip: text;
            -webkit-text-fill-color: transparent;
            animation: sub-colours 6s linear infinite;
            margin: 0 0 1.1rem 0;
        }
        @keyframes sub-colours { from { background-position: 0% 0; } to { background-position: -200% 0; } } /* one whole loop: no jump */
        @media (prefers-reduced-motion: reduce) { .sub-header { animation: none; } }

        .sub-header span { white-space: nowrap; }

        .hero-desc {
            font-size: 1.1rem;
            line-height: 1.65;
            color: #52525B;
            max-width: 1100px;  /* three lines on a laptop (owner, 2026-12-02) */
            text-wrap: balance;  /* lines of even length */
            margin: 0 0 1.8rem 0;
        }

        .hero-links { display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 0.7rem 0.8rem; }
        .hero-btn {
            display: inline-flex; align-items: center;
            padding: 0.6rem 1.25rem; border-radius: 12px;
            font-size: 1.05rem; font-weight: 700; text-decoration: none !important;
            transition: transform 0.15s ease, box-shadow 0.15s ease;
        }
        .hero-btn.primary { background: #18181B; color: #FFFFFF !important; }
        .hero-btn.second { background: #FFFFFF; color: #3B2A7A !important; border: 1.5px solid rgba(109, 74, 255, 0.35); }
        button.hero-btn { font-family: inherit; line-height: inherit; cursor: pointer; }
        /* "Email me": a share-style box with the address and Copy. */
        .email-box {
            width: min(460px, calc(100vw - 32px)); box-sizing: border-box; margin: auto;
            border: 1px solid rgba(109, 74, 255, 0.18); border-radius: 20px; padding: 1.3rem 1.4rem 1.4rem;
            background: #FFFFFF; color: #18181B; box-shadow: 0 30px 80px rgba(45, 30, 70, 0.28);
        }
        .email-box::backdrop { background: rgba(24, 24, 27, 0.35); }
        .email-head { display: flex; justify-content: space-between; align-items: center; font-size: 1.2rem; }
        .email-close {
            width: 36px; height: 36px; border: none; border-radius: 50%; background: #F4F4F5;
            color: #27272A; font-size: 1rem; cursor: pointer;
        }
        .email-note { margin: 0.5rem 0 1rem 0; font-size: 1rem; color: #52525B; }
        .email-row {
            display: flex; align-items: center; gap: 8px; padding: 6px 6px 6px 14px;
            border: 1px solid rgba(24, 24, 27, 0.16); border-radius: 14px; background: #F9F7FF;
        }
        .email-text {
            flex: 1 1 auto; min-width: 0; border: none; background: transparent; outline: none;
            font: inherit; font-size: 1.02rem; color: #18181B; text-overflow: ellipsis;
        }
        .email-copy {
            flex: 0 0 auto; min-width: 104px; padding: 0.55rem 1rem; border: none; border-radius: 10px;
            background: #6D4AFF; color: #FFFFFF; font: inherit; font-weight: 700; cursor: pointer;
        }
        @media (max-width: 480px) { /* the whole address, with Copy under it */
            .email-row { flex-wrap: wrap; padding: 10px; }
            .email-text { flex: 1 1 100%; text-align: center; }
            .email-copy { flex: 1 1 100%; }
        }
        .email-copy.done { background: #15803D; }
        .email-copy:focus-visible, .email-close:focus-visible, .email-links a:focus-visible { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 2px; }
        .email-links { display: flex; flex-wrap: wrap; gap: 0.5rem 1.2rem; margin-top: 1rem; font-weight: 600; }
        .email-links a { color: #4F35C7; text-decoration: none; border-radius: 6px; }
        .email-links a:hover { text-decoration: underline; }
        .email-said { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
        .hero-btn:hover { transform: translateY(-2px); box-shadow: 0 8px 20px rgba(24, 24, 27, 0.18); }
        .hero-hint { flex: 1 1 100%; font-size: 1.02rem; color: #52525B; }

        /* ── 5. The aquarium: tech bubbles to drag around, three fish (design.render_hero) ── */
        .tech-playground {
            position: relative;
            width: 100%; margin: 3rem auto 0 auto;
            height: 440px;
            border-radius: 24px;
            overflow: hidden;
            background:
                radial-gradient(ellipse 60% 40% at 30% 0%, rgba(255, 255, 255, 0.75), transparent 70%),
                linear-gradient(180deg, #F3EEFE 0%, #EDE3FA 45%, #F7E3EE 100%);
            border: 1px solid rgba(109, 74, 255, 0.16);
            box-shadow: inset 0 2px 18px rgba(109, 74, 255, 0.07);
            touch-action: none;
            user-select: none;
        }
        .tech-playground::before { /* soft light rays from the top */
            content: ""; position: absolute; inset: -10% -20% 25% -20%; pointer-events: none;
            background: repeating-linear-gradient(105deg, transparent 0 70px, rgba(255, 255, 255, 0.34) 70px 120px, transparent 120px 210px);
            -webkit-mask-image: linear-gradient(180deg, #000 0%, transparent 100%);
            mask-image: linear-gradient(180deg, #000 0%, transparent 100%);
            animation: aq-rays 18s ease-in-out infinite alternate;
        }
        @keyframes aq-rays { from { transform: translateX(-30px); opacity: 0.75; } to { transform: translateX(30px); opacity: 1; } }
        .aq-back { position: absolute; inset: 0; pointer-events: none; }
        .aq-sand { position: absolute; left: 0; right: 0; bottom: 0; width: 100%; height: 44px; pointer-events: none; }
        .aq-plant {
            position: absolute; bottom: 14px; left: var(--x); height: var(--h); width: auto; pointer-events: none;
            transform-origin: 50% 100%; animation: aq-sway var(--t) ease-in-out infinite alternate;
        }
        @keyframes aq-sway { from { transform: rotate(-3deg); } to { transform: rotate(3deg); } }
        .aq-fish {
            position: absolute; left: 0; top: 0; width: var(--w); pointer-events: none;
            will-change: transform; opacity: 0; transition: opacity 0.6s ease;
        }
        .aq-fish svg { display: block; width: 100%; height: auto; transition: transform 0.6s ease; }
        .aq-fish .tail { transform-box: fill-box; transform-origin: 100% 50%; animation: aq-tail 1.3s ease-in-out infinite alternate; }
        @keyframes aq-tail { from { transform: rotate(-9deg); } to { transform: rotate(9deg); } }
        .tech-playground.live .aq-fish { opacity: 1; }
        .tech-playground.paused::before, .tech-playground.paused .aq-plant,
        .tech-playground.paused .aq-fish .tail { animation-play-state: paused; }
        @media (prefers-reduced-motion: reduce) {
            .tech-playground::before, .aq-plant, .aq-fish .tail { animation: none; }
        }
        .tech-bubble {
            position: absolute;
            left: 0; top: 0;
            width: var(--d); height: var(--d);
            border-radius: 50%;
            display: flex; align-items: center; justify-content: center;
            text-align: center;
            font-size: 0.98rem; font-weight: 700; line-height: 1.15;
            border: 1.5px solid transparent;
            box-shadow: 0 8px 18px rgba(45, 30, 70, 0.12), inset 0 -6px 12px rgba(0, 0, 0, 0.04),
                        inset 0 6px 12px rgba(255, 255, 255, 0.7);
            cursor: grab;
            will-change: transform;
            opacity: 0;
            transition: box-shadow 0.15s ease, opacity 0.4s ease;
        }
        .tech-playground.live .tech-bubble { opacity: 1; }
        .tech-bubble:hover { box-shadow: 0 12px 26px rgba(45, 30, 70, 0.18), inset 0 6px 12px rgba(255, 255, 255, 0.7); }
        .tech-bubble.dragging { cursor: grabbing; z-index: 2; box-shadow: 0 16px 34px rgba(45, 30, 70, 0.24); }
        .playground-hint {
            position: absolute; left: 14px; bottom: 10px;
            font-size: 0.85rem; font-weight: 600; color: #5E5288;
            pointer-events: none; transition: opacity 0.4s ease; z-index: 3;
        }
        .tech-playground.touched .playground-hint { opacity: 0; }
        /* Fish food: a bowl on the page under the tank's corner; a pinch, pellets that sink, fish that eat them */
        .aq-shelf { display: flex; justify-content: flex-end; margin-top: 10px; }
        .aq-bowl {
            display: inline-flex; align-items: center; gap: 0.5rem;
            padding: 4px 16px 4px 8px; border-radius: 999px; cursor: pointer;
            background: #FFFFFF; border: 1px solid rgba(109, 74, 255, 0.18);
            font: inherit; font-size: 0.9rem; font-weight: 600; color: #5E5288;
            transition: border-color 0.2s ease, box-shadow 0.2s ease, background 0.2s ease;
        }
        .aq-bowl:hover { border-color: rgba(109, 74, 255, 0.4); }
        .aq-bowl:focus-visible { outline: 2px solid #6D4AFF; outline-offset: 2px; }
        .aq-bowl[aria-pressed="true"] { background: #FFF3E8; border-color: #F2994A; box-shadow: 0 0 0 4px rgba(242, 153, 74, 0.2); }
        .aq-bowl-art { display: block; width: 46px; height: 32px; }
        .aq-bowl-art svg { display: block; width: 100%; height: 100%; }
        .aq-pellet, .aq-pinch i {
            position: absolute; left: 0; top: 0; width: 7px; height: 7px; border-radius: 50%;
            background: #F2994A; box-shadow: inset -1px -1px 0 #D9783A; pointer-events: none;
            transition: opacity 0.8s ease;
        }
        .aq-pellet.gone { opacity: 0; }
        .aq-pinch { position: absolute; left: 0; top: 0; width: 0; height: 0; pointer-events: none; opacity: 0; z-index: 4; }
        .aq-pinch i:nth-child(1) { left: -6px; top: -2px; } .aq-pinch i:nth-child(2) { left: 1px; top: -5px; }
        .aq-pinch i:nth-child(3) { left: 0; top: 2px; }
        .aq-puff {
            position: absolute; left: 0; top: 0; width: 8px; height: 8px; border-radius: 50%; pointer-events: none;
            border: 1.5px solid rgba(255, 255, 255, 0.95); animation: aq-puff 0.9s ease-out forwards;
        }
        @keyframes aq-puff { to { transform: translateY(-22px) scale(1.4); opacity: 0; } }
        .aq-pellet.eating { transition: none; }
        @media (hover: hover) { .tech-playground.feeding { cursor: none; } }

        @media (max-width: 900px) {
            .hero-center { padding-top: 2.5rem; }
            .tech-playground { height: 360px; margin-top: 2rem; }
        }
        @media (max-width: 640px) { /* smaller, so the projects come sooner */
            .tech-playground { height: 290px; }
            .tech-bubble { width: calc(var(--d) * 0.7); height: calc(var(--d) * 0.7); font-size: 0.72rem; }
            .aq-sand { height: 32px; }
            .aq-plant { bottom: 10px; height: calc(var(--h) * 0.65); }
            .aq-plant[data-phone="hide"], .aq-fish[data-phone="hide"] { display: none; }
            .aq-fish { width: calc(var(--w) * 0.7); }
        }

        /* ── 6. Stat cards row ───────────────────────────────────────────── */
        .stat-row {
            display: grid; grid-template-columns: repeat(4, minmax(0, 1fr));
            margin-top: 3.5rem; border-top: 1px solid rgba(24, 24, 27, 0.09); border-bottom: 1px solid rgba(24, 24, 27, 0.09);
        }
        .stat-card { padding: 1.5rem 1rem; text-align: center; }
        .stat-card + .stat-card { border-left: 1px solid rgba(24, 24, 27, 0.09); }
        .stat-number { font-size: 2.3rem; font-weight: 700; letter-spacing: -0.03em; color: #18181B; line-height: 1.1; }
        .stat-label { font-size: 0.98rem; font-weight: 500; color: #52525B; margin-top: 4px; }
        @media (max-width: 768px) {
            .stat-row { grid-template-columns: repeat(2, minmax(0, 1fr)); margin-top: 2rem; }
            .stat-card { padding: 1.1rem 0.5rem; }
            .stat-card:nth-child(3) { border-left: none; }
            .stat-card:nth-child(n+3) { border-top: 1px solid rgba(24, 24, 27, 0.09); }
            .stat-number { font-size: 1.8rem; }
        }

        /* ── Sections: a big plain heading, then the content ──────────────── */
        /* A link to a section lands its small label about 40 px under the top bar (the padding is the gap above). */
        /* The same gap above every section (owner, 2026-12-06): nothing above a section leaves extra space at its bottom. */
        .sec { padding: 12.5rem 0 1.6rem 0; scroll-margin-top: -5.25rem; }
        [data-testid="stElementContainer"]:has(.js-only) { margin-bottom: -1rem; }  /* takes back its 1rem gap; its fixed parts still show */
        .sec-eyebrow { font-size: 1.2rem; font-weight: 700; color: #4F35C7; margin-bottom: 0.6rem; }  /* a bit larger (owner, 2026-12-06) */
        .sec-title { font-size: clamp(2.1rem, 3.6vw, 3.1rem); font-weight: 700; letter-spacing: -0.035em;
                     line-height: 1.08; color: #141416; margin: 0 0 0.8rem 0; }
        .sec-text { font-size: 1.15rem; line-height: 1.6; color: #52525B; max-width: 640px; margin: 0; }
        @media (max-width: 768px) { .sec { padding-top: 7rem; scroll-margin-top: -1rem; } }

        /* ── The bar at the top ───────────────────────────────────────────── */
        /* It stays at the top while the page scrolls: clear at the top, frosted once the page moves (_NAV_JS). */
        .site-nav {
            position: fixed; top: 0; left: 0; right: var(--nav-scrollbar, 0px); z-index: 100;
            transition: background-color 0.25s ease, box-shadow 0.25s ease;
        }
        .site-nav.scrolled {
            background-color: rgba(251, 250, 248, 0.84);
            -webkit-backdrop-filter: saturate(1.3) blur(14px); backdrop-filter: saturate(1.3) blur(14px);
            box-shadow: 0 1px 0 rgba(24, 24, 27, 0.08);
        }
        .nav-inner { /* lined up with the page column: 1,176 px wide, and the same side margins below that */
            box-sizing: content-box; max-width: 1176px; margin: 0 auto; padding: 1rem 3.5rem;
            display: flex; align-items: center; justify-content: space-between; gap: 1rem;
        }
        .nav-space { height: 76px; }
        @media (max-width: 768px) { .nav-inner { padding: 0.8rem 1.25rem; } .nav-space { height: 68px; } }
        .site-nav .brand { font-size: 1.4rem; font-weight: 700; letter-spacing: -0.02em; color: #18181B !important;
                           text-decoration: none !important; }
        .site-nav .links { display: flex; gap: 2rem; }
        .site-nav .links a { color: #27272A !important; font-weight: 500; text-decoration: none !important; }
        .site-nav .links a:hover { color: #4F35C7 !important; }
        .site-nav .hero-btn { padding: 0.45rem 1rem; font-size: 0.98rem; }
        .nav-actions { display: flex; align-items: center; gap: 0.6rem; }
        /* "Link copied": a small note at the bottom of the screen for a few seconds (_SHARE_JS) */
        .share-toast {
            position: fixed; left: 50%; bottom: 32px; z-index: 1000; pointer-events: none;
            transform: translate(-50%, 16px); opacity: 0; transition: opacity 0.2s ease, transform 0.2s ease;
            background: #18181B; color: #FFFFFF; border-radius: 12px; padding: 0.7rem 1.15rem;
            font-size: 0.98rem; font-weight: 600; box-shadow: 0 12px 30px rgba(24, 24, 27, 0.22);
            max-width: calc(100vw - 32px); white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
        }
        .share-toast.show { opacity: 1; transform: translate(-50%, 0); }
        .share-toast:empty { display: none; }
        @media (prefers-reduced-motion: reduce) { .share-toast { transition: none; } }
        @media (max-width: 640px) { .site-nav .links { display: none; } }

        /* ── Footer: a grey box across the whole width ─────────────────────── */
        [data-testid="stMain"] { overflow-x: hidden; }
        .site-foot {
            width: 100vw; margin: 9rem 0 0 calc(50% - 50vw); background: #EDEBEF; color: #3F3F46;
            padding: 4.5rem max(2rem, calc(50vw - 590px)) 7.5rem max(2rem, calc(50vw - 590px)); box-sizing: border-box;
        }
        .foot-brand {
            display: inline-block; padding: 0.45rem 0.9rem; border-radius: 10px; background: #DCD3FB;
            color: #18181B; font-weight: 700; font-size: 1.15rem; letter-spacing: -0.02em;
        }
        .foot-cols { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 2rem; margin: 3rem 0 3.2rem 0; }
        .foot-cols h4 { font-size: 1rem !important; font-weight: 700; color: #18181B; margin: 0 0 1rem 0 !important; padding: 0 !important; }
        .foot-cols a, .foot-cols span, .foot-cols button {
            display: block; margin: 0 0 0.7rem 0; padding: 0; border: none; background: none; font: inherit; font-size: 1rem;
            color: #3F3F46 !important; text-decoration: none !important; text-align: left; cursor: pointer;
        }
        .foot-cols span { cursor: default; }
        .foot-cols a:hover, .foot-cols button:hover { color: #4F35C7 !important; }
        .foot-note { font-size: 0.95rem; line-height: 1.6; color: #52525B; max-width: 900px; margin: 0 0 1rem 0; }
        .foot-copy { font-size: 0.95rem; color: #3F3F46; margin: 0; }
        @media (max-width: 768px) {
            .site-foot { margin-top: 6rem; padding: 3rem 1.25rem 7.5rem 1.25rem; }
            .foot-cols { grid-template-columns: repeat(2, minmax(0, 1fr)); }
        }

        /* ── 7. High-contrast tabs ───────────────────────────────────────── */
        .stTabs [data-baseweb="tab-list"] {
            gap: 2rem;
            border-bottom: 1px solid rgba(24, 24, 27, 0.10);
        }

        [data-testid="stTab"],
        [data-testid="stTab"] p {
            font-size: 1.18rem !important;
            font-weight: 700;
            color: #52525B;
            padding-bottom: 0.7rem;
        }

        [data-testid="stTab"][aria-selected="true"],
        [data-testid="stTab"][aria-selected="true"] p {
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

        /* ── 9. Project tags (big rows and compact cards) ──────────────────── */
        .hero-btn:focus-visible { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 2px; }
        .proj-domain-tag {
            display: inline-block;
            font-size: 0.88rem;
            font-weight: 700;
            padding: 2px 10px;
            border-radius: 999px;
        }
        /* ── 9b. Big project rows (Milestone 4): a preview box beside the text, sides swapping ── */
        [class*="st-key-feat_"] { margin: 1.6rem 0 7rem 0; }
        [class*="st-key-feat_"] [data-testid="stHorizontalBlock"] { gap: 5.5rem; }
        .feat-box, [class*="st-key-feat_"] video, [class*="st-key-feat_"] img {
            width: 100%; aspect-ratio: 16 / 10; border-radius: 20px; overflow: hidden;
            box-shadow: 0 22px 50px rgba(38, 28, 56, 0.12), 0 2px 6px rgba(38, 28, 56, 0.05);
            border: 1px solid rgba(24, 24, 27, 0.06); background: #F4F1FA; object-fit: cover; display: block;
        }
        [class*="st-key-feat_"] video, [class*="st-key-panel_"] video {
            object-fit: contain !important; background: linear-gradient(135deg, #EFE9FB 0%, #F7EEF4 55%, #F9F1F0 100%) !important;
            padding: 4% 0; box-sizing: border-box;  /* a tall phone recording floats in the middle */
        }
        /* A tall phone recording: the box takes the phone's shape (rounded, a thin dark frame) and the video fills it */
        [class*="st-key-phoneloop_"] video {
            width: auto !important; height: min(560px, 68vh) !important; max-width: 100%; aspect-ratio: 9 / 19.5 !important;
            margin: 0 auto; display: block; object-fit: cover !important; padding: 0 !important;
            background: #0B0B0F !important; border-radius: 34px !important; border: 7px solid #18181B !important;
            box-shadow: 0 24px 54px rgba(38, 28, 56, 0.20), 0 2px 6px rgba(38, 28, 56, 0.08) !important;
        }
        /* Phone screenshots (owner, 2026-12-06): in a project's showcase, one at a time with < > (.phone-car), each whole
           in a thin dark phone frame on the soft background; a card shows none of them. */
        /* Taller than the usual 16:10 box, so the screen is big enough to read (owner, 2026-12-06) */
        .phone-car, [class*="st-key-panel_"] .phone-car { aspect-ratio: auto !important; height: min(680px, 74vh); }
        @media (max-width: 640px) { .phone-car, [class*="st-key-panel_"] .phone-car { height: min(560px, 68vh); } }
        .phone-car { position: relative; display: flex !important; align-items: center; justify-content: center;
            padding: 22px 0 44px 0; box-sizing: border-box; background: linear-gradient(135deg, #EFE9FB 0%, #F7EEF4 55%, #F9F1F0 100%) !important; }
        .phone-car .car-view { height: 100%; display: flex; justify-content: center; }
        .phone-car .car-shot, [class*="st-key-panel_"] .phone-car .car-shot, [class*="st-key-feat_"] .phone-car .car-shot {
            height: 100% !important; width: auto !important; aspect-ratio: auto !important; object-fit: contain !important;
            border-radius: 16px !important; border: 3px solid #18181B !important; background: #fff; display: block;
            box-shadow: 0 12px 28px rgba(38, 28, 56, 0.18) !important; padding: 0 !important; }
        .phone-car .car-shot[hidden] { display: none !important; }
        .car-nav { position: absolute; top: 46%; transform: translateY(-50%); width: 44px; height: 44px; border-radius: 50%;
            border: 1px solid rgba(24, 24, 27, 0.08); background: rgba(255, 255, 255, 0.92); color: #4F35C7; font-size: 26px;
            line-height: 1; cursor: pointer; box-shadow: 0 6px 16px rgba(38, 28, 56, 0.14); display: grid; place-items: center; padding: 0 0 3px 0; }
        .car-nav:hover:not(:disabled) { background: #fff; color: #6D4AFF; }
        .car-nav:disabled { opacity: 0.35; cursor: default; }
        .car-nav:focus-visible { outline: 2px solid #6D4AFF; outline-offset: 2px; }
        .car-prev { left: 6%; } .car-next { right: 6%; }
        .car-count { position: absolute; bottom: 3%; left: 0; right: 0; text-align: center; font-size: 0.9rem; font-weight: 600; color: #52525B; }
        /* Wide pictures (owner, 2026-12-08): the 16:10 box, each picture whole and as wide as the box, < > in the
           bar above it on both sides of the caption (owner: the bar on top), so they never cover the picture */
        .wide-car, [class*="st-key-panel_"] .wide-car { position: relative; aspect-ratio: 16 / 10; display: flex !important;
            flex-direction: column; padding: 60px 12px 12px 12px; box-sizing: border-box;
            background: linear-gradient(135deg, #EFE9FB 0%, #F7EEF4 55%, #F9F1F0 100%) !important; }
        .wide-car .car-view { flex: 1; min-height: 0; display: flex; align-items: center; justify-content: center; }
        .wide-car .car-shot, [class*="st-key-panel_"] .wide-car .car-shot, [class*="st-key-feat_"] .wide-car .car-shot {
            max-width: 100% !important; max-height: 100% !important; width: auto !important; height: auto !important;
            aspect-ratio: auto !important; object-fit: contain !important; border-radius: 10px !important; display: block;
            border: 1px solid rgba(24, 24, 27, 0.10) !important; box-shadow: 0 10px 24px rgba(38, 28, 56, 0.16) !important; }
        .wide-car .car-shot[hidden] { display: none !important; }
        .wide-car .car-nav { top: 9px; bottom: auto; transform: none; width: 40px; height: 40px; font-size: 24px; }
        .wide-car .car-prev { left: 12px; } .wide-car .car-next { right: 12px; }
        .wide-car .car-count { top: 19px; bottom: auto; left: 60px; right: 60px; }
        /* Tap to enlarge (owner, 2026-12-08): a picture of a box, big over the page on a dark background */
        .car-zoom { cursor: zoom-in; }
        .car-zoom:focus-visible { outline: 3px solid #6D4AFF !important; outline-offset: 3px; }
        .car-big { position: fixed; inset: 0; z-index: 2147483000; background: rgba(12, 10, 18, 0.93);
            display: flex; align-items: center; justify-content: center; padding: 60px 84px 28px 84px; box-sizing: border-box; }
        .car-big img { max-width: 100%; max-height: 100%; object-fit: contain; border-radius: 8px; display: block;
            box-shadow: 0 20px 60px rgba(0, 0, 0, 0.5); background: #fff; }
        .car-big-cap { position: absolute; top: 20px; left: 84px; right: 84px; text-align: center; color: #fff;
            font-size: 0.95rem; font-weight: 600; }
        .car-big button { position: absolute; width: 48px; height: 48px; border-radius: 50%; cursor: pointer; color: #fff;
            border: 1.5px solid rgba(255, 255, 255, 0.7); background: rgba(24, 24, 27, 0.6); font-size: 28px; line-height: 1;
            display: grid; place-items: center; padding: 0 0 3px 0; box-shadow: 0 2px 10px rgba(0, 0, 0, 0.35); }
        .car-big button:hover:not(:disabled) { background: rgba(109, 74, 255, 0.9); }
        .car-big button:disabled { opacity: 0.3; cursor: default; }
        .car-big button:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
        .car-big-prev { left: 18px; top: 50%; transform: translateY(-50%); }
        .car-big-next { right: 18px; top: 50%; transform: translateY(-50%); }
        .car-big-close { right: 18px; top: 10px; width: 42px !important; height: 42px !important; font-size: 26px !important; }
        @media (max-width: 640px) {  /* phones: the picture uses the whole width, < > under it */
            .car-big { padding: 56px 8px 76px 8px; } .car-big-cap { left: 12px; right: 60px; text-align: left; top: 22px; }
            .car-big-prev, .car-big-next { top: auto; bottom: 14px; transform: none; }
            .car-big-prev { left: calc(50% - 60px); } .car-big-next { right: calc(50% - 60px); } }
        @media (max-width: 640px) { .wide-car, [class*="st-key-panel_"] .wide-car { padding: 52px 8px 8px 8px; }
            .wide-car .car-nav { width: 36px; height: 36px; font-size: 22px; top: 7px; } .wide-car .car-count { font-size: 0.8rem; top: 16px; } }
        /* A wide recording fills its box edge to edge: no light frame around it (owner, 2026-12-06) */
        [class*="st-key-wideloop_"] video { object-fit: cover !important; padding: 0 !important; background: #0B0B0F !important; }
        [class*="st-key-panel_"] [class*="st-key-phoneloop_"] video { height: min(520px, 62vh) !important; }
        @media (max-width: 640px) { [class*="st-key-phoneloop_"] video { height: min(480px, 62vh) !important; border-radius: 28px !important; } }
        video:fullscreen { object-fit: contain !important; border: 0 !important; border-radius: 0 !important; padding: 0 !important; background: #000 !important; cursor: auto; }
        .feat-empty {
            display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.9rem;
            background: linear-gradient(135deg, #EFE9FB 0%, #F7EEF4 55%, #F9F1F0 100%);
        }
        .feat-play {
            width: 64px; height: 64px; border-radius: 50%; background: rgba(255, 255, 255, 0.85);
            box-shadow: 0 8px 22px rgba(79, 53, 199, 0.16); position: relative;
        }
        .feat-play::after {
            content: ""; position: absolute; left: 26px; top: 21px;
            border-left: 17px solid #6D4AFF; border-top: 11px solid transparent; border-bottom: 11px solid transparent;
        }
        .feat-soon { font-size: 0.95rem; font-weight: 600; color: #71717A; letter-spacing: 0.01em; }
        .feat-text { display: flex; flex-direction: column; align-items: flex-start; container-type: inline-size; }
        .feat-title { font-size: clamp(1.8rem, 2.6vw, 2.35rem) !important; font-weight: 700 !important;
                      letter-spacing: -0.03em; line-height: 1.15 !important; color: #18181B;
                      margin: 0.8rem 0 0.6rem 0 !important; padding: 0 !important; }
        /* A long title stays on one line (owner, 2026-12-06): it shrinks with its column (cqi) instead of wrapping. */
        .feat-title.long { white-space: nowrap; font-size: min(clamp(1.8rem, 2.6vw, 2.35rem), 7.3cqi) !important; }
        .feat-summary { font-size: 1.12rem; color: #52525B; line-height: 1.6; margin: 0 0 1.1rem 0; }
        .feat-row-item { width: 100%; padding: 0.95rem 0; border-top: 1px solid rgba(24, 24, 27, 0.09);
                         display: grid; grid-template-columns: 7.2rem minmax(0, 1fr); gap: 1rem; }
        .feat-label { font-size: 0.82rem; font-weight: 700; color: #71717A; text-transform: uppercase;
                      letter-spacing: 0.06em; padding-top: 0.2rem; }
        .feat-part, .feat-tools { margin: 0; font-size: 1.02rem; color: #27272A; line-height: 1.6;
                                  white-space: pre-line; overflow-wrap: anywhere; }
        .feat-tools span { white-space: nowrap; }
        .feat-links { width: 100%; display: flex; flex-wrap: wrap; gap: 1.4rem; padding-top: 1rem;
                      border-top: 1px solid rgba(24, 24, 27, 0.09); }
        .feat-link { font-size: 1.02rem; font-weight: 700; color: #4F35C7 !important; text-decoration: none !important; }
        .feat-link:hover { text-decoration: underline !important; }
        .feat-link:focus-visible { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 3px; border-radius: 4px; }
        @media (max-width: 640px) {  /* phones: the box on top, the text under it, whichever side it had */
            [class*="st-key-feat_flip_"] [data-testid="stColumn"]:last-child { order: -1; }
            [class*="st-key-feat_"] [data-testid="stHorizontalBlock"] { gap: 1.4rem; }
            [class*="st-key-feat_"] { margin-bottom: 3rem; }
            .feat-row-item { grid-template-columns: 1fr; gap: 0.3rem; }
        }

        /* The Digital Twin Bot's box: a small chat that types itself */
        .tw-box { background: linear-gradient(160deg, #F3EEFC 0%, #FAF3F7 100%); display: flex; flex-direction: column; }
        .tw-head { display: flex; align-items: center; gap: 0.5rem; padding: 0.9rem 1.2rem; font-weight: 700; font-size: 0.98rem;
                   color: #18181B; background: rgba(255, 255, 255, 0.7); border-bottom: 1px solid rgba(24, 24, 27, 0.06); }
        .tw-dot { width: 9px; height: 9px; border-radius: 50%; background: #22C55E; box-shadow: 0 0 0 3px rgba(34, 197, 94, 0.18); }
        .tw-sub { font-weight: 500; color: #71717A; font-size: 0.85rem; margin-left: auto; }
        .tw-list { flex: 1; display: flex; flex-direction: column; justify-content: flex-end; gap: 0.6rem;
                   padding: 1.1rem 1.2rem 1.3rem 1.2rem; overflow: hidden; }
        .tw-msg { max-width: 82%; padding: 0.6rem 0.9rem; border-radius: 16px; font-size: 0.98rem; line-height: 1.45; }
        .tw-q { align-self: flex-end; background: #6D4AFF; color: #FFFFFF; border-bottom-right-radius: 5px; min-height: 2.6em; }
        .tw-a { align-self: flex-start; background: #FFFFFF; color: #27272A; border-bottom-left-radius: 5px;
                box-shadow: 0 2px 8px rgba(38, 28, 56, 0.06); }
        .tw-in { animation: tw-in 0.35s ease both; }
        @keyframes tw-in { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
        .tw-typing { display: flex; gap: 5px; padding: 0.85rem 1rem; }
        .tw-typing span { width: 7px; height: 7px; border-radius: 50%; background: #A1A1AA; animation: tw-blink 1.2s infinite; }
        .tw-typing span:nth-child(2) { animation-delay: 0.2s; }
        .tw-typing span:nth-child(3) { animation-delay: 0.4s; }
        @keyframes tw-blink { 0%, 80%, 100% { opacity: 0.3; } 40% { opacity: 1; } }
        @media (max-width: 640px) { .tw-msg { font-size: 0.9rem; } .tw-sub { display: none; } }

        /* "More projects": compact cards, three in a row */
        .more-title { font-size: 1.7rem !important; font-weight: 700; letter-spacing: -0.02em; margin: 0.6rem 0 0.2rem 0 !important; padding: 0 !important; }
        [class*="st-key-mini_"] {
            border-radius: 18px; border: 1px solid rgba(24, 24, 27, 0.06); background: #F4F2F7; padding: 1.4rem 1.3rem 1.3rem 1.3rem;
            gap: 0.8rem !important; transition: box-shadow 0.2s ease, border-color 0.2s ease;
        }
        [class*="st-key-mini_"]:hover { border-color: rgba(109, 74, 255, 0.22); box-shadow: 0 14px 36px rgba(38, 28, 56, 0.07); }
        [class*="st-key-mini_"] img { width: 100%; aspect-ratio: 16 / 9; border-radius: 12px; object-fit: cover; display: block; }
        .mini-card { padding: 0; }
        .mini-title { font-size: 1.2rem !important; font-weight: 700 !important; letter-spacing: -0.015em; line-height: 1.25 !important;
                      color: #18181B; margin: 0.6rem 0 0.35rem 0 !important; padding: 0 !important; }
        .mini-line { font-size: 0.98rem; color: #52525B; line-height: 1.5; margin: 0 0 0.6rem 0; }
        .mini-links { display: flex; flex-wrap: wrap; align-items: center; gap: 1.2rem; }
        .mini-link { font-size: 0.95rem; font-weight: 700; color: #4F35C7 !important; text-decoration: none !important; }
        .mini-link:hover { text-decoration: underline !important; }
        [class*="st-key-mini_"] { position: relative; cursor: pointer; }
        [class*="st-key-mini_"] [class*="st-key-open_"], [class*="st-key-mini_"] [class*="st-key-open_"] * { position: static !important; }
        [class*="st-key-mini_"] [class*="st-key-open_"] { height: 0; margin: 0 !important; overflow: visible; }
        [class*="st-key-mini_"] [class*="st-key-open_"] button {
            position: absolute !important; inset: 0; width: 100%; height: 100%; opacity: 0; z-index: 1; cursor: pointer; }
        [class*="st-key-mini_"]:has(button:focus-visible) { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 3px; }
        .mini-link { position: relative; z-index: 2; }
        .mini-more { font-size: 0.95rem; font-weight: 700; color: #6D4AFF; }
        /* The fourth card, "+N more projects" (only past three cards): opens the panel with < > */
        [class*="st-key-mini_more"] { background: #FFFFFF; border: 1px dashed rgba(109, 74, 255, 0.32); }
        .more-card .mini-title { margin: 0 0 0.5rem 0 !important; }
        .more-card .mini-links { justify-content: center; }
        .more-mark { width: 56px; height: 56px; margin: 0 auto 0.9rem; border-radius: 50%; display: grid; place-items: center;
            color: #6D4AFF; background: #F1ECFF; transition: transform .25s ease; }
        /* Two cards stacked, drawn with borders (st.html drops inline drawings). */
        .more-mark span { position: relative; width: 16px; height: 16px; margin: 5px 5px 0 0; border: 2px solid currentColor; border-radius: 4px; }
        .more-mark span::after { content: ""; position: absolute; top: -7px; right: -7px; width: 16px; height: 16px;
            border-top: 2px solid currentColor; border-right: 2px solid currentColor; border-radius: 0 5px 0 0; }
        [class*="st-key-mini_more"]:hover .more-mark { transform: translateY(-2px) scale(1.05); }
        /* The "+N more projects" card: its words in the middle of the card, across and down (owner, 2026-12-06). */
        [class*="st-key-mini_more"] { justify-content: center; }
        .more-card { text-align: center; }
        /* The < > row on top of the "more projects" panel */
        .st-key-morenav { gap: 1.1rem !important; margin-bottom: 0.4rem; }
        .st-key-morenav button { width: 44px; height: 44px; min-height: 44px; border-radius: 50%; padding: 0;
            border: 1px solid #E4E4E7; background: #FFFFFF; color: #18181B; font-size: 1.5rem; line-height: 1; }
        .st-key-morenav button:hover:not(:disabled) { border-color: #6D4AFF; color: #4F35C7; background: #F4F1FF; }
        .st-key-morenav button p { font-size: 1.7rem !important; line-height: 1 !important; margin: -3px 0 0 0 !important; }
        .st-key-morenav button:disabled { opacity: 0.35; }
        .more-step { font-size: 0.95rem; font-weight: 600; color: #52525B; min-width: 4.5rem; text-align: center; }
        div:has(> [role="dialog"] .st-key-morenav) { width: min(1440px, calc(100vw - 4rem)) !important; max-width: none !important; }  /* the panel's frame (owner, 2026-12-07: a bit bigger) */
        [role="dialog"]:has(.st-key-morenav) { width: 100%; max-width: none; }
        /* The panel of a "More projects" card: the showcase on top, the details under it */
        [class*="st-key-panel_"] .feat-box, [class*="st-key-panel_"] video, [class*="st-key-panel_"] img {
            width: 100%; aspect-ratio: 16 / 10; border-radius: 16px; object-fit: cover;
            box-shadow: 0 14px 34px rgba(38, 28, 56, 0.10); border: 1px solid rgba(24, 24, 27, 0.06); }
        /* Pictures keep their own shape, never cut (2026-12-08: the Tableau charts lost their edges in 16:10) */
        [class*="st-key-panel_"] img { aspect-ratio: auto; height: auto; object-fit: contain; }
        [class*="st-key-panel_"] { padding: 1.2rem 2rem 1.6rem 0.6rem; }  /* more room on the right (owner, 2026-12-07) */
        [class*="st-key-panel_"] [data-testid="stHorizontalBlock"] { gap: 4rem; }
        [class*="st-key-panel_"] .feat-box, [class*="st-key-panel_"] video, [class*="st-key-panel_"] img { border-radius: 20px; }
        div:has(> [role="dialog"] [class*="st-key-panel_"]) { width: min(1440px, calc(100vw - 4rem)) !important; max-width: none !important; }  /* the panel's frame (owner, 2026-12-07: a bit bigger) */
        [role="dialog"]:has([class*="st-key-panel_"]) { width: 100%; max-width: none; }
        /* A long name in the panel wraps instead of running to the panel's edge (owner, 2026-12-07) */
        [class*="st-key-panel_"] .feat-title.long { white-space: normal; font-size: clamp(1.6rem, 2.2vw, 2.1rem) !important; }
        /* In the panel, each detail sits under its label (like a list of short entries), roomier */
        [class*="st-key-panel_"] .feat-text { padding-top: 1.1rem; }  /* a little below the showcase's top edge */
        [class*="st-key-panel_"] .proj-domain-tag { margin-bottom: 1.3rem; }
        [class*="st-key-panel_"] .feat-summary { font-size: 1.15rem; line-height: 1.65; margin-bottom: 1.4rem; }
        [class*="st-key-panel_"] .feat-row-item { grid-template-columns: 1fr; gap: 0.55rem; padding: 1.15rem 0; }
        [class*="st-key-panel_"] .feat-links { padding-top: 1.2rem; }
        @media (max-width: 640px) {
            div:has(> [role="dialog"] .st-key-morenav), div:has(> [role="dialog"] [class*="st-key-panel_"]) {
                width: calc(100vw - 1rem) !important; }
            [class*="st-key-panel_"] { padding: 0.4rem 0 1rem 0; }
            [class*="st-key-panel_"] [data-testid="stHorizontalBlock"] { gap: 1.6rem; }
            [class*="st-key-panel_"] .feat-text { padding-top: 0; }
        }
        .mini-link:focus-visible { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 3px; border-radius: 4px; }

        /* Resume cards: the project cards' look, the bottom rows level with each other */
        [class*="st-key-cvcard_"] {
            border-radius: 20px; border: 1px solid rgba(24, 24, 27, 0.06); background: #F4F2F7;
            padding: 1.9rem 2rem 1.6rem 2rem; gap: 0 !important;
            transition: box-shadow 0.2s ease, border-color 0.2s ease;
        }
        [class*="st-key-cvcard_"]:hover { border-color: rgba(109, 74, 255, 0.22); box-shadow: 0 14px 36px rgba(38, 28, 56, 0.07); }
        .cv-label { font-size: 0.85rem; font-weight: 700; color: #71717A; text-transform: uppercase; letter-spacing: 0.06em; margin-bottom: 0.5rem; }
        .cv-card h3 { font-size: 1.5rem !important; font-weight: 700; letter-spacing: -0.02em; margin: 0 0 0.5rem 0 !important; padding: 0 !important; color: #18181B; }
        .cv-card p { margin: 0 0 1.4rem 0; font-size: 1.05rem; color: #52525B; line-height: 1.55; min-height: 3.1em; }
        /* Long text justified, both edges straight (owner, 2026-12-06); only the wide text: narrow cards got big word gaps. */
        .feat-summary, .feat-part { text-align: justify; text-justify: inter-word; hyphens: auto; -webkit-hyphens: auto; }
        .cv-foot, [class*="st-key-cvfoot_"] { border-top: 1px solid rgba(24, 24, 27, 0.09); padding-top: 1.1rem; min-height: 3.6rem; }
        [class*="st-key-cvfoot_"] button { font-size: 1.02rem; padding: 0.5rem 1.2rem; }
        .cv-soon { display: flex; align-items: center; gap: 0.55rem; font-size: 1rem; font-weight: 600; color: #71717A; }
        .cv-dot { width: 8px; height: 8px; border-radius: 50%; background: #C4B5FD; }
        .in-progress {
            display: flex; align-items: center; gap: 1.4rem; max-width: 820px; margin-top: 0.4rem;
            padding: 1.8rem 2rem; border: 1.5px dashed rgba(109, 74, 255, 0.35); border-radius: 20px; background: #F7F5FC;
        }
        .in-progress .badge {
            flex: 0 0 auto; padding: 0.3rem 0.8rem; border-radius: 999px; background: #FFFFFF;
            border: 1px solid rgba(109, 74, 255, 0.3); color: #4F35C7; font-weight: 700; font-size: 0.95rem;
        }
        .in-progress p { margin: 0; font-size: 1.1rem; color: #3F3F46; line-height: 1.6; }
        @media (max-width: 640px) { .in-progress { flex-direction: column; align-items: flex-start; padding: 1.4rem; } }
        /* ── 11. Skills: lists between hairlines ───────────────────────────── */
        .stack-list h3 { font-size: 1.7rem !important; font-weight: 700; letter-spacing: -0.02em; margin: 0 0 0.4rem 0 !important; }
        .stack-row { padding: 1.25rem 0; border-top: 1px solid rgba(24, 24, 27, 0.09); }
        .stack-row:last-child { padding-bottom: 0; }
        .stack-row-title { font-size: 1.25rem; font-weight: 700; color: #18181B; margin-bottom: 6px; }
        .stack-row-items { font-size: 1.2rem; color: #52525B; line-height: 1.6; }
        .stack-row-items span { white-space: nowrap; }  /* "Adobe Animate" stays on one line */

        /* ── 13. Typography: sized for reading on a PC ───────────────────── */
        .stMarkdown p,
        .stMarkdown li,
        [data-testid="stWidgetLabel"] p {
            color: #27272A;
            font-size: 1.08rem;
            line-height: 1.6;
        }

        .stMarkdown h3 { font-size: 1.6rem; }

        button p { color: inherit !important; }

        [data-testid="stCaptionContainer"] p {
            color: #4B5563 !important;
            font-size: 0.96rem !important;
            font-weight: 500;
        }

        </style>
        """
    )


# ── Hero: who, what, and a box of tech bubbles to play with ─────────────────

# label (may contain <br>), text colour, bubble colour, diameter in px
TECH_BUBBLES = [
    ("Unity", "#222222", "#F1F1F3", 92),
    ("Unreal<br>Engine 5", "#0D2335", "#E6EEFF", 108),
    ("C#", "#7A2F74", "#F5E6FF", 70),
    ("C++", "#00599C", "#E3F0FB", 72),
    ("Swift &amp;<br>ARKit", "#AD3F12", "#FFEDE4", 100),
    ("Xcode", "#0B5CAD", "#E4EFFC", 88),
    ("Flutter", "#015A99", "#E2F2FF", 94),
    ("Python", "#2F6A9A", "#E8F1FA", 84),
    ("Canva", "#00727C", "#E0F6F7", 88),
    ("Blender", "#954700", "#FFF0DE", 88),
    ("Meta<br>Quest", "#1C2B5A", "#E8ECF8", 84),
    ("Adobe", "#B3121F", "#FFE8E8", 90),
]

# The aquarium around the bubbles, all drawn here (no image files). Each fish faces right in its
# drawing; the script turns it round. Fish are only for looks: no pointer events, hidden from
# screen readers. (name, width in px, hidden on a phone, svg)
AQUARIUM_FISH = [
    ("peach", 84, False, """<svg viewBox="0 0 120 70" aria-hidden="true">
      <path class="tail" d="M36 35 L8 15 Q15 35 8 55 Z" fill="#E9998A"/>
      <path d="M52 15 Q68 1 86 16 Z" fill="#E9998A"/>
      <path d="M62 55 Q70 67 80 55 Z" fill="#E9998A"/>
      <ellipse cx="68" cy="35" rx="40" ry="23" fill="#F5BDAF"/>
      <path d="M82 21 Q75 35 82 49" fill="none" stroke="#E9998A" stroke-width="2.5" stroke-linecap="round"/>
      <circle cx="94" cy="30" r="5" fill="#FFFFFF"/><circle cx="95.5" cy="30" r="2.6" fill="#3F3550"/>
    </svg>"""),
    ("lilac", 98, False, """<svg viewBox="0 0 120 70" aria-hidden="true">
      <path class="tail" d="M26 35 L4 19 L12 35 L4 51 Z" fill="#9F89E2"/>
      <path d="M48 23 L70 12 L82 23 Z" fill="#9F89E2"/>
      <ellipse cx="66" cy="36" rx="44" ry="15" fill="#C6B7F1"/>
      <path d="M50 23 Q45 36 50 49 M64 21.5 Q59 36 64 50.5" fill="none" stroke="#E6DEFB" stroke-width="4" stroke-linecap="round"/>
      <circle cx="96" cy="32" r="4.2" fill="#FFFFFF"/><circle cx="97.3" cy="32" r="2.2" fill="#3F3550"/>
    </svg>"""),
    ("mint", 70, True, """<svg viewBox="0 0 120 90" aria-hidden="true">
      <path class="tail" d="M30 45 L6 30 L11 45 L6 60 Z" fill="#68B5A5"/>
      <path d="M56 18 Q60 0 80 6 Q72 14 74 20 Z" fill="#68B5A5"/>
      <path d="M56 72 Q60 90 80 84 Q72 76 74 70 Z" fill="#68B5A5"/>
      <path d="M26 45 Q62 6 106 45 Q62 84 26 45 Z" fill="#A6DACD"/>
      <path d="M58 22 Q52 45 58 68 M74 22 Q68 45 74 68" fill="none" stroke="#E4F5F0" stroke-width="5" stroke-linecap="round"/>
      <circle cx="92" cy="40" r="4.4" fill="#FFFFFF"/><circle cx="93.4" cy="40" r="2.3" fill="#3F3550"/>
    </svg>"""),
]

# left position, height in px, sway seconds, hidden on a phone, colour
_PLANTS = [("3%", 150, 7.0, False, "#A9CDB0"), ("9%", 100, 9.0, True, "#C2B3EC"),
           ("64%", 80, 8.0, True, "#A9CDB0"), ("88%", 170, 6.5, False, "#93BF9C"),
           ("94%", 110, 8.5, True, "#C2B3EC")]


PHONE_HIDE = ' data-phone="hide"'


def _plant(left: str, height: int, secs: float, phone_hide: bool, colour: str) -> str:
    hide = PHONE_HIDE if phone_hide else ""
    return (f'<svg class="aq-plant" style="--x:{left};--h:{height}px;--t:{secs}s;" viewBox="0 0 40 120"{hide} aria-hidden="true">'
            f'<path d="M20 120 Q8 90 18 62 Q28 34 16 4" fill="none" stroke="{colour}" stroke-width="5" stroke-linecap="round"/>'
            f'<path d="M20 120 Q30 96 26 74 Q22 54 32 34" fill="none" stroke="{colour}" stroke-width="4" stroke-linecap="round" opacity="0.8"/>'
            f'<path d="M18 88 Q6 80 4 68 M24 60 Q36 54 37 42 M17 40 Q8 32 9 20" fill="none" stroke="{colour}" stroke-width="3" stroke-linecap="round"/>'
            "</svg>")


_SAND = ('<svg class="aq-sand" viewBox="0 0 1000 44" preserveAspectRatio="none" aria-hidden="true">'
         '<path d="M0 18 Q120 6 250 14 T520 12 T780 16 T1000 10 V44 H0 Z" fill="#F1E2CF"/>'
         '<path d="M0 30 Q160 22 330 28 T680 26 T1000 24 V44 H0 Z" fill="#EAD8C1"/>'
         '<ellipse cx="180" cy="31" rx="7" ry="3" fill="#DCC6AB"/><ellipse cx="610" cy="34" rx="9" ry="3.5" fill="#DCC6AB"/>'
         '<ellipse cx="860" cy="29" rx="5" ry="2.5" fill="#DCC6AB"/></svg>')


def _aquarium_scenery() -> tuple[str, str]:
    """(an empty layer for the plants and sand, the empty fish): behind the bubbles in this order.

    st.html cleans the page and removes every <svg>, so the drawings travel inside the script
    (_aquarium_art) and the script puts them in these places."""
    back = '<div class="aq-back" aria-hidden="true"></div>'
    fish = "".join(f'<div class="aq-fish" style="--w:{w}px;"{PHONE_HIDE if hide else ""} aria-hidden="true"></div>'
                   for _, w, hide, _ in AQUARIUM_FISH)
    return back, fish


# The fish food bowl beside the tank (owner, 2026-12-03: outside the glass, warm orange pellets).
_FOOD_BOWL = ('<svg viewBox="0 0 64 44" aria-hidden="true">'
              '<ellipse cx="32" cy="41" rx="17" ry="2.5" fill="#E6DCF3"/>'
              '<path d="M6 15 Q6 40 32 40 Q58 40 58 15 Z" fill="#EFE8FB" stroke="#C9BCEB" stroke-width="1.5"/>'
              '<path d="M12 22 Q14 33 24 36" fill="none" stroke="#FFFFFF" stroke-width="2.5" stroke-linecap="round"/>'
              '<ellipse cx="32" cy="15" rx="26" ry="6" fill="#FBF8FF" stroke="#C9BCEB" stroke-width="1.5"/>'
              '<circle cx="24" cy="14" r="3" fill="#F2994A"/><circle cx="31" cy="16" r="3" fill="#E8853A"/>'
              '<circle cx="38" cy="13.5" r="3" fill="#F2994A"/><circle cx="44" cy="16" r="2.6" fill="#E8853A"/>'
              '<circle cx="28" cy="11.5" r="2.4" fill="#F5AD6A"/></svg>')
MAX_PELLETS = 10  # in the water at once, so it stays calm


def _aquarium_art() -> str:
    """The drawings as a JavaScript object with no "<" in it: the page cleaner (DOMPurify) deletes a whole
    <script> whose text looks like a tag, and "</" would end the script early. JavaScript reads \\u003c as "<"."""
    art = {"back": "".join(_plant(*p) for p in _PLANTS) + _SAND, "fish": [svg for *_, svg in AQUARIUM_FISH],
           "bowl": _FOOD_BOWL}
    return json.dumps(art).replace("<", "\\u003c")


_BUBBLES_JS = """
<script>
(function () {
  // The aquarium in the hero. The tech bubbles drift, bump into each other and the walls, and can
  // be dragged and thrown. Three fish swim slowly, turn before the glass and push bubbles out of
  // their way; they can't be touched. Everything is still (bubbles still draggable) for visitors
  // who ask for reduced motion, and nothing moves while the box is off screen.
  function init(root) {
    if (root.dataset.ready) return;
    // Wait until the tank has its final size (it grows while the page settles): bubbles placed in a
    // half-open tank all started squeezed at the top and stayed jammed in the corners (2026-12-06).
    const size = root.clientWidth + "x" + root.clientHeight;
    if (root.clientHeight < 120 || root.clientWidth < 120 || size !== root._size || (root._same = (root._same || 0) + 1) < 6) {
      if (size !== root._size) { root._size = size; root._same = 0; }
      requestAnimationFrame(() => init(root));
      return;
    }
    root.dataset.ready = "1";
    const ART = __AQUARIUM_ART__;  // drawn here: the page cleaner removes SVG from the HTML (and no "less-than + letter" may appear in this script)
    try {
      const back = root.querySelector(".aq-back");
      if (back) back.innerHTML = ART.back;
      root.querySelectorAll(".aq-fish").forEach((el, i) => { if (ART.fish[i]) el.innerHTML = ART.fish[i]; });
      const bowlArt = root.parentElement.querySelector(".aq-bowl-art");
      if (bowlArt) bowlArt.innerHTML = ART.bowl;
    } catch (e) { /* no art: the bubbles still work */ }
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const els = Array.from(root.querySelectorAll(".tech-bubble"));
    let W = root.clientWidth, H = root.clientHeight;
    const cols = Math.max(1, Math.round(Math.sqrt(els.length * W / Math.max(H, 1))));
    const rows = Math.ceil(els.length / cols);
    const scale = window.matchMedia("(max-width: 640px)").matches ? 0.7 : 1;  // as in the styles
    const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
    const sand = root.querySelector(".aq-sand");
    const floorOf = () => H - (sand ? sand.getBoundingClientRect().height * 0.45 : 0);  // bubbles rest on the sand
    let F = floorOf();
    const bs = els.map((el, i) => {
      const r = (parseFloat(el.style.getPropertyValue("--d")) || el.offsetWidth) / 2 * scale;
      const a = Math.random() * Math.PI * 2, s = reduce ? 0 : 16 + Math.random() * 14;
      return { el, r, vx: Math.cos(a) * s, vy: Math.sin(a) * s, drag: null,
               x: clamp(((i % cols) + 0.5) * W / cols, r, W - r),
               y: clamp((Math.floor(i / cols) + 0.5) * F / rows, r, F - r) };
    });
    let lw = W, lf = F;  // the size the bubbles were spread over; a resize moves them with it
    const place = (b) => { b.el.style.transform = "translate(" + (b.x - b.r) + "px," + (b.y - b.r) + "px)"; };

    // The fish: a heading that turns slowly towards a target heading, mostly level.
    const fish = Array.from(root.querySelectorAll(".aq-fish")).filter((el) => el.offsetWidth > 0 && el.querySelector("svg")).map((el, i, all) => {
      const w = el.offsetWidth, h = el.offsetHeight || w * 0.6;
      const left = i % 2 === 1, a = left ? Math.PI : 0;
      return { el, svg: el.querySelector("svg"), w, h, r: Math.min(w, h * 1.4) * 0.42,
               x: (i + 0.5) * W / all.length, y: F * (0.3 + 0.4 * ((i * 0.37) % 1)),
               a, ta: a, speed: 22 + i * 5, next: 2 + Math.random() * 4, look: "", food: null, chase: 0 };
    });
    const turnTo = (f, t) => {  // the nearer way round, or downward/upward away from the nearest edge
      let d = Math.atan2(Math.sin(t - f.a), Math.cos(t - f.a));
      if (Math.abs(d) > 2.8) d = (f.y < F / 2 ? 1 : -1) * (Math.cos(f.a) > 0 ? 1 : -1) * Math.abs(d);
      return d;
    };
    const placeFish = (f) => {
      f.el.style.transform = "translate(" + (f.x - f.w / 2) + "px," + (f.y - f.h / 2) + "px)";
      const facing = Math.cos(f.a) >= 0 ? 1 : -1;
      const tilt = Math.round(clamp(Math.sin(f.a) * 40, -18, 18)) * facing;
      const look = "rotate(" + tilt + "deg) scaleX(" + facing + ")";
      if (look !== f.look) { f.look = look; f.svg.style.transform = look; }
    };
    const away = (f, o) => {  // a mostly level heading away from the other fish
      const t = Math.atan2(f.y - o.y, f.x - o.x);
      f.ta = Math.atan2(clamp(Math.sin(t), -0.5, 0.5), Math.cos(t) || 0.01);
      f.next = 3 + Math.random() * 3;
    };
    function swim(f, dt) {
      const m = Math.max(60, f.w * 1.1);  // turn before the glass
      f.next -= dt;
      const p = f.food;
      if (p && (!p.alive || p.eater || (f.chase += dt) > (p.settled ? 14 : 7))) { if (p.by === f) p.by = null; f.food = null; }
      if (f.food) {  // swim to the pellet, a little faster; feed() sees the mouth touch it
        const mo = p.settled ? mouth(f) : [f.x, f.y];  // on the sand: bring the nose down to it
        f.ta = Math.atan2(p.y - mo[1], p.x - mo[0]);
        f.next = 2 + Math.random() * 2;
      } else if (f.x < m) { if (Math.cos(f.ta) < 0.8) f.ta = (Math.random() - 0.5) * 0.5; }
      else if (f.x > W - m) { if (Math.cos(f.ta) > -0.8) f.ta = Math.PI + (Math.random() - 0.5) * 0.5; }
      else if (f.next <= 0) {  // a new gentle heading now and then, mostly level
        f.next = 4 + Math.random() * 5;
        const ahead = Math.cos(f.a) >= 0 ? 0 : Math.PI;
        f.ta = (Math.random() < 0.2 ? Math.PI - ahead : ahead) + (Math.random() - 0.5) * 0.7;
      }
      const top = f.h * 0.9, bottom = F - f.h * 1.1;
      if (!f.food && f.y < top && Math.sin(f.ta) < 0.15) f.ta = (Math.cos(f.ta) >= 0 ? 0.35 : Math.PI - 0.35);
      if (!f.food && f.y > bottom && Math.sin(f.ta) > -0.15) f.ta = (Math.cos(f.ta) >= 0 ? -0.35 : Math.PI + 0.35);
      const nearGlass = f.x < m || f.x > W - m;
      const d = turnTo(f, f.ta), turn = (f.food ? 1.6 : nearGlass ? 1.4 : 0.7) * dt;
      f.a += clamp(d, -turn, turn);
      const speed = f.speed * (f.food ? 1.7 : 1);
      f.x = clamp(f.x + Math.cos(f.a) * speed * dt, f.w / 2, Math.max(f.w / 2, W - f.w / 2));
      const low = f.food && f.food.settled ? F - f.h * 0.2 : F - f.h / 2;  // dips to the sand for food there
      f.y = clamp(f.y + Math.sin(f.a) * speed * dt, f.h / 2, Math.max(f.h / 2, low));
      for (const b of bs) {  // a fish nudges bubbles out of its way; a held bubble pushes the fish
        const dx = b.x - f.x, dy = b.y - f.y, dist = Math.hypot(dx, dy) || 0.01, min = b.r + f.r;
        if (dist >= min) continue;
        const nx = dx / dist, ny = dy / dist, overlap = min - dist;
        if (b.drag) { f.x -= nx * overlap; f.y -= ny * overlap; continue; }
        b.x += nx * overlap; b.y += ny * overlap;
        const push = 30 + f.speed;
        b.vx += (nx * push - b.vx) * 0.25; b.vy += (ny * push - b.vy) * 0.25;
      }
    }

    // Fish food: take a pinch from the bowl under the tank, click or tap the water, a fish that sees a
    // pellet swims over and eats it. Nothing is saved or sent anywhere.
    const phone = window.matchMedia("(max-width: 640px)").matches;
    const MAX_PELLETS = __MAX_PELLETS__, SIGHT = phone ? 120 : 180, SINK = 22, EAT_SECS = 1.2;
    const mouth = (f) => {  // the nose, tilted like the drawing (up to 18 degrees)
      const r = clamp(Math.sin(f.a) * 40, -18, 18) * Math.PI / 180, k = f.w * 0.42;
      return [f.x + (Math.cos(f.a) >= 0 ? 1 : -1) * k * Math.cos(r), f.y + k * Math.sin(r)];
    };
    const food = [];
    const shelf = root.nextElementSibling && root.nextElementSibling.classList.contains("aq-shelf") ? root.nextElementSibling : null;
    const bowl = shelf ? shelf.querySelector(".aq-bowl") : null;
    const feedText = shelf ? shelf.querySelector(".aq-feed-text") : null;
    const pinch = document.createElement("div");
    pinch.className = "aq-pinch";
    pinch.setAttribute("aria-hidden", "true");
    for (let i = 0; i !== 3; i++) pinch.appendChild(document.createElement("i"));
    root.appendChild(pinch);
    let holding = false, heldAt = 0, lastThrow = 0, press = null;
    const firstBubble = root.querySelector(".tech-bubble");
    function setHolding(on) {
      holding = on; heldAt = performance.now();
      root.classList.toggle("feeding", on);
      if (bowl) bowl.setAttribute("aria-pressed", on ? "true" : "false");
      if (feedText) feedText.textContent = on ? (window.matchMedia("(hover: none)").matches ? "Now tap the water" : "Now click the water") : "Feed the fish";
      if (!on) pinch.style.opacity = "0";
    }
    if (bowl) bowl.addEventListener("click", () => setHolding(!holding));  // a button: Enter and Space work too
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && holding) setHolding(false); });
    function remove(p) {
      p.alive = false;
      p.el.classList.add("gone");
      setTimeout(() => p.el.remove(), 900);
    }
    function eat(p, x, y) {
      p.alive = false; p.el.remove();
      const puff = document.createElement("div");
      puff.className = "aq-puff";
      puff.style.transform = "translate(" + (x - 4) + "px," + (y - 4) + "px)";
      puff.style.left = "0"; puff.style.top = "0";
      root.insertBefore(puff, firstBubble);
      setTimeout(() => puff.remove(), 1000);
    }
    const placePellet = (p, k) => {
      p.el.style.transform = "translate(" + (p.x - 3.5) + "px," + (p.y - 3.5) + "px)" + (k === undefined ? "" : " scale(" + k + ")");
    };
    function throwFood(x, y, vx, vy) {
      const now = performance.now();
      if (now - lastThrow < 1000) return;  // a short pause between throws
      const alive = food.filter((p) => p.alive).length;
      const n = Math.min(MAX_PELLETS - alive, phone ? 2 + Math.floor(Math.random() * 2) : 3 + Math.floor(Math.random() * 3));
      if (n <= 0) return;
      lastThrow = now; heldAt = now;
      root.classList.add("touched");
      for (let i = 0; i !== n; i++) {
        const el = document.createElement("div");
        el.className = "aq-pellet";
        root.insertBefore(el, firstBubble);  // in front of the fish and plants, behind the bubbles
        const p = { el, alive: true, settled: 0, age: 0, by: null, seed: Math.random() * 6,
                    x: clamp(x + (Math.random() - 0.5) * 18, 4, W - 4), y: clamp(y + (Math.random() - 0.5) * 10, 4, F - 4),
                    vx: reduce ? 0 : clamp(vx * 0.5, -160, 160) + (Math.random() - 0.5) * 30,
                    vy: reduce ? 0 : clamp(vy * 0.3, -60, 120) };
        food.push(p);
        placePellet(p);
      }
    }
    root.addEventListener("pointerdown", (e) => {
      if (!holding || e.target.closest(".tech-bubble")) return;  // a press on a bubble still moves the bubble
      e.preventDefault();
      const box = root.getBoundingClientRect();
      press = { x: e.clientX - box.left, y: e.clientY - box.top, t: performance.now() };
    });
    root.addEventListener("pointermove", (e) => {
      if (!holding || e.pointerType !== "mouse") return;
      const box = root.getBoundingClientRect();
      pinch.style.transform = "translate(" + (e.clientX - box.left) + "px," + (e.clientY - box.top) + "px)";
      pinch.style.opacity = "1";
    });
    root.addEventListener("pointerleave", () => { pinch.style.opacity = "0"; });
    root.addEventListener("pointerup", (e) => {
      if (!press) return;
      const box = root.getBoundingClientRect(), x = e.clientX - box.left, y = e.clientY - box.top;
      const dt = Math.max(0.05, (performance.now() - press.t) / 1000);
      throwFood(x, y, (x - press.x) / dt, (y - press.y) / dt);  // a short drag throws a little that way
      press = null;
    });
    root.addEventListener("pointercancel", () => { press = null; });
    function feed(dt, now) {
      for (const p of food) {
        if (!p.alive) continue;
        p.age += dt;
        if (reduce) { if (p.age > 3) remove(p); continue; }  // they appear and fade; the fish stay still
        if (!p.eater) {  // any fish whose mouth touches a pellet eats it: it stops sinking
          for (const f of fish) {
            const m = mouth(f);
            if (Math.hypot(p.x - m[0], p.y - m[1]) >= Math.max(10, f.h * 0.3)) continue;
            p.eater = f; p.eatT = 0;
            p.el.classList.add("eating");
            if (p.by && p.by.food === p) p.by.food = null;  // the fish that was coming for it looks for another
            break;
          }
        }
        if (p.eater) {  // held at the mouth, shrinking, gone in a second or so
          p.eatT += dt;
          const m = mouth(p.eater);
          p.x = m[0]; p.y = m[1];
          if (p.eatT >= EAT_SECS) { eat(p, m[0], m[1]); continue; }
          const k = 1 - p.eatT / EAT_SECS;
          p.el.style.opacity = String(0.3 + 0.7 * k);
          placePellet(p, 0.25 + 0.75 * k);
          continue;
        }
        if (!p.settled) {
          p.vx *= Math.max(0, 1 - 2.5 * dt);
          p.vy += (SINK - p.vy) * Math.min(1, 3 * dt);
          p.x += (p.vx + Math.sin(p.age * 2 + p.seed) * 6) * dt; p.y += p.vy * dt;
          if (p.x < 4) { p.x = 4; p.vx = Math.abs(p.vx); }
          if (p.x > W - 4) { p.x = W - 4; p.vx = -Math.abs(p.vx); }
          if (p.y < 4) { p.y = 4; p.vy = Math.abs(p.vy); }
          for (const b of bs) {  // a pellet that touches a bubble slides round it
            const dx = p.x - b.x, dy = p.y - b.y, d = Math.hypot(dx, dy) || 0.01;
            if (d >= b.r + 3) continue;
            p.x = b.x + dx / d * (b.r + 3); p.y = b.y + dy / d * (b.r + 3);
            p.vx += (dx / d) * 40; p.vy *= 0.3;
          }
          if (p.y >= F - 4) { p.y = F - 4; p.settled = p.age; }  // on the sand: a fish may still come down for it
        } else if (p.age - p.settled > (p.by ? 16 : 8)) {  // leftovers nobody reaches fade
          remove(p);
          continue;
        }
        placePellet(p);
      }
      for (const f of fish) {  // a free fish notices the nearest free pellet in front of it, or on the sand
        if (f.food || reduce) continue;
        const facing = Math.cos(f.a) >= 0 ? 1 : -1;
        let best = null, bd = Infinity;
        for (const p of food) {
          if (!p.alive || p.by || p.eater) continue;
          const dx = p.x - f.x, dy = p.y - f.y, d = Math.hypot(dx, dy);
          const seen = p.settled || (d < SIGHT && dx * facing > -f.w * 0.3);  // food on the sand: seen from anywhere
          if (seen && d < bd) { best = p; bd = d; }
        }
        if (best) { best.by = f; f.food = best; f.chase = 0; }
      }
      if (food.length > 40) food.splice(0, food.length - 40).forEach((p) => { if (p.alive) remove(p); });
    }

    let visible = true, last = performance.now();
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((e) => {
        visible = e[0].isIntersecting;
        root.classList.toggle("paused", !visible);  // the plants, rays and tails rest too
      }).observe(root);
    }
    const ROOM = 34;  // the gap bubbles like to keep between them
    function step(now) {
      if (!root.isConnected) return;  // Streamlit replaced the hero: this loop ends
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (holding && now - heldAt > 6000) setHolding(false);  // 6 idle seconds: the pinch goes back
      if (visible) {
        feed(dt, now);
        W = root.clientWidth; H = root.clientHeight; F = floorOf();
        if ((W !== lw || F !== lf) && lw > 0 && lf > 0) {  // the tank changed size: keep the spread
          for (const b of bs) if (!b.drag) { b.x *= W / lw; b.y *= F / lf; }
          lw = W; lf = F;
        }
        for (const b of bs) {
          if (b.drag) continue;
          b.x += b.vx * dt; b.y += b.vy * dt;
          if (b.x < b.r) { b.x = b.r; b.vx = Math.abs(b.vx) * 0.85; }
          if (b.x > W - b.r) { b.x = W - b.r; b.vx = -Math.abs(b.vx) * 0.85; }
          if (b.y < b.r) { b.y = b.r; b.vy = Math.abs(b.vy) * 0.85; }
          if (b.y > F - b.r) { b.y = F - b.r; b.vy = -Math.abs(b.vy) * 0.85; }
          const sp = Math.hypot(b.vx, b.vy), cruise = reduce ? 0 : 24;
          if (sp > cruise) {  // a thrown bubble slows back down to a gentle drift
            const k = Math.max(cruise / sp, 1 - 1.6 * dt);
            b.vx *= k; b.vy *= k;
          } else if (!reduce && sp < cruise * 0.6) {
            b.vx += (Math.random() - 0.5) * 30 * dt; b.vy += (Math.random() - 0.5) * 30 * dt;
          }
        }
        if (!reduce) {
          fish.forEach((f) => swim(f, dt));
          for (let i = 0; i < fish.length; i++) {  // two fish never swim through each other
            for (let j = i + 1; j < fish.length; j++) {
              const a = fish[i], b = fish[j];
              const dx = b.x - a.x, dy = (b.y - a.y) * 1.6, d = Math.hypot(dx, dy) || 0.01;
              const min = (a.w + b.w) * 0.5;
              if (d >= min) continue;
              const k = (min - d) / d * 0.5 * Math.min(1, 3 * dt);
              a.x -= dx * k; a.y -= dy / 1.6 * k * 2; b.x += dx * k; b.y += dy / 1.6 * k * 2;
              const ry = b.y - a.y;  // a fish heading into the other turns away from it
              if (Math.cos(a.a) * dx + Math.sin(a.a) * ry > 0) away(a, b);
              if (Math.cos(b.a) * -dx + Math.sin(b.a) * -ry > 0) away(b, a);
            }
          }
        }
        for (let i = 0; i < bs.length; i++) {
          for (let j = i + 1; j < bs.length; j++) {
            const a = bs[i], b = bs[j];
            const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 0.01, min = a.r + b.r + 3;
            if (d >= min + ROOM) continue;
            const nx = dx / d, ny = dy / d, overlap = min - d;
            if (!reduce) {  // a soft push apart before they touch, so they spread out and never jam in a corner
              const k = (min + ROOM - d) * 1.2 * dt;
              if (!a.drag) { a.vx -= nx * k; a.vy -= ny * k; }
              if (!b.drag) { b.vx += nx * k; b.vy += ny * k; }
            }
            if (overlap <= 0) continue;
            const wa = a.drag ? 0 : (b.drag ? 1 : 0.5), wb = b.drag ? 0 : (a.drag ? 1 : 0.5);
            a.x -= nx * overlap * wa; a.y -= ny * overlap * wa;
            b.x += nx * overlap * wb; b.y += ny * overlap * wb;
            const rel = (b.vx - a.vx) * nx + (b.vy - a.vy) * ny;
            if (rel < 0) {
              if (!a.drag) { a.vx += rel * nx * 0.9; a.vy += rel * ny * 0.9; }
              if (!b.drag) { b.vx -= rel * nx * 0.9; b.vy -= rel * ny * 0.9; }
            }
          }
        }
        for (const b of bs) {
          b.x = clamp(b.x, b.r, Math.max(b.r, W - b.r)); b.y = clamp(b.y, b.r, Math.max(b.r, F - b.r));
          place(b);
        }
        fish.forEach(placeFish);
      }
      requestAnimationFrame(step);
    }
    for (const b of bs) {
      b.el.addEventListener("pointerdown", (e) => {
        e.preventDefault();
        b.el.setPointerCapture(e.pointerId);
        const box = root.getBoundingClientRect();
        b.drag = { ox: e.clientX - box.left - b.x, oy: e.clientY - box.top - b.y, t: performance.now() };
        b.vx = 0; b.vy = 0;
        b.el.classList.add("dragging");
        root.classList.add("touched");
      });
      b.el.addEventListener("pointermove", (e) => {
        if (!b.drag) return;
        const box = root.getBoundingClientRect(), now = performance.now();
        const dt = Math.max(8, now - b.drag.t) / 1000;
        const nx = clamp(e.clientX - box.left - b.drag.ox, b.r, W - b.r);
        const ny = clamp(e.clientY - box.top - b.drag.oy, b.r, F - b.r);
        b.vx = (nx - b.x) / dt; b.vy = (ny - b.y) / dt;  // so a release throws it
        b.x = nx; b.y = ny; b.drag.t = now;
      });
      const end = () => {
        if (!b.drag) return;
        b.vx = clamp(b.vx, -700, 700); b.vy = clamp(b.vy, -700, 700);
        b.drag = null;
        b.el.classList.remove("dragging");
      };
      b.el.addEventListener("pointerup", end);
      b.el.addEventListener("pointercancel", end);
    }
    bs.forEach(place);
    fish.forEach(placeFish);
    root.classList.add("live");
    requestAnimationFrame(step);
  }
  document.querySelectorAll(".tech-playground").forEach(init);
})();
</script>
"""


_SHARE_JS = """
<script>
(function () {
  // "Share": copies the site's address and says so in a small note at the bottom for a few seconds.
  if (window.__shareBound) return;
  window.__shareBound = true;
  let timer = 0;
  const say = function (text) {
    const toast = document.querySelector(".share-toast");
    if (!toast) return;
    toast.textContent = text;
    toast.classList.add("show");
    clearTimeout(timer);
    timer = setTimeout(function () { toast.classList.remove("show"); }, 2600);
  };
  const copyOld = function (text) {  // older browsers, or the clipboard not allowed
    const box = document.createElement("textarea");
    box.value = text; box.setAttribute("readonly", ""); box.style.position = "fixed"; box.style.opacity = "0";
    document.body.appendChild(box); box.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
    box.remove();
    return ok;
  };
  document.addEventListener("click", async function (e) {
    const btn = e.target.closest ? e.target.closest("[data-share]") : null;
    if (!btn) return;
    const url = btn.getAttribute("data-share");
    let ok = false;
    try { await navigator.clipboard.writeText(url); ok = true; } catch (err) { ok = copyOld(url); }
    say(ok ? "✓ Link copied: " + url.replace(/^https:[/][/]|[/]$/g, "") : "Couldn't copy. The link is " + url);
  });
})();
</script>
"""


_NAV_JS = """
<script>
(function () {
  // The top bar: frosted once the page has moved, clear again at the very top. Streamlit scrolls an
  // inner element, not the window, so every scroll is heard (capture) and its own position read.
  if (window.__navBound) return;
  window.__navBound = true;
  const fit = function (el) {  // leave the scrollbar's width free, so the bar lines up with the page column
    const bar = Math.max(0, el.offsetWidth - el.clientWidth);
    document.documentElement.style.setProperty("--nav-scrollbar", bar + "px");
  };
  const page = function () {  // the element that scrolls the page
    let el = document.querySelector(".nav-space");
    while (el && el !== document.body) {
      const o = getComputedStyle(el).overflowY;
      if ((o === "auto" || o === "scroll") && el.scrollHeight > el.clientHeight) return el;
      el = el.parentElement;
    }
    return document.scrollingElement;
  };
  setTimeout(function () { const el = page(); if (el) fit(el); }, 600);
  window.addEventListener("resize", function () { const el = page(); if (el) fit(el); });
  // Links to a part of this page (the top bar, the footer) glide there instead of jumping; the
  // sections keep clear of the bar (scroll-margin-top). An instant jump for reduced motion.
  document.addEventListener("click", function (e) {
    const a = e.target.closest ? e.target.closest('a[href^="#"]') : null;
    if (!a || e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    const id = decodeURIComponent(a.getAttribute("href").slice(1));
    const target = id === "top" ? null : document.getElementById(id);
    if (id !== "top" && !target) return;
    e.preventDefault();
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (target) target.scrollIntoView({ behavior: behavior, block: "start" });
    else { const el = page(); (el || window).scrollTo({ top: 0, behavior: behavior }); }
    if (history.replaceState) history.replaceState(null, "", "#" + id);  // the address still names the part
  });
  document.addEventListener("scroll", function (e) {
    const nav = document.querySelector(".site-nav");
    if (!nav) return;
    const el = e.target === document ? document.scrollingElement : e.target;
    if (!el || el.clientHeight < window.innerHeight * 0.6) return;  // the chat panel and other small boxes
    fit(el);
    nav.classList.toggle("scrolled", (el.scrollTop || 0) > 8);
  }, { capture: true, passive: true });
})();
</script>
"""


def _email_box(email: str) -> str:
    """A share-style box: the address, Copy, and a link to write in Gmail."""
    safe, link = html.escape(email, quote=True), quote(email, safe="@")
    return f"""
        <dialog class="email-box" aria-label="Email Gui">
          <div class="email-head"><b>Email Gui</b>
            <button type="button" class="email-close" data-email-close aria-label="Close">✕</button></div>
          <p class="email-note">Thanks for getting in touch!</p>
          <div class="email-row">
            <input class="email-text" type="text" readonly value="{safe}" aria-label="Gui's email address">
            <button type="button" class="email-copy" data-email-copy>Copy</button>
          </div>
          <div class="email-links">
            <a href="https://mail.google.com/mail/?view=cm&amp;to={link}&amp;su=Internship%20enquiry"
               target="_blank" rel="noopener">Write in Gmail ↗</a>
          </div>
          <span class="email-said" role="status" aria-live="polite"></span>
        </dialog>"""


_EMAIL_JS = """
<script>
(function () {
  // "Email me": opens the box; Copy puts the address on the clipboard; ✕, Esc or a click outside closes it.
  document.querySelectorAll("dialog.email-box:not([data-ready])").forEach(function (box) {
    box.setAttribute("data-ready", "1");
    const open = box.parentElement.querySelector("[data-email-open]");
    const text = box.querySelector(".email-text"), copy = box.querySelector("[data-email-copy]");
    const said = box.querySelector(".email-said");
    let timer = 0;
    const reset = function () { clearTimeout(timer); copy.textContent = "Copy"; copy.classList.remove("done"); said.textContent = ""; };
    if (open) open.addEventListener("click", function () { reset(); if (!box.open) box.showModal(); copy.focus(); });
    box.querySelector("[data-email-close]").addEventListener("click", function () { box.close(); });
    box.addEventListener("click", function (e) { if (e.target === box) box.close(); });
    text.addEventListener("click", function () { text.select(); });
    copy.addEventListener("click", async function () {
      let ok = false;
      try { await navigator.clipboard.writeText(text.value); ok = true; } catch (e) {
        text.focus(); text.select();  // older browsers, or the clipboard not allowed
        try { ok = document.execCommand("copy"); } catch (e2) { ok = false; }
      }
      copy.textContent = ok ? "Copied ✓" : "Press Ctrl+C";
      copy.classList.toggle("done", ok);
      said.textContent = ok ? "Email address copied" : "Please copy the selected address";
      clearTimeout(timer);
      timer = setTimeout(reset, 2500);
    });
  });
})();
</script>
"""


def render_hero(email: str | None = None, showreel: bool = False):
    mail = '<button type="button" class="hero-btn second" data-email-open>Email me ✉</button>' if email else ""
    profiles = "".join(f'<a class="hero-btn second" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'
                       for label, url in site_content.PROFILE_LINKS)
    bubbles = "".join(
        f'<span class="tech-bubble" style="--d:{d}px;color:{fg};background:{bg};border-color:{fg}2E;">{label}</span>'
        for label, fg, bg, d in TECH_BUBBLES
    )
    scenery, fish = _aquarium_scenery()
    showreel_link = '<a href="#showreel">Showreel</a>' if showreel else ""  # only when the Showreel has items
    game_link = '<a href="#play">Mini-game</a>' if site_content.MINI_GAME_SHOWN else ""
    st.html(
        f"""
        <nav class="site-nav" aria-label="Sections"><div class="nav-inner">
          <a class="brand" href="#top">Gui Shi Jun</a>
          <div class="links"><a href="#projects">Projects</a>{showreel_link}<a href="#skills">Skills</a><a href="#resume">Resume</a>{game_link}</div>
          <div class="nav-actions">
            <button type="button" class="hero-btn second" data-share="{html.escape(site_content.SHARE_URL, quote=True)}"
                    aria-label="Copy the link to this website">Share 🔗</button>
            <a class="hero-btn primary" href="https://github.com/chobukiri" target="_blank" rel="noopener">GitHub ↗</a>
          </div>
        </div></nav>
        <div class="nav-space" aria-hidden="true"></div>
        <div class="share-toast" role="status" aria-live="polite"></div>
        <div class="hero-wrap" id="top">
          <div class="hero-center">
            <div class="status-pill"><span class="status-dot" aria-hidden="true"></span><span class="status-text">{_status_parts()}</span></div>
            <h1 class="main-header">Gui Shi Jun</h1>
            <p class="sub-header">Interactive Game Development · AR/VR · Full-Stack · Video Editing</p>
            <p class="hero-desc">{html.escape(site_content.ABOUT)}</p>
            <div class="hero-links">
              {profiles}
              {mail}
            </div>
          </div>
          <div class="tech-playground" aria-label="An aquarium of the tools I use, as bubbles you can drag around">
            {scenery}{fish}{bubbles}
            <div class="playground-hint">Drag the bubbles ✋</div>
          </div>
          <div class="aq-shelf">
            <button type="button" class="aq-bowl" aria-label="Fish food" aria-pressed="false" title="Feed the fish">
              <span class="aq-bowl-art" aria-hidden="true"></span><span class="aq-feed-text" aria-live="polite">Feed the fish</span>
            </button>
          </div>
        </div>
        """ + (_email_box(email) if email else "") + _BUBBLES_JS.replace("__AQUARIUM_ART__", _aquarium_art()).replace("__MAX_PELLETS__", str(MAX_PELLETS))
          + _NAV_JS + _SHARE_JS + (_EMAIL_JS if email else ""),
        unsafe_allow_javascript=True,
    )


def render_stat_row(repo_count: int, lang_count: int):
    stats = [(str(repo_count), "GitHub repos"), (str(lang_count), "Core languages"),
             (site_content.AVAILABLE_FROM, "Available from"), (site_content.LENGTH, "Internship length")]
    st.html('<div class="stat-row">' + "".join(
        f'<div class="stat-card"><div class="stat-number">{html.escape(num)}</div>'
        f'<div class="stat-label">{html.escape(label)}</div></div>' for num, label in stats) + "</div>")


def _one_line(text: str) -> str:
    """A compact card's line: the summary's first sentence."""
    first = text.split(". ", 1)[0].strip()
    return first if first.endswith(".") else first + "."


def render_compact_cards(projects: list[dict]) -> None:
    """The projects without a big row: small cards in one row (stacked on phones). A card shows its first
    picture, if there is one. A click on a card opens its panel over the page (_project_panel); its links
    open GitHub or the video. Past three cards (owner, 2026-12-06), the row keeps three and a fourth card,
    "+N more projects", opens one panel that goes through the others with its < > buttons, so new projects
    take no more room on the page."""
    shown, extra = (projects, []) if len(projects) <= 3 else (projects[:3], projects[3:])
    opened = None
    columns = st.columns(4 if extra else 3, gap="medium")
    for column, proj in zip(columns, shown):
        media = portfolio_media.for_project(proj.get("media", ""))
        domain = proj.get("domain", "")
        colors = DOMAIN_COLORS.get(domain, {"bg": "#F4F4F4", "accent": "#6D4AFF"})
        tag_style = f"background:{colors['bg']};color:{colors['accent']};border:1px solid {colors['accent']}33;"
        name_attr = html.escape(proj["name"], quote=True)
        links = (f'<a class="mini-link" href="{html.escape(proj["repo"], quote=True)}" target="_blank" rel="noopener" '
                 f'aria-label="{name_attr}: GitHub">GitHub ↗</a>' if proj.get("repo") else "")
        # No video link on a small card: it wrapped onto a second line (owner, 2026-12-07); it is in the panel.
        with column, st.container(height="stretch", key=f"mini_{proj['media']}"):
            # Phone screenshots give the card no cover (owner, 2026-12-06): they show in its panel, one at a time.
            if media.images and not portfolio_media.picture_is_tall(media.images[0]):
                st.image(str(media.images[0]), width="stretch",
                         alt=f"{proj['name']}: {portfolio_media.caption(media.images[0]) or 'screenshot'}")
            st.html(f'<div class="mini-card"><span class="proj-domain-tag" style="{tag_style}">{html.escape(domain)}</span>'
                    f'<h3 class="mini-title">{html.escape(proj["name"])}</h3>'
                    f'<p class="mini-line">{html.escape(_one_line(proj["summary"]))}</p>'
                    f'<div class="mini-links"><span class="mini-more" aria-hidden="true">See details →</span>{links}</div></div>')
            # Over the whole card, so a click anywhere opens the panel; the links stay on top of it.
            if st.button(f"See details: {proj['name']}", key=f"open_{proj['media']}", type="tertiary"):
                opened = proj
    browse = False
    if extra:
        with columns[3], st.container(height="stretch", key="mini_more"):
            # "More projects" and "Browse them" under a small stack-of-cards mark (owner, 2026-12-06): no count,
            # no names; the whole card opens the panel.
            st.html('<div class="mini-card more-card"><div class="more-mark" aria-hidden="true"><span></span></div>'
                    '<h3 class="mini-title">More projects</h3>'
                    '<div class="mini-links"><span class="mini-more" aria-hidden="true">Browse them →</span></div></div>')
            browse = st.button(f"Browse {len(extra)} more projects", key="open_more", type="tertiary")
    if opened is not None:  # outside the cards, so the panel takes none of a card's styling
        _open_project_panel(opened)
    elif browse:
        st.session_state["more_at"] = 0
        st.dialog("More projects", width="large")(_more_panel)(tuple(p["media"] for p in extra))


def _more_panel(names: tuple) -> None:
    """The "+N more projects" card opened: one project at a time, laid out like a card's panel, with
    < and > buttons and "2 of 5" to go through them. The buttons rerun only the panel."""
    at = min(max(st.session_state.get("more_at", 0), 0), len(names) - 1)

    def step(by: int) -> None:  # before the panel redraws, so both buttons show the new place
        st.session_state["more_at"] = at + by

    with st.container(key="morenav", horizontal=True, vertical_alignment="center", horizontal_alignment="center"):
        st.button("‹", key="more_prev", help="Previous project", disabled=at == 0, on_click=step, args=(-1,))
        st.html(f'<div class="more-step">{at + 1} of {len(names)}</div>', width="content")  # the buttons beside it, in the middle
        st.button("›", key="more_next", help="Next project", disabled=at == len(names) - 1, on_click=step, args=(1,))
    _project_panel(names[at], title=True)


def _feature_box(proj: dict, media: portfolio_media.Media) -> None:
    """The preview box of a big row: the project's silent loop, else its first picture, else a calm placeholder."""
    if proj.get("media") == "digital-twin-bot":  # no video: a small chat that types itself
        st.html(_bot_preview_html(), unsafe_allow_javascript=True)
        return
    loop = media.loop
    if loop is not None:
        tall = portfolio_media.is_tall(loop)  # a phone recording: a phone-shaped box that it fills
        with st.container(key=f"{'phone' if tall else 'wide'}loop_{proj['media']}"):
            st.video(str(loop), autoplay=True, muted=True, loop=True,
                     alt=f"{proj['name']}: a short silent preview.")
        return
    if media.images and portfolio_media.picture_is_tall(media.images[0]):  # phone screens: one at a time, < >
        st.html(_phone_carousel(proj, media.images), unsafe_allow_javascript=True)
        return
    if _wide_pictures(media):  # several wide pictures: one at a time, < > (owner, 2026-12-08)
        st.html(_phone_carousel(proj, media.images, wide=True), unsafe_allow_javascript=True)
        return
    if media.images:  # a still picture until the loop exists
        st.image(str(media.images[0]), width="stretch",
                 alt=f"{proj['name']}: {portfolio_media.caption(media.images[0]) or 'screenshot'}")
        return
    st.html(f'<div class="feat-box feat-empty" role="img" aria-label="{html.escape(proj["name"], quote=True)}: '
            f'preview coming soon"><span class="feat-play" aria-hidden="true"></span>'
            f'<span class="feat-soon">Preview coming soon</span></div>')


def _phone_carousel(proj: dict, images: list[Path], wide: bool = False) -> str:
    """A project's phone screens one at a time in a showcase box (owner, 2026-12-06): < and > (also a swipe or
    the arrow keys once a button has the focus) and "2 / 9" under the screen. Without scripts only the first
    shows. No "<" plus a letter in the script (st.html).
    wide: wide pictures (screenshots of a desktop app, e.g. the Tableau project, owner 2026-12-08) in the 16:10
    box, each whole, with its caption beside the count ("The downloaded dataset · 2 / 8")."""
    shots, first_cap = [], ""
    for i, p in enumerate(images):
        uri = portfolio_media.thumb_uri(p, 900)
        if uri:
            cap = portfolio_media.caption(p)
            first_cap = first_cap or cap
            alt = html.escape(f"{proj['name']}: {cap or 'app screen'} ({i + 1} of {len(images)})", quote=True)
            data_cap = f' data-cap="{html.escape(cap, quote=True)}"' if wide and cap else ""
            shots.append(f'<img class="car-shot" src="{uri}" alt="{alt}"{data_cap}{"" if not shots else " hidden"}>')
    many = len(shots) > 1
    kind = "picture" if wide else "screen"
    first = (html.escape(first_cap) + " · " if wide and first_cap else "") + f"1 / {len(shots)}"
    nav = (f'<button type="button" class="car-nav car-prev" aria-label="Previous {kind}" disabled>&#8249;</button>'
           f'<button type="button" class="car-nav car-next" aria-label="Next {kind}">&#8250;</button>'
           f'<div class="car-count" aria-live="polite">{first}</div>') if many else ""
    label = "pictures" if wide else "app screens"
    return (f'<div class="feat-box {"wide-car" if wide else "phone-car"}" data-car role="group" '
            f'aria-label="{html.escape(proj["name"], quote=True)}: {label}">'
            f'<div class="car-view">{"".join(shots)}</div>{nav}</div>' + _CAROUSEL_JS)


def _wide_pictures(media: portfolio_media.Media) -> bool:
    """Several wide pictures and no loop: they all go in the showcase box, one at a time with < >."""
    return (media.loop is None and len(media.images) > 1
            and not portfolio_media.picture_is_tall(media.images[0]))


_CAROUSEL_JS = """<script>
(function () {
  document.querySelectorAll('[data-car]:not([data-ready])').forEach(function (box) {
    box.setAttribute('data-ready', '1');
    const shots = box.querySelectorAll('.car-shot'), prev = box.querySelector('.car-prev'),
          next = box.querySelector('.car-next'), count = box.querySelector('.car-count');
    if (!prev || shots.length === 0) return;
    let at = 0;
    function show(i) {
      at = Math.max(0, Math.min(shots.length - 1, i));
      shots.forEach(function (s, k) { s.hidden = k !== at; });
      prev.disabled = at === 0; next.disabled = at === shots.length - 1;
      const cap = shots[at].getAttribute('data-cap');
      count.textContent = (cap ? cap + ' · ' : '') + (at + 1) + ' / ' + shots.length;
    }
    prev.addEventListener('click', function () { show(at - 1); });
    next.addEventListener('click', function () { show(at + 1); });
    box.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowLeft') { e.preventDefault(); show(at - 1); }
      if (e.key === 'ArrowRight') { e.preventDefault(); show(at + 1); }
    });
    let sx = null, swiped = false;
    box.addEventListener('pointerdown', function (e) { swiped = false; if (e.pointerType !== 'mouse') sx = e.clientX; });
    box.addEventListener('pointerup', function (e) {
      if (sx === null) return; const dx = e.clientX - sx; sx = null;
      if (Math.abs(dx) > 40) { swiped = true; show(at + (dx > 0 ? -1 : 1)); }
    });
    // Tap to enlarge (owner, 2026-12-08): the picture big over the page, < > and the arrow keys there too;
    // X, Escape or a click beside the picture closes it, back on the same picture in the box.
    function big(i) {
      const ov = document.createElement('div'), img = document.createElement('img'), cap = document.createElement('div');
      function button(cls, label, text) {
        const b = document.createElement('button'); b.type = 'button'; b.className = cls;
        b.setAttribute('aria-label', label); b.textContent = text; return b;
      }
      const p = button('car-big-nav car-big-prev', 'Previous picture', '\\u2039'),
            n = button('car-big-nav car-big-next', 'Next picture', '\\u203a'),
            x = button('car-big-close', 'Close', '\\u00d7');
      ov.className = 'car-big'; ov.setAttribute('role', 'dialog'); ov.setAttribute('aria-modal', 'true');
      ov.setAttribute('aria-label', (box.getAttribute('aria-label') || 'Picture') + ', large');
      cap.className = 'car-big-cap'; cap.setAttribute('aria-live', 'polite');
      ov.append(img, cap, p, n, x);
      let j = i;
      function draw(k) {
        j = Math.max(0, Math.min(shots.length - 1, k));
        img.src = shots[j].src; img.alt = shots[j].alt;
        const c = shots[j].getAttribute('data-cap');
        cap.textContent = (c ? c + ' \\u00b7 ' : '') + (j + 1) + ' / ' + shots.length;
        p.disabled = j === 0; n.disabled = j === shots.length - 1;
      }
      function close() { window.removeEventListener('keydown', key, true); ov.remove(); show(j); next.focus({ preventScroll: true }); }
      function key(e) {  // first, so the panel under it does not close on Escape
        const step = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0;
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
        else if (step) { e.preventDefault(); e.stopPropagation(); draw(j + step); }
        else if (e.key === 'Tab') { e.preventDefault(); x.focus(); }
      }
      p.addEventListener('click', function (e) { e.stopPropagation(); draw(j - 1); });
      n.addEventListener('click', function (e) { e.stopPropagation(); draw(j + 1); });
      x.addEventListener('click', function (e) { e.stopPropagation(); close(); });
      ov.addEventListener('click', function (e) { if (e.target === ov) close(); });
      let bx = null;
      ov.addEventListener('pointerdown', function (e) { if (e.pointerType !== 'mouse') bx = e.clientX; });
      ov.addEventListener('pointerup', function (e) {
        if (bx === null) return; const dx = e.clientX - bx; bx = null;
        if (Math.abs(dx) > 40) draw(j + (dx > 0 ? -1 : 1));
      });
      window.addEventListener('keydown', key, true);
      // Inside the open panel, if any: the panel takes a click outside it as "close" and blocks that click.
      (box.closest('[role="dialog"]') || document.body).appendChild(ov); draw(i); x.focus({ preventScroll: true });
    }
    shots.forEach(function (s, k) {
      s.classList.add('car-zoom'); s.title = 'Click to enlarge';
      s.addEventListener('click', function () { if (!swiped) big(k); });
      s.tabIndex = 0; s.setAttribute('role', 'button');
      s.addEventListener('keydown', function (e) { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); big(k); } });
    });
  });
})();
</script>"""


def _bot_preview_html() -> str:
    """The Digital Twin Bot's box: a visitor's question is typed, the bot "types", its answer appears, then
    the next pair (site_content.BOT_PREVIEW). Slow and calm; it waits while off screen. With reduced motion,
    or without scripts, every pair is simply shown. No "<" plus a letter in the script (st.html)."""
    pairs = "".join(f'<div class="tw-msg tw-q">{html.escape(q)}</div><div class="tw-msg tw-a">{html.escape(a)}</div>'
                    for q, a in site_content.BOT_PREVIEW)
    return ("""<div class="feat-box tw-box" data-tw-box role="img" aria-label="A preview of the Digital Twin chat: """
            + html.escape(" ".join(f"{q} {a}" for q, a in site_content.BOT_PREVIEW), quote=True) + """">
      <div class="tw-head" aria-hidden="true"><span class="tw-dot"></span>Digital Twin<span class="tw-sub">answers from notes approved by Gui</span></div>
      <div class="tw-list" aria-hidden="true"><div class="tw-msg tw-a">""" + html.escape(site_content.BOT_GREETING) + "</div>" + pairs + """</div>
    </div>
    <script>
    (function () {
      document.querySelectorAll('[data-tw-box]:not([data-ready])').forEach(function (box) {
        box.setAttribute('data-ready', '1');
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
        const list = box.querySelector('.tw-list');
        const pairs = [];
        const items = Array.from(list.children);
        const hello = items.shift().textContent;
        while (items.length >= 2) pairs.push([items.shift().textContent, items.shift().textContent]);
        let seen = false;
        new IntersectionObserver(function (e) { seen = e[0].isIntersecting; }, { threshold: 0.3 }).observe(box);
        function wait(ms) {  // counts only while the box is on screen
          return new Promise(function (done) {
            let left = ms;
            const t = setInterval(function () {
              if (!box.isConnected) { clearInterval(t); return; }
              if (seen && !document.hidden) left -= 100;
              if (left <= 0) { clearInterval(t); done(); }
            }, 100);
          });
        }
        function bubble(kind, text) {
          const b = document.createElement('div');
          b.className = 'tw-msg ' + kind + ' tw-in';
          b.textContent = text;
          list.appendChild(b);
          return b;
        }
        async function play() {
          for (;;) {
            list.textContent = '';
            bubble('tw-a', hello);
            for (const pair of pairs) {
              await wait(700);
              const q = bubble('tw-q', '');
              for (const ch of pair[0]) { q.textContent += ch; await wait(55); }
              await wait(600);
              const dots = bubble('tw-a tw-typing', '');
              for (let k = 0; k !== 3; k++) dots.appendChild(document.createElement('span'));
              await wait(1400);
              dots.remove();
              bubble('tw-a', pair[1]);
              await wait(2600);
              if (!box.isConnected) return;
            }
            await wait(3000);
            if (!box.isConnected) return;
          }
        }
        play();
      });
    })();
    </script>""")


def _reel_video(url: str | None) -> str | None:
    """The YouTube id of a project's video.txt link, but only when the Showreel has that video: "Watch the video"
    then plays it there. Any other link shows nothing, so no button leads off the site (owner, 2026-12-07)."""
    if not url:
        return None
    import showreel  # here, not at the top: showreel imports this module
    vid = showreel.youtube_id(url)
    return vid if vid and any(i.get("video") == vid for i in showreel.items()) else None


def _project_text_html(proj: dict, media: portfolio_media.Media, title: bool = True) -> str:
    """The text of a big row or a project panel: the area, the name (not in a panel, which has it on top),
    the summary, Remark, Built with and (if the project lists them) Supported controls between hairlines,
    then the links."""
    domain = proj.get("domain", "")
    colors = DOMAIN_COLORS.get(domain, {"bg": "#F4F4F4", "accent": "#6D4AFF"})
    tag_style = f"background:{colors['bg']};color:{colors['accent']};border:1px solid {colors['accent']}33;"
    rows = []
    if media.my_part:
        rows.append(("Remark", f'<p class="feat-part">{html.escape(media.my_part)}</p>'))

    def dotted(items: str) -> str:
        return " · ".join(f"<span>{html.escape(t.strip())}</span>" for t in items.split(",") if t.strip())

    rows.append(("Built with", f'<p class="feat-tools">{dotted(proj["stack"])}</p>'))
    if proj.get("controls"):
        rows.append(("Supported controls", f'<p class="feat-tools">{dotted(proj["controls"])}</p>'))
    body = "".join(f'<div class="feat-row-item"><div class="feat-label">{label}</div>{value}</div>'
                   for label, value in rows)
    name_attr = html.escape(proj["name"], quote=True)
    link_html = ""
    if proj.get("repo"):
        link_html += (f'<a class="feat-link" href="{html.escape(proj["repo"], quote=True)}" target="_blank" rel="noopener" '
                      f'aria-label="{name_attr}: GitHub">GitHub ↗</a>')
    reel_id = _reel_video(media.video_url)
    if reel_id:  # plays in the Showreel on this page; visitors never leave for YouTube (owner, 2026-12-07)
        link_html += (f'<a class="feat-link" href="#showreel" data-reel="{reel_id}" '
                      f'aria-label="{name_attr}: watch the full video">Watch full video ▶</a>')
    heading = f'<h3 class="feat-title{" long" if len(proj["name"]) > 22 else ""}">{html.escape(proj["name"])}</h3>' if title else ""
    return (f'<div class="feat-text"><span class="proj-domain-tag" style="{tag_style}">{html.escape(domain)}</span>'
            f'{heading}<p class="feat-summary">{html.escape(proj["summary"])}</p>{body}'
            + (f'<div class="feat-links">{link_html}</div>' if link_html else "") + "</div>")


_LOOP_JS = """
<script>
(function () {
  // The silent loops in the project boxes: no player buttons, playing only while on screen (saves the
  // visitor's data and battery). A click does nothing (owner, 2026-12-06: the bigger panel opened by
  // accident; it may come back in the Showreel; the panel is in git history, VERSION 3). With reduced
  // motion the loops stay still, with the buttons. Checked again every 1.5 s, as Streamlit redraws the
  // page. A newer copy of this script replaces an older one still running in an open tab.
  const VERSION = 4;
  if (window.__loopWatch === VERSION) return;
  if (typeof window.__loopStop === "function") window.__loopStop();
  window.__loopWatch = VERSION;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const PICK = '[class*="st-key-feat_"] video, [class*="st-key-panel_"] video';
  const seen = new WeakSet();
  const io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) {
      if (reduce) return;
      if (e.isIntersecting) e.target.play().catch(function () {}); else e.target.pause();
    });
  }, { threshold: 0.25 });
  function scan() {
    document.querySelectorAll(PICK).forEach(function (v) {
      v.muted = true; v.playsInline = true; v.loop = true;
      v.controls = reduce;
      v.disablePictureInPicture = true;
      v.removeAttribute("title");
      if (seen.has(v)) return;
      seen.add(v);
      if (reduce) { v.autoplay = false; v.pause(); }
      io.observe(v);
    });
  }
  scan();
  const timer = setInterval(scan, 1500);
  window.__loopStop = function () { clearInterval(timer); io.disconnect(); };
})();
</script>"""


# Marks an st.html that only carries a script, styles or fixed-position parts: its empty block gives back the
# page's 1rem gap, so it adds no space of its own and every section starts the same distance under the last thing above it.
JS_ONLY = '<span class="js-only" hidden></span>'


def render_loop_script() -> None:
    """Once per page, after the projects: the loops' on-screen play and pause (_LOOP_JS)."""
    st.html(JS_ONLY + _LOOP_JS, unsafe_allow_javascript=True)


def render_feature_row(proj: dict, flip: bool = False) -> None:
    """One featured project (PLAN.md Milestone 4 part A): the preview box beside the text, the box on the
    left, or on the right when flip. On phones the box is always on top."""
    media = portfolio_media.for_project(proj.get("media", ""))
    side = "flip" if flip else "plain"
    with st.container(key=f"feat_{side}_{proj['media']}"):
        box_col, text_col = st.columns([1.25, 1] if not flip else [1, 1.25], gap="large", vertical_alignment="center")
        if flip:
            box_col, text_col = text_col, box_col
        with box_col:
            _feature_box(proj, media)
        with text_col:
            st.html(_project_text_html(proj, media))


def _open_project_panel(proj: dict) -> None:
    """Open the panel of a "More projects" card, with the project's name as the panel's title."""
    st.dialog(proj["name"], width="large")(_project_panel)(proj["media"])


def _project_panel(media_name: str, title: bool = False) -> None:
    """A "More projects" card opened: a panel over the page (closed with X, Escape or a click outside) with
    the showcase on top (loop, else the first picture, else the placeholder), the details under it, then the
    project's other pictures and clips."""
    proj = next((p for p in site_content.PROJECTS if p["media"] == media_name), None)
    if proj is None:
        return
    media = portfolio_media.for_project(media_name)
    with st.container(key=f"panel_{media_name}"):
        # The text starts level with the showcase's top, so the area label is in the same place in every panel.
        box_col, text_col = st.columns([1.65, 1], gap="large", vertical_alignment="top")
        with box_col:
            _feature_box(proj, media)
        with text_col:
            st.html(_project_text_html(proj, media, title=title))
        tall = bool(media.images) and portfolio_media.picture_is_tall(media.images[0])
        if tall:  # phone screens: all in the showcase, one at a time (owner, 2026-12-06: a grid was too messy)
            if media.loop:
                st.html(_phone_carousel(proj, media.images), unsafe_allow_javascript=True)
        elif not _wide_pictures(media):  # (wide pictures are all in the showcase box already)
            for image in media.images[1:]:
                text = portfolio_media.caption(image)
                st.image(str(image), caption=text or None, width="stretch", alt=text or proj["name"])
        for clip in media.clips:
            st.video(str(clip), alt=portfolio_media.caption(clip) or proj["name"])


def render_section(anchor: str, eyebrow: str, title: str, text: str = "") -> None:
    """A section's start: a small label, a big plain heading and one line under it."""
    lead = f'<p class="sec-text">{html.escape(text)}</p>' if text else ""
    st.html(f'<section class="sec" id="{anchor}"><div class="sec-eyebrow">{html.escape(eyebrow)}</div>'
            f'<h2 class="sec-title">{html.escape(title)}</h2>{lead}</section>')


def render_stack_list(title: str, rows: list[tuple[str, list[str]]]) -> None:
    items = "".join(
        f'<div class="stack-row"><div class="stack-row-title">{html.escape(name)}</div>'
        f'<div class="stack-row-items">{" · ".join(f"<span>{html.escape(i)}</span>" for i in tools)}</div></div>'
        for name, tools in rows)
    st.html(f'<div class="stack-list"><h3>{html.escape(title)}</h3>{items}</div>')


def render_resume(cvs: dict[str, Path | None]) -> None:
    """The resume section: one card per kind of resume (site_content.CV_KINDS), side by side, each with
    a download button for its PDF in assets/cv, or "Coming soon" until there is one."""
    render_section("resume", "Resume", "My resume",
                   "Three versions. Pick the closest to the role.")
    for column, (kind, label, title, text) in zip(st.columns(len(site_content.CV_KINDS), gap="medium"),
                                                  site_content.CV_KINDS):
        cv = cvs.get(kind)
        with column, st.container(height="stretch", key=f"cvcard_{kind}"):
            st.html(f'<div class="cv-card"><div class="cv-label">{html.escape(label)}</div>'
                    f'<h3>{html.escape(title)}</h3><p>{html.escape(text)}</p></div>')
            if cv is None:  # a quiet note, not something that looks like a button
                st.html('<div class="cv-foot cv-soon"><span class="cv-dot" aria-hidden="true"></span>Coming soon</div>')
                continue
            with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="distribute",
                              key=f"cvfoot_{kind}"):
                _cv_button("Download", cv, title, f"cv_download_{kind}", "primary")
                st.caption(f"PDF · {max(1, round(cv.stat().st_size / 1024))} KB")
    if any(cvs.get(kind) for kind, *_ in site_content.CV_KINDS):
        st.caption(f":material/verified_user: {site_content.CV_SAFE_NOTE}")


def _cv_button(label: str, cv: Path, title: str, key: str, kind: str) -> None:
    st.download_button(label, cv.read_bytes(), mime="application/pdf",
                       file_name=f"Gui-Shi-Jun-Resume-{title.replace(' ', '-')}.pdf",
                       type=kind, icon=":material/download:", key=key, on_click="ignore")


def render_chat_cvs(cvs: dict[str, Path | None], best: str | None = None) -> None:
    """Under the chat when a visitor asks for the resume: a download button for each PDF there is,
    the same files as the Resume section, and the note that it is just a PDF. After A good fit?, the
    resume suggested for that job comes first, marked; the others stay (owner, 2026-12-03)."""
    found = [(kind, title, cvs[kind]) for kind, _label, title, _text in site_content.CV_KINDS if cvs.get(kind)]
    if not found:
        return
    if best not in {kind for kind, _title, _cv in found}:
        best = None
    found.sort(key=lambda item: item[0] != best)  # the suggested one first, the rest in their usual order
    with st.container(gap="xsmall", key="twin_cvs"):
        if best:
            st.caption(":material/star: **Best fit for this job:** the first button")
        with st.container(horizontal=True, gap="small"):
            for kind, title, cv in found:
                _cv_button(title, cv, title, f"chat_cv_{kind}", "primary" if kind == best else "secondary")
        st.caption(f":material/verified_user: {site_content.CV_SAFE_NOTE}")


def render_in_progress() -> None:
    st.html('<div class="in-progress"><span class="badge">In progress</span>'
            '<p>Not ready yet. It will be playable right here.</p></div>')


def render_footer(email: bool = False, showreel: bool = False) -> None:
    """A grey box across the whole width. No email address in it: it is never in a plain link on the page;
    "Email me" opens the same box as the button at the top."""
    def link(label: str, url: str, new_tab: bool = True) -> str:
        extra = ' target="_blank" rel="noopener"' if new_tab else ""
        return f'<a href="{html.escape(url, quote=True)}"{extra}>{html.escape(label)}</a>'
    profiles = [link("GitHub", "https://github.com/chobukiri")] + [link(label.rstrip(" ↗"), url) for label, url in site_content.PROFILE_LINKS]
    contact = ['<button type="button" data-foot-email>Email me</button>'] if email else []
    contact.append('<button type="button" data-foot-chat>Ask my Digital Twin</button>')
    columns = [
        ("On this page", [link("Projects", "#projects", False)] + ([link("Showreel", "#showreel", False)] if showreel else []) + [link("Skills", "#skills", False), link("Resume", "#resume", False)]
         + ([link("Mini-game", "#play", False)] if site_content.MINI_GAME_SHOWN else [])),
        ("Profiles", profiles),
        ("Contact", contact),
        ("Availability", [f"<span>{html.escape(x)}</span>" for x in ("Internship from April 2027", "12 weeks or longer", "Based in Malaysia")]),
    ]
    # Only with an address: without the public contact fact nothing on the page mentions email.
    email_js = ("document.querySelectorAll('[data-foot-email]:not([data-ready])').forEach(function (b) {"
                " b.setAttribute('data-ready', '1');"
                " b.addEventListener('click', function () { const o = document.querySelector('[data-email-open]'); if (o) o.click(); }); });"
                if email else "")
    cols = "".join(f"<div><h4>{html.escape(title)}</h4>{''.join(items)}</div>" for title, items in columns)
    st.html(
        f"""
        <div class="site-foot" role="contentinfo">
          <div class="foot-brand">Gui Shi Jun</div>
          <div class="foot-cols">{cols}</div>
          <p class="foot-note">The Digital Twin answers only from notes Gui approved as public, and Gui reads the chats
          to improve its answers and gets any question it can't answer.</p>
          <p class="foot-copy">© {datetime.now().year} Gui Shi Jun. Built with Streamlit, Supabase and Gemini.</p>
        </div>
        <script>
        (function () {{
          {email_js}
          document.querySelectorAll('[data-foot-chat]:not([data-ready])').forEach(function (b) {{
            b.setAttribute('data-ready', '1');
            b.addEventListener('click', function () {{ const o = document.querySelector('[data-testid="stPopoverButton"]'); if (o) o.click(); }});
          }});
        }})();
        </script>
        """,
        unsafe_allow_javascript=True,
    )


def render_scroll_character_script():
    """Pins a compact circular bot button in the bottom-right corner and tracks scroll motion."""
    st.html(
        JS_ONLY + """
        <style>
        /* Keep popover trigger wrapper strictly circular & pinned to bottom-right */
        div[data-testid="stPopover"] {
            position: fixed !important;
            right: 28px !important;
            bottom: 54px !important; /* above Streamlit's own badge (46px high, only on the host), also at the lowest bob */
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

        /* Only the robot shows: no arrow, and the words are for screen readers. */
        [data-testid="stPopoverButton"] [data-testid="stMarkdownContainer"] {
            position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
        }
        /* The robot in the exact middle of the circle (owner, 2026-12-06): the hidden label and arrow beside it
           still took room and pushed it off centre. */
        [data-testid="stPopoverButton"] { position: relative !important; }
        [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] { font-size: 2rem !important; color: #FFFFFF;
            position: absolute !important; left: 50% !important; top: 50% !important; transform: translate(-50%, -50%);
            width: 1em !important; height: 1em !important; line-height: 1 !important; margin: 0 !important;
            display: flex !important; align-items: center; justify-content: center; }
        [data-testid="stPopoverButton"] > div > [aria-hidden="true"] { display: none !important; }  /* the arrow */

        /* ── The chat panel inside the 🤖 popover (app.py `_twin_panel`) ── */
        /* The popover uses the screen's height (above the 🤖 button). Everything from it down to the
           chat is a column that may not overflow, and the chat takes the room the rest leaves, so only
           the chat scrolls, however many rows the buttons need. */
        div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) {
            /* Up to 800 px tall, but below the menu bar's buttons (100vh - 180px) when that still leaves
               the old 720 px; on short screens it keeps the old rule (100vh - 134px). */
            --twin-h: min(800px, max(calc(100vh - 180px), min(720px, calc(100vh - 134px))));
            height: var(--twin-h) !important;
            max-height: var(--twin-h) !important;
            overflow-y: auto;
            display: flex !important;
            flex-direction: column;
        }
        div[data-testid="stPopoverBody"] div:has(.st-key-twin_chat):not([data-testid="stLayoutWrapper"]:has(> .st-key-twin_chat)) {
            display: flex;
            flex-direction: column;
            flex: 1 1 auto;
            min-height: 0;
        }
        div[data-testid="stPopoverBody"] div:has(> [data-testid="stLayoutWrapper"] > .st-key-twin_chat) > * { flex-shrink: 0; }
        /* The chat's height is set on its wrapper (Streamlit sizes scrolling containers there). */
        div[data-testid="stPopoverBody"] [data-testid="stLayoutWrapper"]:has(> .st-key-twin_chat) {
            height: auto !important;
            min-height: 140px !important;
            flex: 1 1 0 !important;
        }
        /* The chat itself: a tinted area of its own, the only part that scrolls. */
        .st-key-twin_chat {
            background: linear-gradient(180deg, #F7F3FF 0%, #FBF3F8 100%);
            border: 1px solid rgba(109, 74, 255, 0.16);
            border-radius: 14px;
            padding: 4px 10px !important;
        }
        div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) {
            width: min(720px, calc(100vw - 32px)) !important;
        }
        /* Messenger-style chat: the visitor on the right in colour, the Twin and Gui on the left. */
        .st-key-twin_chat [data-testid="stChatMessage"] {
            width: fit-content;
            max-width: 88%;
            background: #FFFFFF;
            border: 1px solid rgba(109, 74, 255, 0.10);
            border-radius: 18px 18px 18px 6px;
            padding: 0.55rem 0.85rem;
            margin: 4px 0;
            gap: 0.6rem;
            box-shadow: 0 2px 8px rgba(45, 30, 70, 0.05);
        }
        .st-key-twin_chat [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {
            flex-direction: row-reverse;
            margin-left: auto;
            background: linear-gradient(135deg, #6D4AFF 0%, #A855F7 100%);
            border: none;
            border-radius: 18px 18px 6px 18px;
        }
        .st-key-twin_chat [data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) p {
            color: #FFFFFF !important;
        }
        .st-key-twin_chat [data-testid="stChatMessage"] p { font-size: 1.02rem; line-height: 1.55; }
        .st-key-twin_chat [data-testid="stChatMessageAvatarUser"] { display: none; }
        /* The quick prompts: a tinted section with a title, so it is clear what they are. */
        .st-key-twin_quick {
            background: #F5F1FF; border: 1px solid rgba(109, 74, 255, 0.22);
            border-radius: 12px; padding: 0.5rem 0.75rem 0.6rem 0.75rem;
        }
        .st-key-twin_quick [data-testid="stCaptionContainer"] { margin: 0 !important; opacity: 1 !important; }
        .st-key-twin_quick [data-testid="stCaptionContainer"] p { margin: 0; color: #4F35C7 !important; }
        .st-key-twin_quick button { background: #FFFFFF; border-color: rgba(109, 74, 255, 0.28); }
        .st-key-twin_quick button:hover { border-color: #6D4AFF; color: #4F35C7; }
        /* Small screens: the quick prompts stay on one line that slides sideways. */
        @media (max-width: 640px) {
            .st-key-floating_quick_q [data-testid="stButtonGroup"] > div,
            .st-key-floating_quick_q [role="group"], .st-key-floating_quick_q [role="radiogroup"] {
                flex-wrap: nowrap !important; overflow-x: auto; scrollbar-width: none;
            }
            .st-key-floating_quick_q button { flex-shrink: 0; }
            /* Every button stays visible; the chat's header stays on one line. */
            .st-key-twin_call_row { gap: 0.5rem !important; }
            .st-key-twin_head { flex-wrap: nowrap !important; gap: 0.3rem !important; }
            .st-key-twin_head p { font-size: 0.82rem !important; white-space: nowrap; }
            /* "More messages", "Feedback" and "Clear" as their icons only (the words stay for screen readers). */
            .st-key-request_more_btn button [data-testid="stMarkdownContainer"],
            .st-key-feedback_btn button [data-testid="stMarkdownContainer"],
            .st-key-clear_floating_chat button [data-testid="stMarkdownContainer"] {
                position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
            }
            .st-key-twin_head button { padding: 0 !important; }
            div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) { padding: 14px 16px 20px 16px !important; }
        }
        /* The line under the message box: the note takes the room, "Clear" stays at its right end (owner, 2026-12-08) */
        .st-key-twin_foot { flex-wrap: nowrap !important; }
        .st-key-twin_foot > [data-testid="stElementContainer"]:first-child { flex: 1 1 auto !important; min-width: 0; width: auto !important; }
        .st-key-twin_foot > [data-testid="stElementContainer"]:last-child { flex: none !important; width: auto !important; }
        /* Once a chat has started the top folds into "Quick questions & more" (owner, 2026-12-08): a light
           purple line that opens in the browser, no lift on hover. */
        .st-key-twin_top [data-testid="stExpander"], .st-key-twin_top [data-testid="stExpander"]:hover {
            background: #F5F1FF; border: 1px solid rgba(109, 74, 255, 0.22) !important; border-radius: 12px;
            transform: none; box-shadow: none;
        }
        .st-key-twin_top [data-testid="stExpander"] details { border: none !important; }
        .st-key-twin_top [data-testid="stExpander"] summary { padding: 0.35rem 0.75rem; min-height: 0; background: transparent !important; }
        .st-key-twin_top [data-testid="stExpander"] summary p { color: #4F35C7 !important; font-weight: 600; font-size: 0.92rem; }
        .st-key-twin_top [data-testid="stExpander"] summary span[data-testid="stIconMaterial"] { color: #6D4AFF; }
        .st-key-twin_top [data-testid="stExpander"] .st-key-twin_quick { background: transparent; border: none; padding: 0; }
        /* No "Press Enter to submit form · 0/500" inside the message box: it ran over the typed text
           (owner, 2026-12-08). The Send button says it; the 500-character limit still holds. */
        .st-key-twin_input [data-testid="InputInstructions"] { display: none !important; }
        /* The job description box fills the panel's free room (owner, 2026-12-08): the panel's height
           (see "The popover uses the screen's height") minus the rows above and the note and buttons below. */
        .st-key-job_text [data-testid="stTextAreaRootElement"] {
            height: max(180px, calc(var(--twin-h) - 340px)) !important;
        }
        @media (max-width: 640px) {  /* the note under the box takes more lines on a phone */
            .st-key-job_text [data-testid="stTextAreaRootElement"] {
                height: max(160px, calc(var(--twin-h) - 400px)) !important;
            }
        }
        .st-key-job_text textarea { height: 100% !important; }
        /* The "Ctrl+Enter · 748/4000" note sits under the box, never over the text. */
        .st-key-job_text [data-testid="InputInstructions"], .st-key-job_scope [data-testid="InputInstructions"],
        .st-key-feedback_text [data-testid="InputInstructions"] {
            position: static !important; display: block; text-align: right; padding: 2px 2px 0 0;
        }
        /* Less air between the rows, so the chat keeps its height. */
        div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) { padding-top: 16px; padding-bottom: 20px; }
        div[data-testid="stPopoverBody"] div:has(> [data-testid="stLayoutWrapper"] > .st-key-twin_chat) { gap: 0.55rem; }
        /* The note beside "Chat with Gui" takes the rest of that line (its own line on phones). */
        .st-key-twin_call_row > [data-testid="stElementContainer"]:last-child:has([data-testid="stCaptionContainer"]) {
            flex: 1 1 200px !important;
            width: auto !important;
            min-width: 0;
        }
        .st-key-twin_head { min-height: 32px; }
        .st-key-twin_head [data-testid="stMarkdownContainer"] p { margin: 0; }
        /* Two states, kept apart: Gui (the person) in a box at the top, the assistant on the chat itself. */
        [class*="st-key-twin_gui_"] {
            border-radius: 12px; padding: 0.5rem 0.85rem;
            border: 1px solid rgba(24, 24, 27, 0.12); background: #F6F5F1;
        }
        .st-key-twin_gui_online, .st-key-twin_gui_here { background: #EFFBF3; border-color: rgba(22, 163, 74, 0.35); }
        [class*="st-key-twin_gui_"] [data-testid="stCaptionContainer"],
        [class*="st-key-twin_bot_"] [data-testid="stCaptionContainer"] { margin: 0 !important; opacity: 1 !important; color: #27272A; }
        [class*="st-key-twin_gui_"] p, [class*="st-key-twin_bot_"] p { margin: 0; color: #27272A !important; }
        [class*="st-key-twin_gui_"] p::before, [class*="st-key-twin_bot_"] p::before {
            content: ""; display: inline-block; width: 11px; height: 11px; border-radius: 50%;
            margin: 0 8px 0 3px; background: #A1A1AA;
        }
        .st-key-twin_gui_online p::before, .st-key-twin_gui_here p::before, .st-key-twin_bot_online p::before {
            background: #16A34A; box-shadow: 0 0 0 3px rgba(22, 163, 74, 0.18);
        }
        .st-key-twin_bot_limited p::before { background: #D97706; box-shadow: 0 0 0 3px rgba(217, 119, 6, 0.18); }
        .st-key-twin_bot_off p::before { background: #DC2626; box-shadow: 0 0 0 3px rgba(220, 38, 38, 0.18); }
        .st-key-twin_bot_gui p::before { background: #6D4AFF; box-shadow: 0 0 0 3px rgba(109, 74, 255, 0.2); }
        /* The top bar: quick prompts and the buttons, set apart by a thin line. */
        .st-key-twin_top {
            padding-bottom: 6px;
            border-bottom: 1px solid rgba(24, 24, 27, 0.07);
        }
        /* The job forms take the chat's place and scroll with it. */
        .st-key-job_fields_row > div { flex: 1 1 200px !important; min-width: 0; }
        /* "Chat with Gui" stays red, so it stands out from the site's purple; faded while the visitor has to wait. */
        .st-key-call_gui_btn button {
            background-color: rgb(197, 57, 72) !important;
            border-color: rgb(197, 57, 72) !important;
            color: #FFFFFF !important;
        }
        .st-key-call_gui_btn button:disabled {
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

        /* "Ask my Digital Twin" next to the 🤖 button, so visitors notice it; hidden while it is open. */
        .twin-teaser {
            position: fixed; right: 104px; bottom: 64px; z-index: 9998;
            display: inline-flex; align-items: center; gap: 6px;
            padding: 0.55rem 1rem; border-radius: 999px;
            background: #FFFFFF; color: #3B2A7A; border: 1px solid rgba(109, 74, 255, 0.25);
            font-size: 1rem; font-weight: 700; cursor: pointer;
            box-shadow: 0 10px 26px rgba(68, 38, 120, 0.18);
            animation: fadeUp 0.6s ease-out 1.2s both;
            transition: opacity 0.2s ease, transform 0.15s ease;
        }
        /* Set by the script below, so the label never covers a stat card. */
        .twin-teaser.above { right: 28px; bottom: 130px; }
        .twin-teaser.covering { visibility: hidden; }
        /* Only at the top of the page (owner, 2026-12-10): further down it covered project text and the footer;
           the round 🤖 button stays; the label comes back when the visitor scrolls back up. (visibility, not
           opacity: the fadeUp animation keeps opacity at 1.) */
        .twin-teaser.past-top { visibility: hidden; }
        .twin-teaser:hover { transform: translateY(-2px); }
        body:has([data-testid="stPopoverBody"] .st-key-twin_chat) .twin-teaser { visibility: hidden; }
        @media (max-width: 640px) { .twin-teaser { display: none; } }
        </style>
        """
    )
    st.html(
        JS_ONLY + """
        <button type="button" class="twin-teaser" aria-label="Open the Digital Twin chat">💬 Ask my Digital Twin</button>
        <script>
        (function() {
            // The "Ask my Digital Twin" label opens the chat, like the 🤖 button.
            document.querySelectorAll('.twin-teaser:not([data-ready])').forEach(function (b) {
                b.setAttribute('data-ready', '1');
                b.addEventListener('click', function () {
                    const t = document.querySelector('[data-testid="stPopoverButton"]');
                    if (t) t.click();
                });
            });
        })();
        (function() {
            // The label sits left of the button; above it where it would cover a stat card; hidden if both would.
            function place() {
                const label = document.querySelector('.twin-teaser');
                if (!label || !label.offsetWidth) return;
                const cards = Array.from(document.querySelectorAll('.stat-card')).map(c => c.getBoundingClientRect());
                function covers(right, bottom) {
                    const x2 = window.innerWidth - right, x1 = x2 - label.offsetWidth;
                    const y2 = window.innerHeight - bottom, y1 = y2 - label.offsetHeight;
                    return cards.some(c => c.left < x2 && c.right > x1 && c.top < y2 && c.bottom > y1);
                }
                const beside = covers(104, 64), above = covers(28, 130);
                label.classList.toggle('above', beside && !above);
                label.classList.toggle('covering', beside && above);
                // Shown only while the hero's text is on screen (its bottom below the top bar).
                const hero = document.querySelector('.hero-center');
                const pastTop = !!hero && hero.getBoundingClientRect().bottom < 80;
                label.classList.toggle('past-top', pastTop);
            }
            place();
            if (window.__twinLabelBound) return;
            window.__twinLabelBound = true;
            document.addEventListener('scroll', place, { capture: true, passive: true }); // Streamlit scrolls a div
            window.addEventListener('resize', place);
            setInterval(place, 1500); // layout changes: pictures and fonts that load later
        })();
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
        (function() {
            /* The chat goes to its newest message only when a new one appears (owner, 2026-12-08).
               Streamlit's own "stick to the bottom" (app.py: autoscroll=False now) pulled a visitor back
               down on the first swipe up. Scrolling by hand is never undone here. */
            const win = window.parent || window;
            const doc = win.document;
            if (win.__twinChatScroll) return;
            win.__twinChatScroll = true;
            let box = null, last = '', queued = false;
            const down = (b, smooth) => b.scrollTo({ top: b.scrollHeight, behavior: smooth ? 'smooth' : 'auto' });
            const check = () => {
                queued = false;
                const b = doc.querySelector('.st-key-twin_chat');
                if (!b) { box = null; last = ''; return; }
                const msgs = b.querySelectorAll('[data-testid="stChatMessage"]');
                const end = msgs.length ? msgs[msgs.length - 1].textContent.slice(-80) : '';
                const now = msgs.length + '|' + end;
                if (b !== box) {  // the chat was just opened: start at the newest message
                    box = b; last = now; down(b, false); setTimeout(() => down(b, false), 300);
                    return;
                }
                if (now !== last) {
                    last = now;
                    if (!msgs.length) return;  // a form in the chat's place: it starts at its top
                    down(b, true); setTimeout(() => down(b, true), 350);  // buttons under the reply come a moment later
                }
            };
            new MutationObserver(() => {
                if (!queued) { queued = true; win.requestAnimationFrame(check); }
            }).observe(doc.body, { childList: true, subtree: true, characterData: true });
        })();
        </script>
        """,
        unsafe_allow_javascript=True,
    )
