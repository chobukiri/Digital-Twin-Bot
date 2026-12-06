"""Prototype for PLAN.md Milestone 4 part B (the Showreel monitor), approved look as of 2026-12-06: run with
`python -m streamlit run prototypes/showreel_mockup.py --server.port 8610`. Not used by app.py yet; the real section is built from it.
Placeholder tiles only; the one video is YouTube's own API demo video (public, embeddable)."""
import json
import streamlit as st

st.set_page_config(page_title="Showreel test", layout="wide")

ITEMS = [
    {"title": "AR Automotive Customizer: walkthrough", "folder": "AR, VR", "label": "AR", "kind": "video", "len": "2:35", "hue": 262},
    {"title": "Escape From Mutation: boss fight", "folder": "3D Games & Environment", "label": "3D Games", "kind": "video", "len": "1:48", "hue": 330},
    {"title": "Unity VR Racing with the G29 wheel", "folder": "AR, VR", "label": "VR", "kind": "video", "len": "3:12", "hue": 300},
    {"title": "Forest scene, lighting pass", "folder": "3D Games & Environment", "label": "Environment", "kind": "image", "len": "", "hue": 150, "views": ["Overview", "Path to the gate", "Night lighting"]},
    {"title": "Bouncing ball, timing study", "folder": "Animation", "kind": "video", "len": "0:24", "hue": 28},
    {"title": "Sports car model (Maya)", "folder": "3D Models", "kind": "image", "len": "", "hue": 210, "views": ["Front", "Side", "Back", "Top", "Wireframe"]},
    {"title": "Portfolio site concept", "folder": "Website Design", "kind": "image", "len": "", "hue": 280, "views": ["Home page", "Project page"]},
    {"title": "Expense app screens", "folder": "App Design", "kind": "image", "len": "", "hue": 190, "views": ["Home", "Add expense", "Map", "Monthly filter"]},
]
TEST_VIDEO = "M7lc1UVf-VE"  # YouTube's IFrame API demo video

HTML = """
<div class="desk">
  <div class="monitor">
    <div class="screen">
      <div class="home">
        <div class="bar"><span class="who">Gui Shi Jun</span><span class="sub">Showreel</span></div>
        <div class="stage">
          <div class="grid"></div>
          <div class="glassbar"><div class="chips" role="tablist" aria-label="Folders"><div class="pill" aria-hidden="true"><div class="blob"></div></div></div></div>
        </div>
      </div>
      <div class="viewer" hidden>
        <div class="frames"></div>
        <button class="close vclose" type="button" aria-label="Back to the showreel">&times;</button>
        <button class="nav prev" type="button" aria-label="Previous picture">&#8249;</button>
        <button class="nav next" type="button" aria-label="Next picture">&#8250;</button>
        <div class="vfoot"><span class="vcap"></span><span class="dots"></span><span class="vcount"></span></div>
      </div>
      <div class="player" hidden>
        <div class="yt"><div class="yt-slot"></div></div>
        <div class="shade"></div>
        <div class="cover-pause"><span>&#9654;</span></div>
        <button class="close pclose" type="button" aria-label="Back to the showreel">&times;</button>
        <div class="controls">
          <div class="track" role="slider" aria-label="Seek" tabindex="0"><div class="fill"></div><div class="knob"></div></div>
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
.cover-pause { position: absolute; inset: 0; display: none; align-items: center; justify-content: center; background: rgba(12,10,18,.78); pointer-events: none; }
.player.paused .cover-pause { display: flex; }
.cover-pause span { width: 68px; height: 68px; border-radius: 50%; background: rgba(255,255,255,.92); color: #4F35C7; display: grid; place-items: center; font-size: 26px; padding-left: 5px; box-sizing: border-box; }
.player.paused .controls, .player.paused .close { opacity: 1; }
.desk { display: flex; flex-direction: column; align-items: center; padding: 8px 0 24px; font-family: "Source Sans 3", system-ui, sans-serif; }
.monitor { width: min(1040px, 100%); background: #1C1B22; border-radius: 22px; padding: 14px; box-shadow: 0 30px 70px rgba(38,28,56,.22), inset 0 0 0 1px rgba(255,255,255,.06); }
.screen { position: relative; aspect-ratio: 16 / 9.4; border-radius: 10px; overflow: hidden; background: #FBFAF8; }
.neck { width: 120px; height: 46px; background: linear-gradient(#2A2833, #1C1B22); clip-path: polygon(22% 0, 78% 0, 88% 100%, 12% 100%); }
.foot { width: 260px; height: 12px; border-radius: 0 0 14px 14px; background: #1C1B22; box-shadow: 0 14px 24px rgba(38,28,56,.18); }
.home { position: absolute; inset: 0; display: flex; flex-direction: column; background: linear-gradient(180deg, #F3EEFB 0%, #FBFAF8 40%); }
.bar { display: flex; align-items: center; gap: 10px; padding: 14px 20px 6px; }
.who { font-weight: 700; color: #18181B; font-size: 15px; }
.sub { font-size: 13px; color: #6D4AFF; font-weight: 600; }
.stage { position: relative; flex: 1; min-height: 0; }
.glassbar { position: absolute; top: 6px; left: 12px; right: 12px; margin: 0 auto; width: fit-content; max-width: calc(100% - 24px); box-sizing: border-box; z-index: 2;
  border-radius: 999px; padding: 4px;
  background: rgba(255,255,255,.42);
  backdrop-filter: blur(14px) saturate(170%); -webkit-backdrop-filter: blur(14px) saturate(170%);
  border: 1px solid rgba(255,255,255,.7);
  box-shadow: 0 10px 30px rgba(38,28,56,.16), 0 1px 3px rgba(38,28,56,.08), inset 0 1px 0 rgba(255,255,255,.95), inset 0 -1px 0 rgba(38,28,56,.06); }
.chips { position: relative; display: flex; gap: 6px; overflow-x: auto; scrollbar-width: none; border-radius: 999px; }
.chips::-webkit-scrollbar { display: none; }
.chip { position: relative; z-index: 1; flex: none; border: 0; background: transparent; color: #3F3F46; border-radius: 999px;
  padding: 7px 22px; font: 600 12.5px/1.2 "Source Sans 3", system-ui, sans-serif; cursor: pointer; transition: color .25s; -webkit-tap-highlight-color: transparent; }
.chip:hover { color: #18181B; }
.chip.on { color: #4F35C7; }
.chip:focus-visible { outline: 2px solid #6D4AFF; outline-offset: -2px; }
.pill { position: absolute; top: 0; bottom: 0; left: 0; width: 60px; z-index: 0; pointer-events: none;
  transition: transform .55s cubic-bezier(.25,1.35,.45,1), width .55s cubic-bezier(.25,1.35,.45,1); }
.pill.drag { transition: none; }
.chip.on { cursor: grab; touch-action: none; }
.chips.dragging, .chips.dragging .chip { cursor: grabbing; }
.blob { position: absolute; inset: 0; border-radius: 999px;
  background: linear-gradient(180deg, rgba(255,255,255,.95), rgba(237,231,255,.75));
  backdrop-filter: blur(2px) saturate(190%) brightness(1.06); -webkit-backdrop-filter: blur(2px) saturate(190%) brightness(1.06);
  border: 1px solid rgba(255,255,255,.85);
  box-shadow: 0 3px 10px rgba(79,53,199,.22), 0 1px 2px rgba(38,28,56,.10), inset 0 1px 1px rgba(255,255,255,1), inset 0 -2px 5px rgba(109,74,255,.16), inset 0 0 0 1px rgba(109,74,255,.18);
  transition: transform .35s cubic-bezier(.3,1.6,.5,1), background .25s; }
.pill.drag .blob { transform: scale(1.14, 1.22); background: linear-gradient(180deg, rgba(255,255,255,.45), rgba(237,231,255,.25));
  box-shadow: 0 10px 26px rgba(79,53,199,.22), inset 0 1px 1px rgba(255,255,255,1), inset 0 -3px 6px rgba(109,74,255,.12); }
.grid { position: absolute; inset: 0; overflow-y: auto; padding: 78px 20px 20px; display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px 14px; align-content: start; }
.tile { all: unset; cursor: pointer; display: flex; flex-direction: column; gap: 6px; }
.cover { position: relative; aspect-ratio: 16 / 9; border-radius: 10px; overflow: hidden; }
.cover::after { content: ""; position: absolute; inset: 0; background: radial-gradient(circle at 30% 20%, rgba(255,255,255,.45), transparent 55%); }
.len { position: absolute; right: 6px; bottom: 6px; z-index: 1; background: rgba(0,0,0,.72); color: #fff; font-size: 11px; font-weight: 600; padding: 1px 5px; border-radius: 4px; }
.kind { position: absolute; left: 6px; bottom: 6px; z-index: 1; background: rgba(255,255,255,.85); color: #3F3F46; font-size: 10px; font-weight: 700; padding: 1px 6px; border-radius: 4px; }
.t { font-size: 13px; font-weight: 600; color: #18181B; line-height: 1.3; }
.f { font-size: 11.5px; color: #71717A; }
.tile:hover .cover { outline: 2px solid #6D4AFF; outline-offset: 2px; }
.tile:focus-visible .cover { outline: 3px solid #6D4AFF; outline-offset: 2px; }
.player { position: absolute; inset: 0; background: #000; }
.viewer { position: absolute; inset: 0; background: #0E0D12; overflow: hidden; touch-action: pan-y; }
.frames { position: absolute; inset: 0; display: flex; transition: transform .45s cubic-bezier(.22,1,.36,1); }
.frame { flex: none; width: 100%; height: 100%; display: grid; place-items: center; color: rgba(255,255,255,.85); font: 700 22px/1.2 "Source Sans 3", system-ui, sans-serif; }
.nav { position: absolute; top: 50%; transform: translateY(-50%); width: 44px; height: 44px; border-radius: 50%; cursor: pointer;
  border: 1px solid rgba(255,255,255,.35); background: rgba(255,255,255,.18); color: #fff; font-size: 28px; line-height: 1; padding-bottom: 4px;
  backdrop-filter: blur(10px); -webkit-backdrop-filter: blur(10px); transition: background .2s, opacity .2s; }
.nav:hover:not(:disabled) { background: rgba(255,255,255,.32); }
.nav:disabled { opacity: .25; cursor: default; }
.prev { left: 14px; } .next { right: 14px; }
.vfoot { position: absolute; left: 0; right: 0; bottom: 0; display: flex; align-items: center; gap: 12px; padding: 22px 16px 12px;
  background: linear-gradient(transparent, rgba(0,0,0,.6)); color: #fff; font-size: 13px; }
.vcap { flex: 1; font-weight: 600; } .vcount { flex: 1; text-align: right; opacity: .8; }
.dots { display: flex; gap: 6px; }
.dot { all: unset; width: 7px; height: 7px; border-radius: 50%; background: rgba(255,255,255,.4); cursor: pointer; transition: width .3s, background .3s; }
.dot.on { width: 20px; border-radius: 4px; background: #fff; }
.nav:focus-visible, .dot:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }
.yt, .yt iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
.shade { position: absolute; inset: 0; cursor: pointer; }
.close { position: absolute; top: 10px; right: 10px; width: 34px; height: 34px; border-radius: 50%; border: 1px solid rgba(255,255,255,.28); background: rgba(24,24,27,.55); color: #fff; font-size: 20px; cursor: pointer; }
.controls { position: absolute; left: 0; right: 0; bottom: 0; padding: 26px 14px 10px; background: linear-gradient(transparent, rgba(0,0,0,.7)); transition: opacity .3s; }
.player.idle .controls, .player.idle .close { opacity: 0; }
.track { position: relative; height: 5px; border-radius: 3px; background: rgba(255,255,255,.3); cursor: pointer; margin-bottom: 8px; }
.fill { position: absolute; inset: 0 auto 0 0; width: 0; background: #8B6BFF; border-radius: 3px; }
.knob { position: absolute; top: 50%; left: 0; width: 13px; height: 13px; margin: -6.5px 0 0 -6.5px; border-radius: 50%; background: #fff; }
.row { display: flex; align-items: center; gap: 12px; color: #fff; font-size: 13px; }
.row button { all: unset; cursor: pointer; font-size: 16px; width: 26px; text-align: center; }
.grow { flex: 1; }
.vol { width: 80px; accent-color: #8B6BFF; }
@media (max-width: 640px) {
  .nav { width: 38px; height: 38px; font-size: 24px; } .prev { left: 8px; } .next { right: 8px; } .vcap { display: none; }
  .monitor { padding: 8px; border-radius: 14px; }
  .screen { aspect-ratio: 10 / 13; }
  .grid { grid-template-columns: repeat(2, 1fr); padding: 4px 12px 14px; gap: 12px 10px; }
  .bar { padding-left: 12px; padding-right: 12px; }
  .grid { padding-top: 72px; }
  .chip { padding: 8px 16px; font-size: 13px; }
  .neck { height: 26px; width: 70px; } .foot { width: 150px; }
  .row button { font-size: 20px; width: 34px; }
}
"""

JS = """
export default function (component) {
  const { data, parentElement } = component;
  const $ = (s) => parentElement.querySelector(s);
  const items = data.items, chipsEl = $(".chips"), grid = $(".grid");
  const home = $(".home"), player = $(".player");
  const folders = ["All"].concat([...new Set(items.map((i) => i.folder))]);
  let current = "All", yt = null, timer = null, idle = null;
  function fmt(s) { s = Math.max(0, Math.floor(s || 0)); return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0"); }
  // The folder bar: a glass capsule; the chosen folder sits under a glass "drop" that slides to a new folder
  // with a small stretch and settle (a click), or can be held and dragged, snapping to the nearest folder.
  const pill = $(".pill"), blob = $(".blob"), reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reduce) pill.style.transition = "none";
  const chipEls = folders.map((f) => {
    const b = document.createElement("button"); b.type = "button"; b.className = "chip"; b.textContent = f;
    b.setAttribute("role", "tab"); b.onclick = () => { if (suppress) { suppress = false; return; } choose(f, true); }; chipsEl.appendChild(b); return b;
  });
  let pillX = 0, suppress = false;
  function place(el, animate) {
    const w = el.offsetWidth, x = el.offsetLeft, from = pillX;
    pill.style.width = w + "px"; pill.style.transform = "translateX(" + x + "px)"; pillX = x;
    if (animate && !reduce && Math.abs(x - from) > 2) {  // liquid: stretch along the way, wobble when it lands
      const dir = x > from ? 1 : -1;
      blob.animate([{ transform: "scale(1,1)" }, { transform: "scale(1.22,.86)", offset: .35, transformOrigin: dir > 0 ? "right" : "left" },
                    { transform: "scale(.94,1.06)", offset: .7 }, { transform: "scale(1,1)" }], { duration: 560, easing: "ease-out" });
    }
  }
  function choose(f, animate) {
    current = f;
    chipEls.forEach((c, i) => { const on = folders[i] === f; c.classList.toggle("on", on); c.setAttribute("aria-selected", on); });
    const el = chipEls[folders.indexOf(f)]; place(el, animate);
    el.scrollIntoView({ block: "nearest", inline: "nearest", behavior: reduce ? "auto" : "smooth" });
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
    e.preventDefault(); chipsEl.setPointerCapture(e.pointerId); pill.classList.add("drag"); chipsEl.classList.add("dragging");
    const start = e.clientX, x0 = pillX, max = chipsEl.scrollWidth - pill.offsetWidth; let moved = false;
    chipsEl.onpointermove = (ev) => {
      const dx = ev.clientX - start; if (Math.abs(dx) > 3) moved = true;
      const x = Math.min(max, Math.max(0, x0 + dx)); pill.style.transform = "translateX(" + x + "px)"; pillX = x;
      const i = nearest(x + pill.offsetWidth / 2);   // the folder under the drop lights up while dragging
      chipEls.forEach((c, k) => c.classList.toggle("on", k === i));
      const target = chipEls[i]; pill.style.width = (pill.offsetWidth + (target.offsetWidth - pill.offsetWidth) * .25) + "px";
    };
    chipsEl.onpointerup = chipsEl.onpointercancel = (ev) => {
      chipsEl.onpointermove = chipsEl.onpointerup = chipsEl.onpointercancel = null; pill.classList.remove("drag"); chipsEl.classList.remove("dragging");
      if (moved) suppress = true;  // the click after a drag must not choose the folder it started on
      const i = moved ? nearest(pillX + pill.offsetWidth / 2) : folders.indexOf(current);
      choose(folders[i], true);
    };
  };
  chipsEl.onkeydown = (e) => {
    const i = folders.indexOf(current);
    if (e.key === "ArrowRight" && i < folders.length - 1) { choose(folders[i + 1], true); chipEls[i + 1].focus(); }
    if (e.key === "ArrowLeft" && i > 0) { choose(folders[i - 1], true); chipEls[i - 1].focus(); }
  };
  function drawGrid() {
    grid.replaceChildren(...items.filter((i) => current === "All" || i.folder === current).map((i) => {
      const b = document.createElement("button"); b.type = "button"; b.className = "tile";
      b.setAttribute("aria-label", i.title + (i.kind === "video" ? ", video, " + i.len : ", picture"));
      b.innerHTML = '<div class="cover"></div><div class="t"></div><div class="f"></div>';
      const c = b.querySelector(".cover");
      c.style.background = "linear-gradient(135deg, hsl(" + i.hue + " 55% 72%), hsl(" + (i.hue + 40) + " 60% 58%))";
      if (i.kind === "video") { const l = document.createElement("span"); l.className = "len"; l.textContent = i.len; c.appendChild(l); }
      else { const k = document.createElement("span"); k.className = "kind"; const n = (i.views || [1]).length; k.textContent = n > 1 ? "\u25A3 " + n + " pictures" : "Picture"; c.appendChild(k); }
      b.querySelector(".t").textContent = i.title; b.querySelector(".f").textContent = i.label || i.folder;  // its own kind: AR, VR, 3D Games, Environment...
      b.onclick = i.kind === "video" ? () => openVideo(data.video) : () => openImages(i);
      return b;
    }));
  }
  function loadApi() {
    if (window.YT && window.YT.Player) return Promise.resolve();
    if (!window.__ytReady) window.__ytReady = new Promise((ok) => {
      const prev = window.onYouTubeIframeAPIReady;
      window.onYouTubeIframeAPIReady = () => { if (prev) prev(); ok(); };
      const s = document.createElement("script"); s.src = "https://www.youtube.com/iframe_api"; document.head.appendChild(s);
    });
    return window.__ytReady;
  }
  function wake() { player.classList.remove("idle"); clearTimeout(idle); idle = setTimeout(() => player.classList.add("idle"), 2500); }
  function tick() {
    if (!yt || !yt.getDuration) return;
    const d = yt.getDuration() || 0, t = yt.getCurrentTime() || 0, p = d ? (t / d) * 100 : 0;
    $(".fill").style.width = p + "%"; $(".knob").style.left = p + "%"; $(".time").textContent = fmt(t) + " / " + fmt(d);
    const playing = yt.getPlayerState() === 1;
    player.classList.toggle("paused", !playing && yt.getPlayerState() !== 3 && yt.getPlayerState() !== -1);
    $(".play").innerHTML = playing ? "&#10074;&#10074;" : "&#9654;"; $(".play").setAttribute("aria-label", playing ? "Pause" : "Play");
    window.__ytProbe = { state: yt.getPlayerState(), t: t, d: d };
  }
  function toggle() { if (!yt) return; yt.getPlayerState() === 1 ? yt.pauseVideo() : yt.playVideo(); wake(); }
  async function openVideo(id) {
    back = document.activeElement;
    home.hidden = true; player.hidden = false; wake();
    await loadApi();
    const slot = document.createElement("div"); $(".yt").replaceChildren(slot);
    yt = new YT.Player(slot, { videoId: id, playerVars: { controls: 0, rel: 0, modestbranding: 1, iv_load_policy: 3, cc_load_policy: 0, disablekb: 1, fs: 0, playsinline: 1, autoplay: 1, mute: 1 },
      events: { onReady: () => { yt.setVolume(+$(".vol").value); yt.playVideo(); } } });
    clearInterval(timer); timer = setInterval(tick, 250);
  }
  function closeVideo() { clearInterval(timer); if (yt) { yt.destroy(); yt = null; } $(".yt").replaceChildren(); player.hidden = true; home.hidden = false; if (back && back.focus) back.focus({ preventScroll: true }); }
  function seekAt(x) { if (!yt) return; const r = $(".track").getBoundingClientRect(); yt.seekTo(Math.min(1, Math.max(0, (x - r.left) / r.width)) * yt.getDuration(), true); }
  $(".shade").onclick = toggle; $(".play").onclick = toggle; $(".pclose").onclick = closeVideo;  // its own name: the picture viewer has a close button too
  $(".mute").onclick = () => { if (!yt) return; yt.isMuted() ? yt.unMute() : yt.mute(); };
  $(".vol").oninput = (e) => { if (yt) { yt.setVolume(+e.target.value); yt.unMute(); } };
  $(".track").onpointerdown = (e) => { seekAt(e.clientX); const mv = (ev) => seekAt(ev.clientX);
    const up = () => { window.removeEventListener("pointermove", mv); window.removeEventListener("pointerup", up); };
    window.addEventListener("pointermove", mv); window.addEventListener("pointerup", up); };
  player.onpointermove = wake;
  // The picture viewer: one item's pictures (e.g. a model's angles) side by side, sliding with < > (buttons,
  // the arrow keys or a swipe), dots to jump, X or Escape back to the tiles.
  const viewer = $(".viewer"), frames = $(".frames"), dots = $(".dots");
  let pics = [], at = 0, back = null;
  function showPic(i) {
    at = Math.max(0, Math.min(pics.length - 1, i));
    frames.style.transform = "translateX(" + (-100 * at) + "%)";
    $(".prev").disabled = at === 0; $(".next").disabled = at === pics.length - 1;
    $(".vcount").textContent = (at + 1) + " / " + pics.length; $(".vcap").textContent = pics[at].name;
    [...dots.children].forEach((d, k) => { d.classList.toggle("on", k === at); d.setAttribute("aria-current", k === at); });
    [...frames.children].forEach((f, k) => f.setAttribute("aria-hidden", k !== at));
  }
  function openImages(item) {
    back = document.activeElement;
    pics = (item.views || [item.title]).map((v, k) => ({ name: v, hue: item.hue + k * 18 }));
    frames.replaceChildren(...pics.map((p) => { const f = document.createElement("div"); f.className = "frame"; f.setAttribute("role", "img");
      f.setAttribute("aria-label", item.title + ": " + p.name); f.textContent = p.name;
      f.style.background = "linear-gradient(135deg, hsl(" + p.hue + " 45% 40%), hsl(" + (p.hue + 40) + " 55% 28%))"; return f; }));
    dots.replaceChildren(...pics.map((p, k) => { const d = document.createElement("button"); d.type = "button"; d.className = "dot";
      d.setAttribute("aria-label", "Picture " + (k + 1) + ": " + p.name); d.onclick = () => showPic(k); return d; }));
    dots.hidden = pics.length < 2; $(".prev").hidden = $(".next").hidden = pics.length < 2;
    frames.style.transition = "none"; showPic(0); frames.offsetWidth; frames.style.transition = "";
    home.hidden = true; viewer.hidden = false; $(".next").focus({ preventScroll: true });
  }
  function closeImages() { viewer.hidden = true; home.hidden = false; if (back && back.focus) back.focus({ preventScroll: true }); }
  $(".prev").onclick = () => showPic(at - 1); $(".next").onclick = () => showPic(at + 1); $(".vclose").onclick = closeImages;
  let sx = null;
  viewer.onpointerdown = (e) => { if (e.pointerType !== "mouse") sx = e.clientX; };
  viewer.onpointerup = (e) => { if (sx === null) return; const dx = e.clientX - sx; sx = null; if (Math.abs(dx) > 40) showPic(at + (dx < 0 ? 1 : -1)); };
  // Keys on the whole page while a video or the pictures are open (the clicked tile is hidden, so the monitor
  // may not have the focus): Escape goes back, Space plays / pauses, the arrows change the picture.
  function onKey(e) {
    if (e.target && e.target.closest && e.target.closest("input, textarea")) return;
    if (!viewer.hidden) {
      if (e.key === "Escape") { e.preventDefault(); closeImages(); }
      else if (e.key === "ArrowRight") { e.preventDefault(); showPic(at + 1); }
      else if (e.key === "ArrowLeft") { e.preventDefault(); showPic(at - 1); }
    } else if (!player.hidden) {
      if (e.key === "Escape") { e.preventDefault(); closeVideo(); }
      else if (e.key === " ") { e.preventDefault(); toggle(); }
    }
  }
  if (parentElement.__srKey) document.removeEventListener("keydown", parentElement.__srKey, true);
  parentElement.__srKey = onKey;
  document.addEventListener("keydown", onKey, true);
  drawGrid(); requestAnimationFrame(() => choose(current, false));
  window.__chips = { choose: (f) => choose(f, true), folders, rect: (i) => { const r = chipEls[i].getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }, current: () => current };
  window.__srRoot = parentElement;  // test hook
  window.__showreel = { openImages: (n) => openImages(items[n]), next: () => showPic(at + 1), at: () => at, openVideo: () => openVideo(data.video), toggle, closeVideo, seekFrac: (f) => yt && yt.seekTo(f * yt.getDuration(), true) };
  return () => { clearInterval(timer); if (yt) yt.destroy(); document.removeEventListener("keydown", onKey, true); };
}
"""

showreel = st.components.v2.component("showreel_test", html=HTML, css=CSS, js=JS)

st.markdown("### Showreel")
showreel(data={"items": ITEMS, "video": TEST_VIDEO}, key="showreel")
