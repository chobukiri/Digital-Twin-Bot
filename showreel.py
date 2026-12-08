"""The Showreel (PLAN.md Milestone 4 part B): a monitor with a liquid-glass folder bar, tiles for videos and
pictures, a YouTube player with the site's own controls and a picture viewer with < > for several angles.
Built from the prototype the owner liked (prototypes/showreel_mockup.py, 2026-12-06).

The items are in static/showreel/items.json (a list; see assets/README.md):
  {"title": "...", "folder": "AR, VR", "label": "AR", "youtube": "https://youtu.be/<id>", "length": "2:35"}
  {"title": "...", "folder": "3D Models", "pictures": "sports-car"}   <- static/showreel/sports-car/*.jpg
An item that breaks a rule is left out (`python showreel.py` lists why). No items: no section, no menu link.
Pictures are served by Streamlit's static serving (.streamlit/config.toml), so the page loads them by address
instead of carrying them inside the page."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import streamlit as st

import design
import portfolio_media

ROOT = Path(__file__).resolve().parent
SHOWREEL = ROOT / "static" / "showreel"
URL_BASE = "app/static/showreel/"  # how Streamlit serves the static folder (relative: works under any base path)
# The folder bar's folders, in this order; a folder without items is not shown.
FOLDERS = ("AR, VR", "3D Games & Environment", "Animation", "3D Models", "Data Visualization", "Web & AI", "Website Design", "App Design")
MAX_ITEMS = 40
MAX_PICTURES = 12
MAX_TITLE = 80
MAX_LABEL = 24
_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,59}")
_LENGTH = re.compile(r"(\d{1,2}:)?\d{1,2}:\d{2}")


def youtube_id(link: str) -> str | None:
    """The video's id from a YouTube link (watch?v=, youtu.be/, /shorts/, /embed/, /live/) or a bare id.
    Anything else (a Drive link, another site) gives None: main videos are on YouTube only (owner, 2026-12-06)."""
    link = (link or "").strip()
    if _ID.fullmatch(link):
        return link
    try:
        url = urlparse(link)
    except ValueError:
        return None
    host = (url.hostname or "").lower().removeprefix("www.").removeprefix("m.")
    if url.scheme not in ("http", "https"):
        return None
    if host == "youtu.be":
        found = url.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "youtube-nocookie.com", "music.youtube.com"):
        parts = url.path.strip("/").split("/")
        if parts[0] == "watch":
            found = (parse_qs(url.query).get("v") or [""])[0]
        elif parts[0] in ("shorts", "embed", "live") and len(parts) > 1:
            found = parts[1]
        else:
            return None
    else:
        return None
    return found if _ID.fullmatch(found) else None


def _pictures(slug: str) -> list[Path]:
    folder = SHOWREEL / slug
    if not folder.is_dir():
        return []
    files = [p for p in sorted(folder.iterdir(), key=lambda p: p.name.lower())
             if p.is_file() and p.suffix.lower() in portfolio_media.IMAGE_TYPES
             and p.stat().st_size <= portfolio_media.MAX_IMAGE_BYTES]
    return files[:MAX_PICTURES]


def _url(path: Path) -> str:
    return URL_BASE + "/".join(quote(part) for part in path.relative_to(SHOWREEL).parts)


def _item(raw: object) -> tuple[dict | None, str]:
    """One entry of items.json as the monitor needs it, or None and the reason it is left out."""
    if not isinstance(raw, dict):
        return None, "not an entry with a title and a folder"
    title = raw.get("title")
    if not isinstance(title, str) or not title.strip():
        return None, "no title"
    title = title.strip()
    if len(title) > MAX_TITLE:
        return None, f"title longer than {MAX_TITLE} characters"
    folder = raw.get("folder")
    if folder not in FOLDERS:
        return None, f"folder must be one of: {', '.join(FOLDERS)}"
    label = raw.get("label", "")
    if not isinstance(label, str) or len(label.strip()) > MAX_LABEL:
        return None, f"label must be text up to {MAX_LABEL} characters"
    item = {"title": title, "folder": folder, "label": label.strip() or folder}
    has_video, has_pictures = "youtube" in raw, "pictures" in raw
    if has_video == has_pictures:
        return None, 'give either "youtube" (a link) or "pictures" (a folder name), not both'
    if has_video:
        vid = youtube_id(raw["youtube"]) if isinstance(raw["youtube"], str) else None
        if not vid:
            return None, "not a YouTube link"
        length = raw.get("length", "")
        if not isinstance(length, str) or (length and not _LENGTH.fullmatch(length.strip())):
            return None, 'length must look like "2:35"'
        item.update(kind="video", video=vid, length=length.strip(),
                    cover=f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg")
        return item, ""
    slug = raw["pictures"]
    if not isinstance(slug, str) or not _SLUG.fullmatch(slug):
        return None, "pictures must be a folder name in static/showreel/ (small letters, digits, - or _)"
    files = _pictures(slug)
    if not files:
        return None, f"no pictures in static/showreel/{slug}/ (.png, .jpg, .webp or .gif, up to 3 MB each)"
    item.update(kind="pictures", cover=_url(files[0]),
                pictures=[{"name": portfolio_media.caption(p) or title, "url": _url(p)} for p in files])
    return item, ""


def load(path: Path | None = None) -> tuple[list[dict], list[str]]:
    """The items the monitor shows, and a line for each entry left out."""
    path = path or SHOWREEL / "items.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
    except FileNotFoundError:
        return [], []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        return [], [f"{path.name} cannot be read: {e}"]
    if not isinstance(raw, list):
        return [], [f"{path.name} must be a list: [ {{...}}, {{...}} ]"]
    items, problems = [], []
    for n, entry in enumerate(raw, 1):
        item, why = _item(entry)
        if item is None:
            name = entry.get("title") if isinstance(entry, dict) else None
            problems.append(f"Entry {n}{f' ({name})' if isinstance(name, str) else ''}: {why}")
        elif len(items) >= MAX_ITEMS:
            problems.append(f"Entry {n}: more than {MAX_ITEMS} items; the rest are left out")
            break
        else:
            items.append(item)
    return items, problems


def items() -> list[dict]:
    return load()[0]


HTML = """
<div class="desk">
  <div class="monitor">
    <div class="screen">
      <div class="home">
        <div class="bar"><span class="who">Gui Shi Jun</span><span class="sub">Showreel</span></div>
        <div class="stage">
          <div class="grid" role="tabpanel"></div>
          <div class="glassbar"><div class="chips" role="tablist" aria-label="Folders"><div class="pill" aria-hidden="true"><div class="blob"></div></div></div></div>
          <div class="hint" aria-hidden="true">&#8249; Pick a folder &#8250;</div>
        </div>
      </div>
      <div class="viewer" role="dialog" aria-modal="false" hidden>
        <div class="frames"></div>
        <button class="close vclose" type="button" aria-label="Back to the showreel">&times;</button>
        <button class="nav prev" type="button" aria-label="Previous picture">&#8249;</button>
        <button class="nav next" type="button" aria-label="Next picture">&#8250;</button>
        <div class="vfoot"><span class="vcap"></span><span class="dots"></span><span class="vcount"></span></div>
      </div>
      <div class="player" role="dialog" aria-modal="false" hidden>
        <div class="yt"></div>
        <div class="shade"></div>
        <div class="cover-pause"><span>&#9654;</span></div>
        <div class="yt-error" hidden><p>This video can't play here.</p></div>
        <button class="close pclose" type="button" aria-label="Back to the showreel">&times;</button>
        <div class="controls">
          <div class="track" role="slider" aria-label="Seek" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" tabindex="0"><div class="fill"></div><div class="knob"></div></div>
          <div class="row">
            <button class="play" type="button" aria-label="Play">&#9654;</button>
            <span class="time">0:00 / 0:00</span>
            <span class="grow"></span>
            <button class="mute" type="button" aria-label="Mute">&#128266;</button>
            <input class="vol" type="range" min="0" max="100" value="80" aria-label="Volume">
          </div>
        </div>
      </div>
    </div>
  </div>
  <div class="neck"></div><div class="foot"></div>
</div>
"""

CSS = """
:host { display: block; }
[hidden] { display: none !important; }
.desk { display: flex; flex-direction: column; align-items: center; padding: 8px 0 0; font-family: "Source Sans 3", system-ui, sans-serif; }
/* As wide as fits under the top bar in the window's height, so an opened video shows whole with its controls. */
.monitor { width: min(1040px, 100%, calc((100vh - 180px) * 16 / 9.4 + 28px)); min-width: min(560px, 100%); scroll-margin-top: 84px; box-sizing: border-box; background: #1C1B22; border-radius: 22px; padding: 14px; box-shadow: 0 30px 70px rgba(38,28,56,.22), inset 0 0 0 1px rgba(255,255,255,.06); }
.screen { position: relative; aspect-ratio: 16 / 9.4; border-radius: 10px; overflow: hidden; background: #FBFAF8; }
.neck { width: 120px; height: 46px; background: linear-gradient(#2A2833, #1C1B22); clip-path: polygon(22% 0, 78% 0, 88% 100%, 12% 100%); }
.foot { width: 260px; height: 12px; border-radius: 0 0 14px 14px; background: #1C1B22; box-shadow: 0 14px 24px rgba(38,28,56,.18); }
.home { position: absolute; inset: 0; display: flex; flex-direction: column; background: linear-gradient(180deg, #F3EEFB 0%, #FBFAF8 40%); }
.bar { display: flex; align-items: center; gap: 10px; padding: 14px 20px 6px; }
.who { font-weight: 700; color: #18181B; font-size: 15px; }
.sub { font-size: 13px; color: #6D4AFF; font-weight: 600; }
.stage { position: relative; flex: 1; min-height: 0; }
/* The folder bar: a glass capsule floating over the tiles. */
.glassbar { position: absolute; top: 6px; left: 12px; right: 12px; margin: 0 auto; width: fit-content; max-width: calc(100% - 24px); box-sizing: border-box; z-index: 2;
  border-radius: 999px; padding: 4px; background: rgba(255,255,255,.42);
  backdrop-filter: blur(14px) saturate(170%); -webkit-backdrop-filter: blur(14px) saturate(170%);
  border: 1px solid rgba(255,255,255,.7);
  box-shadow: 0 10px 30px rgba(38,28,56,.16), 0 1px 3px rgba(38,28,56,.08), inset 0 1px 0 rgba(255,255,255,.95), inset 0 -1px 0 rgba(38,28,56,.06); }
.chips { position: relative; display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; border-radius: 999px; }
.chips::-webkit-scrollbar { display: none; }
.chip { position: relative; z-index: 1; flex: none; border: 0; background: transparent; color: #3F3F46; border-radius: 999px;
  padding: 7px 22px; font: 600 12.5px/1.2 "Source Sans 3", system-ui, sans-serif; cursor: pointer; transition: color .25s; -webkit-tap-highlight-color: transparent; }
.chip:hover { color: #18181B; }
.chip.on { color: #4F35C7; cursor: grab; touch-action: none; }
.chip:focus-visible { outline: 2px solid #6D4AFF; outline-offset: -2px; }
.chips.dragging, .chips.dragging .chip { cursor: grabbing; }
.pill { position: absolute; top: 0; bottom: 0; left: 0; width: 60px; z-index: 0; pointer-events: none;
  transition: transform .55s cubic-bezier(.25,1.35,.45,1), width .55s cubic-bezier(.25,1.35,.45,1); }
.pill.drag { transition: none; }
.blob { position: absolute; inset: 0; border-radius: 999px;
  background: linear-gradient(180deg, rgba(255,255,255,.95), rgba(237,231,255,.75));
  backdrop-filter: blur(2px) saturate(190%) brightness(1.06); -webkit-backdrop-filter: blur(2px) saturate(190%) brightness(1.06);
  border: 1px solid rgba(255,255,255,.85);
  box-shadow: 0 3px 10px rgba(79,53,199,.22), 0 1px 2px rgba(38,28,56,.10), inset 0 1px 1px rgba(255,255,255,1), inset 0 -2px 5px rgba(109,74,255,.16), inset 0 0 0 1px rgba(109,74,255,.18);
  transition: transform .35s cubic-bezier(.3,1.6,.5,1), background .25s; }
.pill.drag .blob { transform: scale(1.14, 1.22); background: linear-gradient(180deg, rgba(255,255,255,.45), rgba(237,231,255,.25));
  box-shadow: 0 10px 26px rgba(79,53,199,.22), inset 0 1px 1px rgba(255,255,255,1), inset 0 -3px 6px rgba(109,74,255,.12); }
/* The idle hint under the folder bar: shown while the drop glides along the folders by itself. */
.hint { position: absolute; top: 52px; left: 50%; transform: translate(-50%, -4px); z-index: 2; pointer-events: none;
  padding: 3px 12px; border-radius: 999px; background: rgba(79,53,199,.92); color: #fff; font: 600 12px/1.4 "Source Sans 3", system-ui, sans-serif;
  white-space: nowrap; opacity: 0; transition: opacity .35s, transform .35s; box-shadow: 0 6px 16px rgba(79,53,199,.25); }
.hint.show { opacity: 1; transform: translate(-50%, 0); }
/* The tiles. */
.grid { position: absolute; inset: 0; overflow-y: auto; padding: 78px 20px 20px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px 14px; align-content: start; }
.tile { all: unset; cursor: pointer; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.cover { position: relative; aspect-ratio: 16 / 9; border-radius: 10px; overflow: hidden; background: linear-gradient(135deg, #E6DEFA, #F6DFE9); }
.cover img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; display: block; }
.len { position: absolute; right: 6px; bottom: 6px; z-index: 1; background: rgba(0,0,0,.72); color: #fff; font-size: 11px; font-weight: 600; padding: 1px 5px; border-radius: 4px; }
.kind { position: absolute; left: 6px; bottom: 6px; z-index: 1; background: rgba(255,255,255,.88); color: #3F3F46; font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px; }
.t { font-size: 13px; font-weight: 600; color: #18181B; line-height: 1.3; }
.f { font-size: 11.5px; color: #71717A; }
.tile:hover .cover { outline: 2px solid #6D4AFF; outline-offset: 2px; }
.tile:focus-visible .cover { outline: 3px solid #6D4AFF; outline-offset: 2px; }
/* The picture viewer. */
.viewer { position: absolute; inset: 0; background: #0E0D12; overflow: hidden; touch-action: pan-y; }
.frames { position: absolute; inset: 0; display: flex; transition: transform .45s cubic-bezier(.22,1,.36,1); }
.frame { flex: none; width: 100%; height: 100%; display: grid; place-items: center; }
.frame img { max-width: 100%; max-height: 100%; object-fit: contain; display: block; user-select: none; -webkit-user-drag: none; }
.nav { position: absolute; top: 50%; transform: translateY(-50%); width: 44px; height: 44px; border-radius: 50%; cursor: pointer;
  /* dark glass with a light ring: shows on white charts and on dark renders alike */
  border: 1.5px solid rgba(255,255,255,.7); background: rgba(24,24,27,.58); color: #fff; font-size: 28px; line-height: 1; padding-bottom: 4px;
  box-shadow: 0 2px 10px rgba(0,0,0,.35); backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); transition: background .2s; }
.nav:hover { background: rgba(109,74,255,.85); }
.prev { left: 14px; } .next { right: 14px; }
.vfoot { position: absolute; left: 0; right: 0; bottom: 0; display: flex; align-items: center; gap: 12px; padding: 22px 16px 12px;
  background: linear-gradient(transparent, rgba(0,0,0,.6)); color: #fff; font-size: 13px; }
.vcap { flex: 1; font-weight: 600; } .vcount { flex: 1; text-align: right; opacity: .8; }
.dots { display: flex; gap: 6px; }
.dot { all: unset; width: 7px; height: 7px; border-radius: 50%; background: rgba(255,255,255,.4); cursor: pointer; transition: width .3s, background .3s; }
.dot.on { width: 20px; border-radius: 4px; background: #fff; }
.nav:focus-visible, .dot:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
/* The video player: YouTube underneath, the site's own controls on top. */
.player { position: absolute; inset: 0; background: #000; }
.yt, .yt iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
.shade { position: absolute; inset: 0; cursor: pointer; }
.cover-pause { position: absolute; inset: 0; display: none; align-items: center; justify-content: center; background: rgba(12,10,18,.78); pointer-events: none; }
.player.paused .cover-pause { display: flex; }
.cover-pause span { width: 68px; height: 68px; border-radius: 50%; background: rgba(255,255,255,.92); color: #4F35C7; display: grid; place-items: center; font-size: 26px; padding-left: 5px; box-sizing: border-box; }
.yt-error { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; background: #0E0D12; color: #fff; font-size: 15px; }
.yt-error p { margin: 0; }
.yt-error a { color: #C9B8FF; font-weight: 600; }
.close { position: absolute; top: 10px; right: 10px; z-index: 3; width: 34px; height: 34px; border-radius: 50%; border: 1px solid rgba(255,255,255,.28); background: rgba(24,24,27,.55); color: #fff; font-size: 20px; cursor: pointer; transition: opacity .3s; }
.close:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
.controls { position: absolute; left: 0; right: 0; bottom: 0; padding: 26px 14px 10px; background: linear-gradient(transparent, rgba(0,0,0,.7)); transition: opacity .3s; }
.player.idle .controls, .player.idle .pclose { opacity: 0; }
.player.paused .controls, .player.paused .pclose { opacity: 1; }
/* The buttons never fade under the pointer (owner, 2026-12-07: they hid while the mouse was on them) */
.player.idle .controls:hover, .player.idle .pclose:hover, .player.idle .controls:focus-within { opacity: 1; }
.track { position: relative; height: 5px; border-radius: 3px; background: rgba(255,255,255,.3); cursor: pointer; margin-bottom: 8px; touch-action: none; }
.track:focus-visible { outline: 2px solid #fff; outline-offset: 3px; }
.fill { position: absolute; inset: 0 auto 0 0; width: 0; background: #8B6BFF; border-radius: 3px; }
.knob { position: absolute; top: 50%; left: 0; width: 13px; height: 13px; margin: -6.5px 0 0 -6.5px; border-radius: 50%; background: #fff; }
.row { display: flex; align-items: center; gap: 12px; color: #fff; font-size: 13px; }
.row button { all: unset; cursor: pointer; font-size: 16px; width: 26px; text-align: center; }
.row button:focus-visible { outline: 2px solid #fff; outline-offset: 2px; border-radius: 4px; }
.grow { flex: 1; }
.vol { width: 80px; accent-color: #8B6BFF; }
@media (max-width: 640px) {
  .monitor { width: 100%; min-width: 0; padding: 8px; border-radius: 14px; }
  .screen { aspect-ratio: 10 / 13; }
  .bar { padding-left: 12px; padding-right: 12px; }
  .grid { grid-template-columns: repeat(2, 1fr); padding: 72px 12px 14px; gap: 12px 10px; }
  .chip { padding: 8px 16px; font-size: 13px; }
  .nav { width: 38px; height: 38px; font-size: 24px; } .prev { left: 8px; } .next { right: 8px; } .vcap { display: none; }
  .neck { height: 26px; width: 70px; } .foot { width: 150px; }
  .row button { font-size: 20px; width: 34px; }
  .vol { display: none; }
}
@media (prefers-reduced-motion: reduce) { .frames, .pill, .blob, .dot { transition: none !important; } }
"""

JS = """
export default function (component) {
  const { data, parentElement } = component;
  const $ = (s) => parentElement.querySelector(s);
  const items = data.items || [];
  if (parentElement.__srStop) parentElement.__srStop();  // a new run of this function: drop the last one's timers and keys
  const chipsEl = $(".chips"), grid = $(".grid"), home = $(".home"), player = $(".player");
  const folders = ["All"].concat(data.folders.filter((f) => items.some((i) => i.folder === f)));
  let current = folders.includes(parentElement.__srFolder) ? parentElement.__srFolder : "All";
  let yt = null, timer = null, idle = null, startCheck = null, back = null;
  const fmt = (s) => { s = Math.max(0, Math.floor(s || 0)); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, x = String(s % 60).padStart(2, "0");
    return h ? h + ":" + String(m).padStart(2, "0") + ":" + x : m + ":" + x; };
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function bringIntoView() {  // an opened video or picture set shows whole, under the top bar
    const r = $(".monitor").getBoundingClientRect();
    if (r.top < 76 || r.bottom > window.innerHeight) $(".monitor").scrollIntoView({ block: "start", behavior: reduce ? "auto" : "smooth" });
  }

  // The folder bar: the chosen folder sits under a glass "drop" that slides to a new folder with a small
  // stretch and settle (a click), or can be held and dragged, snapping to the nearest folder.
  const pill = $(".pill"), blob = $(".blob");
  chipsEl.querySelectorAll(".chip").forEach((c) => c.remove());
  let pillX = 0, suppress = false;
  const chipEls = folders.map((f) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.textContent = f;
    b.setAttribute("role", "tab");
    b.onclick = () => { if (suppress) { suppress = false; return; } learned(); choose(f, true); };
    chipsEl.appendChild(b); return b;
  });
  function place(el, animate) {
    const w = el.offsetWidth, x = el.offsetLeft, from = pillX;
    pill.style.width = w + "px"; pill.style.transform = "translateX(" + x + "px)"; pillX = x;
    if (animate && !reduce && Math.abs(x - from) > 2) {  // liquid: stretch along the way, wobble when it lands
      blob.animate([{ transform: "scale(1,1)" }, { transform: "scale(1.22,.86)", offset: .35, transformOrigin: x > from ? "right" : "left" },
                    { transform: "scale(.94,1.06)", offset: .7 }, { transform: "scale(1,1)" }], { duration: 560, easing: "ease-out" });
    }
  }
  function choose(f, animate) {
    current = f; parentElement.__srFolder = f;
    chipEls.forEach((c, i) => { const on = folders[i] === f; c.classList.toggle("on", on); c.setAttribute("aria-selected", on); c.tabIndex = on ? 0 : -1; });
    const el = chipEls[folders.indexOf(f)]; place(el, animate);
    if (animate) chipsEl.scrollTo({ left: el.offsetLeft - (chipsEl.clientWidth - el.offsetWidth) / 2, behavior: reduce ? "auto" : "smooth" });
    drawGrid();
  }
  function nearest(center) {
    let best = 0, d = 1e9;
    chipEls.forEach((c, i) => { const m = Math.abs(c.offsetLeft + c.offsetWidth / 2 - center); if (m < d) { d = m; best = i; } });
    return best;
  }
  chipsEl.onpointerdown = (e) => {  // hold the chosen folder to drag the drop
    const held = e.target.closest && e.target.closest(".chip");
    if (!held || held !== chipEls[folders.indexOf(current)]) return;
    learned(); e.preventDefault(); chipsEl.setPointerCapture(e.pointerId); pill.classList.add("drag"); chipsEl.classList.add("dragging");
    const start = e.clientX, x0 = pillX, max = chipsEl.scrollWidth - pill.offsetWidth; let moved = false;
    chipsEl.onpointermove = (ev) => {
      const dx = ev.clientX - start; if (Math.abs(dx) > 3) moved = true;
      const x = Math.min(max, Math.max(0, x0 + dx)); pill.style.transform = "translateX(" + x + "px)"; pillX = x;
      const i = nearest(x + pill.offsetWidth / 2);   // the folder under the drop lights up while dragging
      chipEls.forEach((c, k) => c.classList.toggle("on", k === i));
      pill.style.width = (pill.offsetWidth + (chipEls[i].offsetWidth - pill.offsetWidth) * .25) + "px";
    };
    chipsEl.onpointerup = chipsEl.onpointercancel = () => {
      chipsEl.onpointermove = chipsEl.onpointerup = chipsEl.onpointercancel = null; pill.classList.remove("drag"); chipsEl.classList.remove("dragging");
      if (moved) suppress = true;  // the click after a drag must not choose the folder it started on
      choose(folders[moved ? nearest(pillX + pill.offsetWidth / 2) : folders.indexOf(current)], true);
    };
  };
  chipsEl.onkeydown = (e) => {
    const i = folders.indexOf(current), j = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : -1;
    if (j >= 0 && j < folders.length) { e.preventDefault(); learned(); choose(folders[j], true); chipEls[j].focus(); }
  };

  // The idle hint (owner, 2026-12-06): while the monitor is on screen, showing the tiles, and nobody scrolls,
  // points, types or watches for a few seconds, the drop glides along the next folders and back by itself,
  // with a small "Pick a folder" under the bar. It never changes the folder; any action cuts it short, and
  // it comes back whenever the visitor is idle again (owner: not "once", 2026-12-06).
  const hint = $(".hint"), IDLE_MS = 5000, AGAIN_MS = 12000;
  let onScreen = false, hintTimer = null, hintRun = 0;
  function learned() { cancelHint(); }
  function cancelHint() {
    clearTimeout(hintTimer); hint.classList.remove("show");
    if (hintRun) { hintRun = 0; const el = chipEls[folders.indexOf(current)]; chipEls.forEach((c) => c.classList.toggle("on", c === el)); place(el, false); }
  }
  function armHint(ms) { clearTimeout(hintTimer); if (folders.length > 1) hintTimer = setTimeout(runHint, ms || IDLE_MS); }
  function activity() { cancelHint(); armHint(); }
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  async function runHint() {
    if (!onScreen || home.hidden || document.hidden) { armHint(); return; }
    const run = hintRun = Date.now(), i = folders.indexOf(current);
    const path = [i + 1, i + 2].filter((k) => k < folders.length);
    if (!path.length) path.push(i - 1);  // the last folder is chosen: peek to the left instead
    hint.classList.add("show");
    for (const k of path.concat([i])) {
      await wait(reduce ? 900 : 650); if (hintRun !== run) return;
      const el = chipEls[k]; chipEls.forEach((c) => c.classList.toggle("on", c === el)); place(el, !reduce);
      chipsEl.scrollTo({ left: el.offsetLeft - (chipsEl.clientWidth - el.offsetWidth) / 2, behavior: reduce ? "auto" : "smooth" });
    }
    await wait(1600); if (hintRun !== run) return;
    hintRun = 0; hint.classList.remove("show"); armHint(AGAIN_MS);
  }
  const seen = new IntersectionObserver((es) => { const e = es[es.length - 1]; onScreen = e.isIntersecting && e.intersectionRect.height >= Math.min(e.boundingClientRect.height, window.innerHeight) * .5; if (onScreen) armHint(); else cancelHint(); },
                                        { threshold: [0, .25, .5, .75, 1] });
  seen.observe($(".monitor"));
  ["pointerdown", "pointermove", "wheel", "keydown"].forEach((t) => parentElement.addEventListener(t, activity, { passive: true }));
  grid.addEventListener("scroll", activity, { passive: true });
  window.addEventListener("scroll", activity, { passive: true });

  function drawGrid() {
    grid.replaceChildren(...items.filter((i) => current === "All" || i.folder === current).map((i) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "tile";
      const n = i.kind === "pictures" ? i.pictures.length : 0;
      b.setAttribute("aria-label", i.title + ", " + i.label + (i.kind === "video" ? ", video" + (i.length ? ", " + i.length : "") : n > 1 ? ", " + n + " pictures" : ", picture"));
      b.innerHTML = '<div class="cover"><img alt="" loading="lazy" decoding="async"></div><div class="t"></div><div class="f"></div>';
      const c = b.querySelector(".cover"), img = c.querySelector("img");
      img.src = i.cover; img.onerror = () => img.remove();  // the soft background stays if a picture is missing
      const tag = document.createElement("span");
      if (i.kind === "video") { tag.className = "len"; tag.textContent = i.length || "\\u25B6 Video"; }
      else { tag.className = "kind"; tag.textContent = n > 1 ? "\\u25A3 " + n + " pictures" : "Picture"; }
      c.appendChild(tag);
      b.querySelector(".t").textContent = i.title; b.querySelector(".f").textContent = i.label;  // its own kind: AR, VR, 3D Games...
      b.onclick = () => (i.kind === "video" ? openVideo(i) : openImages(i));
      return b;
    }));
  }

  // The video: YouTube's player without its own buttons (privacy-enhanced host), the site's controls on top.
  function loadApi() {
    if (window.YT && window.YT.Player) return Promise.resolve();
    if (!window.__ytReady) window.__ytReady = new Promise((ok, fail) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (prev) prev(); ok(); };
      const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api";
      s.onerror = () => { window.__ytReady = null; fail(new Error("YouTube did not load")); };
      document.head.appendChild(s);
    });
    return window.__ytReady;
  }
  // The controls fade 3 s after the last move, but never while the pointer rests on them (owner, 2026-12-07).
  let overUi = false;
  function wake() { player.classList.remove("idle"); clearTimeout(idle); idle = setTimeout(() => { if (!overUi) player.classList.add("idle"); }, 3000); }
  function tick() {
    if (!yt || !yt.getDuration) return;
    const d = yt.getDuration() || 0, t = yt.getCurrentTime() || 0, p = d ? (t / d) * 100 : 0, state = yt.getPlayerState();
    $(".fill").style.width = p + "%"; $(".knob").style.left = p + "%"; $(".time").textContent = fmt(t) + " / " + fmt(d);
    $(".track").setAttribute("aria-valuenow", Math.round(p)); $(".track").setAttribute("aria-valuetext", fmt(t) + " of " + fmt(d));
    const playing = state === 1;
    player.classList.toggle("paused", state === 2 || state === 0);
    $(".play").innerHTML = playing ? "&#10074;&#10074;" : "&#9654;"; $(".play").setAttribute("aria-label", playing ? "Pause" : "Play");
    const muted = yt.isMuted && yt.isMuted();
    $(".mute").innerHTML = muted ? "&#128263;" : "&#128266;"; $(".mute").setAttribute("aria-label", muted ? "Turn the sound on" : "Mute");
  }
  function toggle() { if (!yt || !yt.getPlayerState) return; yt.getPlayerState() === 1 ? yt.pauseVideo() : yt.playVideo(); wake(); }
  function showError() { $(".yt-error").hidden = false; }  // no link to YouTube (owner, 2026-12-07)
  async function openVideo(item) {
    back = document.activeElement;
    home.hidden = true; player.hidden = false; $(".yt-error").hidden = true; player.classList.remove("paused");
    player.setAttribute("aria-label", item.title); wake(); bringIntoView(); $(".pclose").focus({ preventScroll: true });
    try { await loadApi(); } catch (e) { showError(item); return; }
    if (player.hidden) return;  // closed while YouTube was loading
    const slot = document.createElement("div"); $(".yt").replaceChildren(slot);
    yt = new YT.Player(slot, { videoId: item.video, host: "https://www.youtube-nocookie.com",
      playerVars: { controls: 0, rel: 0, modestbranding: 1, iv_load_policy: 3, cc_load_policy: 0, disablekb: 1, fs: 0, playsinline: 1, autoplay: 1 },
      events: {
        onReady: () => {
          yt.setVolume(+$(".vol").value); yt.playVideo();
          // With sound first; when the browser refuses to start with sound, start muted (the sound button turns it on).
          clearTimeout(startCheck);
          startCheck = setTimeout(() => { if (yt && yt.getPlayerState && [-1, 5].includes(yt.getPlayerState())) { yt.mute(); yt.playVideo(); } }, 1200);
        },
        onError: () => showError(item),
        // No captions, not even YouTube's automatic ones for a viewer who set "always show" (owner, 2026-12-07):
        // the captions part of the player loads once a video plays, so it is switched off then.
        onStateChange: (ev) => { if (ev.data === 1) { try { yt.unloadModule("captions"); yt.unloadModule("cc"); } catch (e) {} } },
      } });
    clearInterval(timer); timer = setInterval(tick, 250);
  }
  function closeVideo() {
    clearInterval(timer); clearTimeout(startCheck); clearTimeout(idle);
    if (yt) { try { yt.destroy(); } catch (e) {} yt = null; }
    $(".yt").replaceChildren(); player.hidden = true; home.hidden = false;
    if (back && back.isConnected && back.focus) back.focus({ preventScroll: true });
  }
  function seekTo(f) { if (yt && yt.getDuration) yt.seekTo(Math.min(1, Math.max(0, f)) * yt.getDuration(), true); }
  function seekAt(x) { const r = $(".track").getBoundingClientRect(); seekTo((x - r.left) / r.width); }
  $(".shade").onclick = toggle; $(".play").onclick = toggle; $(".pclose").onclick = closeVideo;
  $(".mute").onclick = () => { if (!yt || !yt.isMuted) return; yt.isMuted() ? yt.unMute() : yt.mute(); tick(); };
  $(".vol").oninput = (e) => { if (yt && yt.setVolume) { yt.setVolume(+e.target.value); yt.unMute(); } };
  $(".track").onpointerdown = (e) => { seekAt(e.clientX); const mv = (ev) => seekAt(ev.clientX);
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); };
  $(".track").onkeydown = (e) => {
    if (!yt || !yt.getCurrentTime) return;
    const step = e.key === "ArrowRight" ? 5 : e.key === "ArrowLeft" ? -5 : 0;
    if (step) { e.preventDefault(); e.stopPropagation(); yt.seekTo(Math.max(0, yt.getCurrentTime() + step), true); wake(); }
  };
  player.onpointermove = wake; player.onfocusin = wake;
  [$(".controls"), $(".pclose")].forEach((el) => {
    el.onpointerenter = () => { overUi = true; wake(); };
    el.onpointerleave = () => { overUi = false; wake(); };
  });

  // The pictures: one item's pictures (e.g. a model's angles) side by side, sliding with < > (buttons,
  // the arrow keys or a swipe; past the last picture comes the first again), dots to jump, X or Escape back.
  const viewer = $(".viewer"), frames = $(".frames"), dots = $(".dots");
  let pics = [], at = 0;
  function showPic(i) {
    at = ((i % pics.length) + pics.length) % pics.length;  // loops: next after the last is the first, and back
    frames.style.transform = "translateX(" + (-100 * at) + "%)";
    $(".vcount").textContent = pics.length > 1 ? (at + 1) + " / " + pics.length : ""; $(".vcap").textContent = pics[at].name;
    [...dots.children].forEach((d, k) => { d.classList.toggle("on", k === at); d.setAttribute("aria-current", k === at); });
    [...frames.children].forEach((f, k) => f.setAttribute("aria-hidden", k !== at));
  }
  function openImages(item) {
    back = document.activeElement; pics = item.pictures;
    viewer.setAttribute("aria-label", item.title);
    frames.replaceChildren(...pics.map((p, k) => { const f = document.createElement("div"); f.className = "frame";
      const img = document.createElement("img"); img.src = p.url; img.alt = item.title + ": " + p.name; img.draggable = false;
      if (k > 1) img.loading = "lazy"; f.appendChild(img); return f; }));
    dots.replaceChildren(...pics.map((p, k) => { const d = document.createElement("button"); d.type = "button"; d.className = "dot";
      d.setAttribute("aria-label", "Picture " + (k + 1) + ": " + p.name); d.onclick = () => showPic(k); return d; }));
    dots.hidden = pics.length < 2; $(".prev").hidden = $(".next").hidden = pics.length < 2;
    frames.style.transition = "none"; showPic(0); frames.offsetWidth; frames.style.transition = "";
    home.hidden = true; viewer.hidden = false; bringIntoView(); (pics.length > 1 ? $(".next") : $(".vclose")).focus({ preventScroll: true });
  }
  function closeImages() { viewer.hidden = true; home.hidden = false; if (back && back.isConnected && back.focus) back.focus({ preventScroll: true }); }
  $(".prev").onclick = () => showPic(at - 1); $(".next").onclick = () => showPic(at + 1); $(".vclose").onclick = closeImages;
  let sx = null;
  viewer.onpointerdown = (e) => { if (e.pointerType !== "mouse") sx = e.clientX; };
  viewer.onpointerup = (e) => { if (sx === null) return; const dx = e.clientX - sx; sx = null; if (Math.abs(dx) > 40) showPic(at + (dx < 0 ? 1 : -1)); };

  // Keys on the whole page while a video or the pictures are open (the clicked tile is hidden, so the monitor
  // may not have the focus): Escape goes back, Space plays / pauses, the arrows change the picture.
  function onKey(e) {
    const t = e.composedPath ? e.composedPath()[0] : e.target;
    if (t && t.closest && t.closest("input, textarea, [contenteditable]") && e.key !== "Escape") return;
    if (!viewer.hidden) {
      if (e.key === "Escape") { e.preventDefault(); closeImages(); }
      else if (e.key === "ArrowRight") { e.preventDefault(); showPic(at + 1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); showPic(at - 1); }
    } else if (!player.hidden) {
      if (e.key === "Escape") { e.preventDefault(); closeVideo(); }
      else if (e.key === " " && !(t && t.closest && t.closest("button"))) { e.preventDefault(); toggle(); }
    }
  }
  document.addEventListener("keydown", onKey, true);
  // "Watch the video" under a project (a[data-reel]): play that video here in the monitor (owner, 2026-12-07).
  function onWatch(e) {
    const a = e.target && e.target.closest ? e.target.closest("a[data-reel]") : null;
    if (!a) return;
    const item = items.find((i) => i.kind === "video" && i.video === a.dataset.reel);
    if (!item) return;
    e.preventDefault();
    // From a project's panel (a "More projects" card): close the panel first, then play in the monitor.
    const panel = a.closest('[role="dialog"]');
    const shut = panel && panel.querySelector('button[aria-label="Close"]');
    if (shut) shut.click();
    setTimeout(() => {
      if (!viewer.hidden) closeImages();
      if (!player.hidden) closeVideo();
      if (current !== "All" && item.folder !== current) choose("All", false);
      openVideo(item);
    }, shut ? 350 : 0);
  }
  document.addEventListener("click", onWatch);
  const stop = () => { clearInterval(timer); clearTimeout(startCheck); clearTimeout(idle); if (yt) { try { yt.destroy(); } catch (e) {} yt = null; }
    document.removeEventListener("keydown", onKey, true); document.removeEventListener("click", onWatch);
    hintRun = 0; clearTimeout(hintTimer); seen.disconnect(); window.removeEventListener("scroll", activity);
    ["pointerdown", "pointermove", "wheel", "keydown"].forEach((t) => parentElement.removeEventListener(t, activity)); };
  parentElement.__srStop = stop;
  viewer.hidden = true; player.hidden = true; home.hidden = false;
  drawGrid(); requestAnimationFrame(() => choose(current, false));
  window.__showreel = { choose: (f) => choose(f, true), openVideo: (n) => openVideo(items[n]), openImages: (n) => openImages(items[n]),
    next: () => showPic(at + 1), at: () => at, toggle, closeVideo, closeImages, seek: seekTo,
    state: () => (yt && yt.getPlayerState ? { state: yt.getPlayerState(), t: yt.getCurrentTime(), muted: yt.isMuted() } : null) };  // for checks
  return stop;
}
"""

_COMPONENT = st.components.v2.component("showreel", html=HTML, css=CSS, js=JS)


def render(shown: list[dict]) -> None:
    """The section after Projects: its heading and the monitor. Nothing when there are no items."""
    if not shown:
        return
    design.render_section("showreel", "Showreel", "Work on screen",
                          "Games, AR and VR, 3D and design. Pick a folder.")
    _COMPONENT(data={"items": shown, "folders": list(FOLDERS)}, key="showreel")


if __name__ == "__main__":  # python showreel.py: check items.json
    found, problems = load()
    print(f"{len(found)} item(s) shown")
    for line in problems:
        print("Left out -", line)
