"""Fixes made after the live checks: P7 (site), P10, B7, B9-style status, B13, B16, and the
public 'no information' reply pointing to GitHub."""
from pathlib import Path
from types import SimpleNamespace

import pytest

import site_content
import twin_core
import twin_write
from fakes.llm_fake import ANSWER
from helpers import add_fact, press, run, say, site_reply


# --- the public "no information" reply ----------------------------------------------------------
def test_public_no_info_points_to_github_and_stays_identical(db, llm):
    replies = {twin_core.answer_question(q, audience="public", record_unknown=False).text
               for q in ("flibbertigibbet?", "what are your skills?")}
    assert len(replies) == 1  # still one reply for every case (P6)
    assert "https://github.com/test-user" in replies.pop()


# --- P7: the site shows visitors no internals ----------------------------------------------------
def test_p7_site_fallback_hides_api_errors_from_visitors(db, llm):
    # The site's chat goes through twin_core now (M2.1); see also test_site_chat.py.
    db.seed("facts", {"topic": "projects", "text": "Built FPS-Mutation with a 5-person team.",
                      "visibility": "public"})
    llm.on("Return JSON only", None)
    reply = site_reply("What is FPS-Mutation?")
    assert "scripted failure" not in reply and "Gemini API notice" not in reply
    assert "FPS-Mutation" in reply


def test_site_says_april_2027():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    page = " ".join(str(getattr(e, "value", "")) for e in at.markdown) + " ".join(
        str(c.value) for c in at.caption)
    assert "Feb 2027" not in page and "February 2027" not in page
    status = next(c.value for c in at.caption if "online, full answers" in c.value)
    assert "Gemini" not in status and "key" not in status  # no model name for visitors


# --- B7: a database blip keeps the learned words -----------------------------------------------
def test_b7_a_failed_reload_keeps_the_last_good_aliases(db, monkeypatch):
    import vocab
    db.seed("term_aliases", {"alias": "placement", "canonical": "internship"})
    assert vocab.load_aliases("owner") == {"placement": "internship"}
    monkeypatch.setattr(vocab, "_CACHE_TTL_SEC", -1)  # force a reload
    db.fail = lambda role, table, op: table == "term_aliases"
    assert vocab.load_aliases("owner") == {"placement": "internship"}


# --- B13: one category line, however often it changes ------------------------------------------
def test_b13_category_changes_replace_their_line(bot, db):
    fact = add_fact(db, "I like durian.", visibility="owner_only")
    card = run(bot.console.send("✅ Saved fact #1"))
    for i in range(60):
        press(bot, f"tw:catm:change:{fact['id']}", card, fields={"path": f"Food & Drink > Fruit {i}"})
    assert card.content.count("📂 Category changed:") == 1 and "Fruit 59" in card.content


def test_b13_long_cards_stay_under_the_limit(bot):
    assert len(bot.console_chat.with_category_line("x" * 2500, "A > B > C")) <= 2000


# --- B16: a failed update leaves no duplicate --------------------------------------------------
def test_b16_failed_update_withdraws_the_new_row(db, monkeypatch):
    import facts_store
    old = add_fact(db, "I won the Kuala Lumpur game jam in May 2026.", topic="experience")
    pid = twin_write.create_proposal({"action": "update", "text": "I won it in June 2026.",
                                      "topic": "experience", **twin_write._snapshot(old)})["id"]
    real = facts_store.set_status

    def flaky(fact_id, new_status, expected="active"):
        if new_status == "superseded":
            raise ConnectionError("network dropped")
        return real(fact_id, new_status, expected)
    monkeypatch.setattr(facts_store, "set_status", flaky)
    out = twin_write.apply(pid, "owner_only")
    assert not out.ok and "still open" in out.message
    assert [f["status"] for f in db.rows("facts")] == ["active", "rejected"]  # old kept, new withdrawn
    assert db.rows("proposals")[0]["status"] == "pending"  # the card can be retried


# --- P10: warn when the console can be seen by everyone ----------------------------------------
@pytest.mark.parametrize("visible, warned", [(True, True), (False, False)])
def test_p10_channel_privacy_check(bot, visible, warned):
    guild = SimpleNamespace(default_role="everyone", member_count=5)  # other people are in the server
    for channel in (bot.console, bot.review):
        channel.guild = guild
        channel.permissions_for = lambda role, v=visible: SimpleNamespace(view_channel=v)
    assert bool(bot.console_power.visible_to_everyone()) is warned


# --- !status does a real check -------------------------------------------------------------------
def test_status_reports_each_part(bot, db):
    add_fact(db, "I like durian.", visibility="owner_only")
    add_fact(db, "Gui is based in Malaysia.", visibility="public")
    say(bot, "!status")
    text = bot.console.texts[-1]
    assert "2 active facts (1 public, 1 owner only)" in text and "key set" in text


def test_status_shows_a_database_failure(bot, db):
    db.fail = lambda role, table, op: True
    say(bot, "!status")
    assert "Database: ❌" in bot.console.texts[-1]


# --- the "?" routing: a statement plus a question ---------------------------------------------
def test_a_statement_with_a_question_gets_a_card_and_an_answer(bot, db, llm):
    from fakes.llm_fake import CLASSIFY
    llm.on(CLASSIFY, {"items": [
        {"action": "add", "text": "I did a hackathon in May 2026.", "topic": "experience", "target_id": None},
        {"action": "question", "text": "What are my skills?", "topic": "skills", "target_id": None}]})
    llm.on(ANSWER, {"reply": "unused", "used_fact_ids": []})
    say(bot, "I did a hackathon in May 2026. What are my skills?")
    texts = bot.console.texts
    assert any("Save this fact?" in t for t in texts)
    assert any("skills" in t for t in texts)


# --- page design (2026-11-29): bubbles, projects first, readable stats ---------------------------
def _site_html(at) -> str:
    return " ".join(str(e.proto.body) for e in at.get("html"))


def test_the_hero_has_draggable_tech_bubbles():
    import design
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    assert page.count('class="tech-bubble"') == len(design.TECH_BUBBLES)
    assert "tech-playground" in page and "pointerdown" in page  # draggable
    assert "prefers-reduced-motion" in page                      # still for visitors who ask
    assert "12+ weeks" in page and "Phase" not in page          # a stat an interviewer can read


def test_the_hero_is_an_aquarium_with_three_untouchable_fish():
    import json
    import re
    import design
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    assert page.count('class="aq-fish"') == len(design.AQUARIUM_FISH) == 3
    # st.html's cleaner removes every <svg> (the tank was empty on the live site): the drawings must
    # travel inside the script, and the HTML outside the scripts must hold none
    outside_scripts = re.sub(r"(?s)<script>.*?</script>", "", page)
    assert "<svg" not in outside_scripts
    art = design._aquarium_art()
    drawn = json.loads(art)
    assert len(drawn["fish"]) == 3 and all(f.startswith("<svg") for f in drawn["fish"])
    assert drawn["back"].count("<svg") == len(design._PLANTS) + 1  # plants and sand
    assert "<" not in art and art in page
    # DOMPurify deletes an element with no child elements whose text has "<" then a letter, "/" or "!":
    # such a script would never run. Every script on the page must pass that rule.
    for body in re.findall(r"(?s)<script>(.*?)</script>", page):
        assert not re.search(r"<[/\w!]", body), re.search(r".{40}<[/\w!].{40}", body, re.S)
    # all drawn in code: no images or loaded files inside the aquarium
    box = page[page.index('class="tech-playground"'):page.index("playground-hint")]
    assert "<img" not in box and not re.search(r"url\(|href=|src=", box)
    css = open(design.__file__, encoding="utf-8").read()  # the styles live in design.py
    assert re.search(r"\.aq-fish \{[^}]*pointer-events: none", css)  # visitors can't click or drag the fish
    assert "prefers-reduced-motion: reduce" in css and "paused" in css
    # the bubbles are unchanged: still all there and draggable
    assert page.count('class="tech-bubble"') == len(design.TECH_BUBBLES) and "pointerdown" in page


def test_fish_food_bowl_sits_outside_the_tank_and_stays_calm():
    """Fish food (owner, 2026-12-03): a bowl outside the glass, warm orange pellets; no wobbling bubbles,
    and a pellet a fish's mouth touches stops sinking and is gone in a second or so."""
    import json
    import re
    import design
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    # a real, labelled button, on the page after the tank (outside the glass), not inside it
    tank_end = page.index('class="aq-shelf"')
    assert page.index('class="tech-playground"') < page.index("playground-hint") < tank_end
    bowl = re.search(r'<button[^>]*class="aq-bowl"[^>]*>', page[tank_end:]).group(0)
    assert 'type="button"' in bowl and 'aria-label="Fish food"' in bowl and 'aria-pressed="false"' in bowl
    assert 'title="Feed the fish"' in bowl and "Feed the fish" in page
    # the bowl drawing travels in the script like the fish (st.html removes SVG), warm orange pellets
    drawn = json.loads(design._aquarium_art())
    assert drawn["bowl"].startswith("<svg") and "#F2994A" in drawn["bowl"]
    assert "<svg" not in re.sub(r"(?s)<script>.*?</script>", "", page)
    # calm: a cap on pellets, a pause between throws, 6 idle seconds, Escape; nothing is sent anywhere
    assert design.MAX_PELLETS == 10 and "const MAX_PELLETS = 10," in page and "__MAX_PELLETS__" not in page
    js = design._BUBBLES_JS
    assert "now - lastThrow < 1000" in js and "now - heldAt > 6000" in js and '"Escape"' in js
    assert not re.search(r"fetch\(|XMLHttpRequest|sendBeacon|localStorage|sessionStorage|WebSocket", js)
    # a press on a bubble still moves the bubble; reduced motion: no chasing
    assert 'e.target.closest(".tech-bubble")) return' in js
    assert "if (f.food || reduce) continue" in js
    # eaten at the mouth: held there (no more sinking), gone after EAT_SECS; any fish, not only the chaser
    assert "EAT_SECS = 1.2" in js and "if (p.eater) {" in js and "p.x = m[0]; p.y = m[1];" in js
    assert js.index("if (p.eater) {") < js.index("if (!p.settled) {")  # before the sinking code
    # food on the sand (owner, 2026-12-03): still seen and chased, the fish dips down and its tilted nose
    # reaches it; leftovers nobody comes for still fade after 8 s
    assert "!p.alive || p.settled" not in js and "p.alive || p.by || p.eater) continue" in js
    assert "const seen = p.settled ||" in js and "f.food.settled ? F - f.h * 0.2" in js
    assert "k * Math.sin(r)" in js and "(p.by ? 16 : 8)" in js
    css = open(design.__file__, encoding="utf-8").read()
    assert re.search(r"\.aq-pellet, \.aq-pinch i \{[^}]*pointer-events: none", css)
    assert "wobble" not in css  # the owner took the wobble out (2026-12-03)


def test_projects_come_first_and_every_project_is_shown():
    # No filter bar since 2026-12-06 (owner): every project is on the page, big row or card; past three
    # cards the others are one click away, behind the "More projects" card.
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    assert page.index('id="projects"') < page.index('id="skills"')
    rest = [p for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED]
    shown = [p for p in site_content.PROJECTS if p not in rest[3:]]
    assert all(p["name"].replace("&", "&amp;") in page for p in shown)
    if rest[3:]:
        at.button(key="open_more").click().run()
        assert rest[3]["name"].replace("&", "&amp;") in _site_html(at)


# --- profiles (2026-11-30): LinkedIn and JobStreet links, public, offered when asked ----------------
def test_profile_questions_get_open_buttons_for_both_profiles(db, llm):
    from streamlit.testing.v1 import AppTest
    db.seed("facts", {"id": 90, "topic": "contact", "visibility": "public",
                      "text": "Q: What is Gui's LinkedIn profile? | A: https://www.linkedin.com/in/shijun0909"})
    llm.on("Digital Twin", {"reply": "Gui's LinkedIn is linked below.", "used_fact_ids": [90]})
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.session_state["pending_twin_query"] = "Where can I find Gui's LinkedIn profile?"
    at.run()
    assert not at.exception
    assert at.session_state["show_profiles"] is True
    labels = [e.proto.label for e in at.get("link_button")]
    assert "LinkedIn ↗" in labels and "JobStreet ↗" in labels


def test_other_questions_do_not_show_the_profile_buttons(llm):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.session_state["pending_twin_query"] = "What is FPS-Mutation?"
    at.run()
    assert not at.session_state.get("show_profiles")
    assert not [e for e in at.get("link_button") if e.proto.label in ("LinkedIn ↗", "JobStreet ↗")]


def test_the_linkedin_and_jobstreet_quick_prompts_open_their_profile():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    chips = [o.content for p in at.get("button_group") for o in p.proto.options] if at.get("button_group") else []
    assert "LinkedIn" in chips and "JobStreet" in chips
    at.session_state["pending_twin_query"] = "What is Gui's JobStreet profile?"
    at.run()
    assert at.session_state["show_profiles"] is True


# --- resumes in the chat (2026-12-02): asked for a resume or CV, the chat offers the three PDFs ----------
def _chat_cv_buttons(at):
    return [e.proto.label for e in at.get("download_button") if e.proto.id and "chat_cv_" in e.proto.id]


def test_resume_questions_get_a_download_button_for_each_cv_and_the_safe_note(llm):
    from streamlit.testing.v1 import AppTest
    import site_content
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    chips = [o.content for p in at.get("button_group") for o in p.proto.options]
    assert "Resume" in chips
    at.session_state["pending_twin_query"] = site_content.QUICK_PROMPTS["Resume"]
    at.run()
    assert not at.exception
    assert at.session_state["show_cvs"] is True
    assert _chat_cv_buttons(at) == ["Game development", "AR / VR development", "General"]
    notes = [c.value for c in at.caption if site_content.CV_SAFE_NOTE in c.value]
    assert len(notes) == 2  # under the chat's buttons and under the Resume section's cards


def test_other_questions_do_not_show_the_resume_buttons(llm):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    at.session_state["pending_twin_query"] = "What is Escape From Mutation?"
    at.run()
    assert not at.session_state.get("show_cvs")
    assert not _chat_cv_buttons(at)


def test_the_top_bar_stays_while_the_page_scrolls():
    import re
    import design
    css = open(design.__file__, encoding="utf-8").read()
    assert re.search(r"\.site-nav \{[^}]*position: fixed; top: 0; left: 0; right: var", css)
    assert ".site-nav.scrolled" in css and 'class="nav-space"' in css  # frosted once scrolled; the hero keeps its place
    assert design._NAV_JS in css and "capture: true" in design._NAV_JS  # Streamlit scrolls an inner element


def test_the_share_button_copies_the_link_preview_page():
    import design
    import site_content
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    assert f'data-share="{site_content.SHARE_URL}"' in page and site_content.SHARE_URL == "https://chobukiri.github.io/"
    assert f'data-share="{site_content.SITE_URL}"' not in page
    # the preview page forwards to the site itself
    forward = (Path(__file__).resolve().parent.parent / "link_page" / "index.html").read_text(encoding="utf-8")
    assert f'location.replace("{site_content.SITE_URL}")' in forward
    assert 'class="share-toast" role="status" aria-live="polite"' in page  # screen readers hear "Link copied"
    assert "navigator.clipboard.writeText" in design._SHARE_JS and "Link copied" in design._SHARE_JS
    assert "execCommand" in design._SHARE_JS  # older browsers still copy


def test_links_to_a_section_glide_there():
    import design
    js = design._NAV_JS
    assert "a[href^=\"#\"]" in js and "scrollIntoView" in js and '"smooth"' in js  # top bar and footer links
    assert "prefers-reduced-motion: reduce" in js  # an instant jump for visitors who ask for less motion
    assert "e.ctrlKey" in js  # Ctrl+click still opens a new tab


def test_the_subtitle_colours_slide_through_and_loop_without_a_jump():
    import re
    import design
    css = open(design.__file__, encoding="utf-8").read()
    rule = re.search(r"\.sub-header \{.*?\n        \}", css, re.S).group(0)
    assert "#6D4AFF 0%" in rule and "#6D4AFF 100%" in rule  # starts and ends purple: a seamless loop
    assert "background-clip: text" in rule and "animation: sub-colours" in rule and "color: #4F35C7" in rule
    assert "@keyframes sub-colours { from { background-position: 0% 0; } to { background-position: -200% 0; } }" in css
    assert "prefers-reduced-motion: reduce) { .sub-header { animation: none; } }" in css


# --- Accents fold to plain letters (Claude's recommendation, owner said yes 2026-12-03) ----------
def test_accented_words_match_their_plain_spelling(db):
    import vocab
    assert vocab.tokenize("Can I see his résumé? RÉSUMÉ") == ["can", "i", "see", "his", "resume", "resume"]
    assert vocab.tokenize("café naïve Gui’s CV") == ["cafe", "naive", "gui", "cv"]  # curly apostrophe too
    assert vocab.normalize_term("Résumé") == vocab.normalize_term("resume") == "resume"
    # a word the owner taught with accents still maps, both ways round
    db.seed("term_aliases", {"alias": "résumé", "canonical": "cv"})
    assert vocab.load_aliases("owner") == {"resume": "cv"}


def test_the_hero_intro_never_ends_a_line_on_a_lone_i():
    """Laptops broke the line after "I" (2026-12-03): a non-breaking space keeps "I build" together."""
    import site_content
    assert "I\u00a0build" in site_content.ABOUT and "I build" not in site_content.ABOUT


def test_the_status_line_wraps_only_at_a_dot():
    """A phone broke "12 | weeks or longer" (2026-12-10): each part of the status line stays on one line."""
    import design
    import site_content
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    parts = site_content.STATUS_LINE.split(" · ")
    assert len(parts) == 3 and "12 weeks or longer" in parts
    assert design._status_parts() in page
    assert all(f'<span class="status-part">{p}</span>' in page for p in parts)
    assert ".status-part { white-space: nowrap; }" in page


def test_the_ask_label_shows_only_at_the_top_of_the_page():
    """Further down it covered a project's Remark and the footer (2026-12-10); the 🤖 button stays."""
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    page = _site_html(at)
    assert ".twin-teaser.past-top { visibility: hidden; }" in page
    assert "querySelector('.hero-center')" in page and "toggle('past-top', pastTop)" in page
    assert "document.addEventListener('scroll', place, { capture: true, passive: true })" in page
