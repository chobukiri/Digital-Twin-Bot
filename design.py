import html
from pathlib import Path
from urllib.parse import quote

import streamlit as st

import portfolio_media
import site_content


# ── Domain colour accents ──────────────────────────────────────────────────
DOMAIN_COLORS = {
    "AR & Spatial":        {"bg": "#EEF0FF", "accent": "#4F46E5", "icon": "🕶️"},
    "Game Dev & VR":       {"bg": "#FFF0F7", "accent": "#B3266F", "icon": "🎮"},
    "Mobile & Full-Stack": {"bg": "#F0FDF4", "accent": "#15803D", "icon": "📱"},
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
            padding: 2.5rem 1.5rem 9rem 1.5rem;
        }

        /* ── 2. Floating white interactive board ─────────────────────────── */
        .block-container {
            max-width: 1280px;
            background: #FFFFFF;
            border-radius: 24px;
            border: 1px solid rgba(24, 24, 27, 0.08);
            box-shadow: 0 24px 64px rgba(45, 30, 70, 0.10);
            padding: 3rem 3.25rem 2.5rem 3.25rem !important;
            margin: 0 auto 1rem auto;
        }

        @media (max-width: 768px) {
            [data-testid="stAppViewContainer"] > .main,
            [data-testid="stMain"] {
                padding: 1rem 0.75rem 8rem 0.75rem;
            }
            .block-container {
                border-radius: 18px;
                padding: 1.75rem 1.25rem 1.75rem 1.25rem !important;
                margin-bottom: 1rem;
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
            padding-bottom: 0.5rem;
        }

        .hero-grid {
            display: grid;
            grid-template-columns: minmax(0, 1.2fr) minmax(0, 1fr);
            gap: 2.5rem;
            align-items: center;
        }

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
            margin-bottom: 1.2rem;
            animation: pulseGlow 2.4s infinite;
        }

        .main-header {
            font-size: clamp(2.8rem, 5vw, 4.6rem);
            font-weight: 800;
            letter-spacing: -0.03em;
            line-height: 1.04;
            color: #141416;
            margin: 0 0 0.7rem 0;
        }

        .sub-header {
            font-size: 1.4rem;
            font-weight: 650;
            background: linear-gradient(90deg, #6D4AFF, #E056A0);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            margin: 0 0 1rem 0;
            animation: shimmer 3s linear infinite;
            background-size: 800px 100%;
        }

        .sub-header span { white-space: nowrap; }

        .hero-desc {
            font-size: 1.2rem;
            line-height: 1.7;
            color: #27272A;
            max-width: 640px;
            margin: 0 0 1.4rem 0;
        }

        .hero-links { display: flex; flex-wrap: wrap; align-items: center; gap: 0.7rem 0.8rem; }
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

        /* ── 5. Tech bubbles: a box of tools to drag around (design.render_hero) ── */
        .tech-playground {
            position: relative;
            height: 380px;
            border-radius: 24px;
            overflow: hidden;
            background:
                radial-gradient(circle at 20% 15%, rgba(255, 255, 255, 0.9), transparent 45%),
                linear-gradient(135deg, #F4EFFF 0%, #FCEAF3 100%);
            border: 1px solid rgba(109, 74, 255, 0.16);
            box-shadow: inset 0 2px 18px rgba(109, 74, 255, 0.07);
            touch-action: none;
            user-select: none;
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
            font-size: 0.85rem; font-weight: 600; color: #7C6FA6;
            pointer-events: none; transition: opacity 0.4s ease;
        }
        .tech-playground.touched .playground-hint { opacity: 0; }

        @media (max-width: 900px) {
            .hero-grid { grid-template-columns: 1fr; gap: 1.5rem; }
            .tech-playground { height: 300px; }
        }
        @media (max-width: 640px) { /* smaller, so the projects come sooner */
            .tech-playground { height: 210px; }
            .tech-bubble { width: calc(var(--d) * 0.7); height: calc(var(--d) * 0.7); font-size: 0.72rem; }
        }

        /* ── 6. Stat cards row ───────────────────────────────────────────── */
        .stat-row { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 1rem; }
        @media (max-width: 768px) {
            .stat-row { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.7rem; }
            .stat-row .stat-card { padding: 0.8rem 0.6rem; }
            .stat-row .stat-number { font-size: 1.7rem; }
        }
        .stat-card {
            background: linear-gradient(135deg, #F9F7FF 0%, #FFF0FA 100%);
            border: 1px solid rgba(109,74,255,0.15);
            border-radius: 16px;
            padding: 1.15rem 1.25rem;
            text-align: center;
            transition: transform 0.18s ease, box-shadow 0.18s ease;
        }

        .stat-card:hover {
            transform: translateY(-3px);
            box-shadow: 0 10px 28px rgba(109,74,255,0.12);
        }

        .stat-number {
            font-size: 2.3rem;
            font-weight: 800;
            background: linear-gradient(135deg, #6D4AFF, #E056A0);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
            line-height: 1.1;
        }

        .stat-label {
            font-size: 0.98rem;
            font-weight: 600;
            color: #3F3F46;
            margin-top: 6px;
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

        /* ── 9. Project cards ────────────────────────────────────────────── */
        .proj-card {
            display: flex;
            border-radius: 18px;
            border: 1.5px solid rgba(24,24,27,0.09);
            overflow: hidden;
            background: #FCFBFA;
            transition: transform 0.2s ease, box-shadow 0.2s ease;
            margin-bottom: 0.6rem;
            min-height: 286px;
        }

        .proj-card:hover {
            transform: translateY(-4px);
            box-shadow: 0 16px 40px rgba(38,28,56,0.10);
        }

        .proj-accent {
            width: 6px;
            flex-shrink: 0;
        }

        .proj-body {
            padding: 1.2rem 1.4rem;
            flex: 1;
            display: flex; flex-direction: column; align-items: flex-start;
        }
        .proj-links { display: flex; flex-wrap: wrap; gap: 0.6rem; margin-top: auto; padding-top: 1rem; }
        .proj-link {
            padding: 0.4rem 0.9rem; border-radius: 10px; font-size: 0.98rem; font-weight: 700;
            color: #4F35C7 !important; background: #FFFFFF; border: 1.5px solid rgba(109, 74, 255, 0.35);
            text-decoration: none !important; transition: border-color 0.15s ease;
        }
        .proj-link:hover { border-color: #6D4AFF; }
        .proj-link:focus-visible, .hero-btn:focus-visible { outline: 3px solid rgba(109, 74, 255, 0.45); outline-offset: 2px; }

        .proj-title {
            font-size: 1.3rem;
            font-weight: 800;
            color: #141416;
            margin: 0.55rem 0 0.5rem 0;
            line-height: 1.25;
        }

        .proj-domain-tag {
            display: inline-block;
            font-size: 0.85rem;
            font-weight: 700;
            padding: 2px 10px;
            border-radius: 999px;
        }

        .proj-summary {
            font-size: 1.05rem;
            color: #27272A;
            line-height: 1.6;
            margin-bottom: 0.8rem;
        }

        .proj-part {
            font-size: 1.02rem; color: #27272A; line-height: 1.55;
            border-left: 3px solid rgba(109, 74, 255, 0.35);
            padding-left: 0.8rem; margin-bottom: 0.8rem;
            white-space: pre-line; overflow-wrap: anywhere;
        }
        /* A card's pictures: the same frame for every shape, nothing cut off. */
        [class*="st-key-proj_cover_"] img {
            width: 100%; aspect-ratio: 16 / 9; object-fit: contain;
            background: #F4F1FA; border-radius: 14px;
        }
        .proj-chips { display: flex; flex-wrap: wrap; gap: 6px; }
        .proj-chip {
            font-size: 0.86rem; font-weight: 600; color: #3F3F46;
            background: #F1EEF8; border-radius: 8px; padding: 3px 9px;
        }

        /* ── 11. Stack icon cards ────────────────────────────────────────── */
        .stack-card {
            background: #F9F7FF;
            border: 1px solid rgba(109,74,255,0.12);
            border-radius: 14px;
            padding: 1rem 1.15rem;
            margin-bottom: 0.7rem;
            transition: transform 0.16s ease, box-shadow 0.16s ease;
        }

        .stack-card:hover {
            transform: translateY(-2px);
            box-shadow: 0 8px 20px rgba(109,74,255,0.08);
        }

        .stack-card-title {
            font-size: 1.05rem;
            font-weight: 700;
            color: #3730A3;
            margin-bottom: 6px;
        }

        .stack-card-items {
            font-size: 1.05rem;
            color: #27272A;
            line-height: 1.55;
        }
        .stack-card-items b { white-space: nowrap; }  /* "Adobe Animate" stays on one line */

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
    ("RealityKit", "#4F46E5", "#ECEBFF", 100),
    ("Flutter", "#015A99", "#E2F2FF", 94),
    ("Python", "#2F6A9A", "#E8F1FA", 84),
    ("Supabase", "#12693F", "#E2F8EE", 94),
    ("Blender", "#954700", "#FFF0DE", 88),
    ("Meta<br>Quest", "#1C2B5A", "#E8ECF8", 84),
    ("Streamlit", "#AE2A39", "#FFE9EC", 92),
]

_BUBBLES_JS = """
<script>
(function () {
  // The tech bubbles in the hero: they drift, bump into each other and the walls, and can be
  // dragged and thrown. Still (but draggable) for visitors who ask for reduced motion.
  function init(root) {
    if (root.dataset.ready) return;
    if (root.clientHeight < 40 || root.clientWidth < 40) {  // styles not applied yet: try again
      requestAnimationFrame(() => init(root));
      return;
    }
    root.dataset.ready = "1";
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const els = Array.from(root.querySelectorAll(".tech-bubble"));
    let W = root.clientWidth, H = root.clientHeight;
    const cols = Math.max(1, Math.round(Math.sqrt(els.length * W / Math.max(H, 1))));
    const rows = Math.ceil(els.length / cols);
    const scale = window.matchMedia("(max-width: 640px)").matches ? 0.7 : 1;  // as in the styles
    const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
    const bs = els.map((el, i) => {
      const r = (parseFloat(el.style.getPropertyValue("--d")) || el.offsetWidth) / 2 * scale;
      const a = Math.random() * Math.PI * 2, s = reduce ? 0 : 16 + Math.random() * 14;
      return { el, r, vx: Math.cos(a) * s, vy: Math.sin(a) * s, drag: null,
               x: clamp(((i % cols) + 0.5) * W / cols, r, W - r),
               y: clamp((Math.floor(i / cols) + 0.5) * H / rows, r, H - r) };
    });
    const place = (b) => { b.el.style.transform = "translate(" + (b.x - b.r) + "px," + (b.y - b.r) + "px)"; };
    let visible = true, last = performance.now();
    if ("IntersectionObserver" in window) {
      new IntersectionObserver((e) => { visible = e[0].isIntersecting; }).observe(root);
    }
    function step(now) {
      if (!root.isConnected) return;  // Streamlit replaced the hero: this loop ends
      const dt = Math.min(0.05, (now - last) / 1000);
      last = now;
      if (visible) {
        W = root.clientWidth; H = root.clientHeight;
        for (const b of bs) {
          if (b.drag) continue;
          b.x += b.vx * dt; b.y += b.vy * dt;
          if (b.x < b.r) { b.x = b.r; b.vx = Math.abs(b.vx) * 0.85; }
          if (b.x > W - b.r) { b.x = W - b.r; b.vx = -Math.abs(b.vx) * 0.85; }
          if (b.y < b.r) { b.y = b.r; b.vy = Math.abs(b.vy) * 0.85; }
          if (b.y > H - b.r) { b.y = H - b.r; b.vy = -Math.abs(b.vy) * 0.85; }
          const sp = Math.hypot(b.vx, b.vy), cruise = reduce ? 0 : 24;
          if (sp > cruise) {  // a thrown bubble slows back down to a gentle drift
            const k = Math.max(cruise / sp, 1 - 1.6 * dt);
            b.vx *= k; b.vy *= k;
          } else if (!reduce && sp < cruise * 0.6) {
            b.vx += (Math.random() - 0.5) * 30 * dt; b.vy += (Math.random() - 0.5) * 30 * dt;
          }
        }
        for (let i = 0; i < bs.length; i++) {
          for (let j = i + 1; j < bs.length; j++) {
            const a = bs[i], b = bs[j];
            const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 0.01, min = a.r + b.r + 3;
            if (d >= min) continue;
            const nx = dx / d, ny = dy / d, overlap = min - d;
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
          b.x = clamp(b.x, b.r, Math.max(b.r, W - b.r)); b.y = clamp(b.y, b.r, Math.max(b.r, H - b.r));
          place(b);
        }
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
        const ny = clamp(e.clientY - box.top - b.drag.oy, b.r, H - b.r);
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
    root.classList.add("live");
    requestAnimationFrame(step);
  }
  document.querySelectorAll(".tech-playground").forEach(init);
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
          <p class="email-note">Thank you for getting in touch! Gui will be glad to hear from you.</p>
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


def render_hero(email: str | None = None, cv: Path | None = None):
    mail = '<button type="button" class="hero-btn second" data-email-open>Email me ✉</button>' if email else ""
    profiles = "".join(f'<a class="hero-btn second" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'
                       for label, url in site_content.PROFILE_LINKS)
    bubbles = "".join(
        f'<span class="tech-bubble" style="--d:{d}px;color:{fg};background:{bg};border-color:{fg}2E;">{label}</span>'
        for label, fg, bg, d in TECH_BUBBLES
    )
    st.html(
        f"""
        <div class="hero-wrap">
          <div class="hero-grid">
            <div class="hero-text">
              <div class="status-pill">🟢 {html.escape(site_content.STATUS_LINE)}</div>
              <h1 class="main-header">Gui Shi Jun</h1>
              <p class="sub-header"><span>Interactive Game Development</span> · <span>AR/VR Engineer</span> · <span>iOS &amp; Full-Stack</span></p>
              <p class="hero-desc">
                {html.escape(site_content.ABOUT)}
              </p>
              <div class="hero-links">
                <a class="hero-btn primary" href="https://github.com/chobukiri" target="_blank" rel="noopener">GitHub ↗</a>
                {profiles}
                {mail}
                <span class="hero-hint">💬 Questions? The Digital Twin answers from my own notes.</span>
              </div>
            </div>
            <div class="tech-playground" aria-label="The tools I use, as bubbles you can drag around">
              {bubbles}
              <div class="playground-hint">Drag the bubbles ✋</div>
            </div>
          </div>
        </div>
        """ + (_email_box(email) if email else "") + _BUBBLES_JS + (_EMAIL_JS if email else ""),
        unsafe_allow_javascript=True,
    )
    if cv is not None:
        st.download_button("Download my CV (PDF)", cv.read_bytes(), file_name="Gui-Shi-Jun-CV.pdf",
                           mime="application/pdf", icon=":material/download:", key="cv_download", on_click="ignore")
    st.divider()


def render_stat_row(repo_count: int, lang_count: int):
    stats = [(str(repo_count), "GitHub repos"), (str(lang_count), "Core languages"),
             (site_content.AVAILABLE_FROM, "Available from"), (site_content.LENGTH, "Internship length")]
    st.html('<div class="stat-row">' + "".join(
        f'<div class="stat-card"><div class="stat-number">{html.escape(num)}</div>'
        f'<div class="stat-label">{html.escape(label)}</div></div>' for num, label in stats) + "</div>")


def render_project_card(proj: dict) -> None:
    media = portfolio_media.for_project(proj.get("media", ""))
    if media.images:
        with st.container(key=f"proj_cover_{proj['media']}"):
            st.image(str(media.images[0]), width="stretch",
                     alt=f"{proj['name']}: {portfolio_media.caption(media.images[0]) or 'screenshot'}")
    part = (f'<div class="proj-part"><b>My part:</b> {html.escape(media.my_part)}</div>' if media.my_part else "")
    domain = proj.get("domain", "")
    colors = DOMAIN_COLORS.get(domain, {"bg": "#F4F4F4", "accent": "#6D4AFF", "icon": "🔧"})
    icon, accent, bg = colors["icon"], colors["accent"], colors["bg"]
    tag_style = f"background:{bg};color:{accent};border:1px solid {accent}33;"
    chips = "".join(f'<span class="proj-chip">{html.escape(t.strip())}</span>'
                    for t in proj["stack"].split(",") if t.strip())
    links = "".join(f'<a class="proj-link" href="{html.escape(url, quote=True)}" target="_blank" rel="noopener" '
                    f'aria-label="{html.escape(proj["name"], quote=True)}: {text}">{text} ↗</a>'
                    for text, url in (("Open on GitHub", proj.get("repo")), ("Watch the video", media.video_url)) if url)
    links = f'<div class="proj-links">{links}</div>' if links else ""
    st.html(
        f"""
        <div class="proj-card">
            <div class="proj-accent" style="background:{accent};"></div>
            <div class="proj-body">
                <span class="proj-domain-tag" style="{tag_style}">{icon} {html.escape(domain)}</span>
                <div class="proj-title">{html.escape(proj['name'])}</div>
                <div class="proj-summary">{html.escape(proj['summary'])}</div>
                {part}
                <div class="proj-chips">{chips}</div>
                {links}
            </div>
        </div>
        """
    )
    if len(media.images) > 1 or media.clips:
        with st.expander("More pictures and clips"):  # not a popover: design pins those to the corner
            for image in media.images[1:]:
                text = portfolio_media.caption(image)
                st.image(str(image), caption=text or None, width="stretch", alt=text or proj["name"])
            for clip in media.clips:
                st.video(str(clip), alt=portfolio_media.caption(clip) or proj["name"])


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
        [data-testid="stPopoverButton"] [data-testid="stIconMaterial"] { font-size: 2rem !important; color: #FFFFFF; }
        [data-testid="stPopoverButton"] > div > [aria-hidden="true"] { display: none !important; }  /* the arrow */

        /* ── The chat panel inside the 🤖 popover (app.py `_twin_panel`) ── */
        /* The popover uses the screen's height (above the 🤖 button). Everything from it down to the
           chat is a column that may not overflow, and the chat takes the room the rest leaves, so only
           the chat scrolls, however many rows the buttons need. */
        div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) {
            height: min(720px, calc(100vh - 134px)) !important;
            max-height: min(720px, calc(100vh - 134px)) !important;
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
            width: min(620px, calc(100vw - 32px)) !important;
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
            /* "Clear" as its icon only (the word stays for screen readers). */
            .st-key-clear_floating_chat button [data-testid="stMarkdownContainer"] {
                position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%);
            }
            .st-key-twin_head button { padding: 0 !important; }
            div[data-testid="stPopoverBody"]:has(.st-key-twin_chat) { padding: 14px 16px 20px 16px !important; }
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
        .twin-teaser:hover { transform: translateY(-2px); }
        body:has([data-testid="stPopoverBody"] .st-key-twin_chat) .twin-teaser { visibility: hidden; }
        @media (max-width: 640px) { .twin-teaser { display: none; } }
        </style>
        """
    )
    st.html(
        """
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
        </script>
        """,
        unsafe_allow_javascript=True,
    )
