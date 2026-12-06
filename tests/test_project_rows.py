"""Milestone 4 part A: the featured projects as big rows, the bot's chat box, the compact cards and the loops."""
import re

import pytest

import design
import portfolio_media
import site_content

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def assets(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    for p in site_content.PROJECTS:
        (tmp_path / "projects" / p["media"]).mkdir(parents=True)
    return tmp_path


def _run(filter_value=None):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30)
    if filter_value:
        at.session_state["project_filter"] = filter_value
    at.run()
    assert not at.exception
    return at


def _html(at):
    return "\n".join(h.value if hasattr(h, "value") else str(h.proto) for h in at.get("html"))


def test_featured_names_are_projects():
    assert set(site_content.FEATURED) <= {p["media"] for p in site_content.PROJECTS}
    assert len(set(site_content.FEATURED)) == len(site_content.FEATURED) == 3


def test_the_bot_box_is_a_chat_and_the_others_wait_for_a_loop(assets, db):
    text = _html(_run())
    assert text.count("Preview coming soon") == 2  # AR car and Escape From Mutation, no loop yet
    assert text.count("<div class=\"feat-box tw-box\" data-tw-box") == 1  # the bot's box is the chat, not a video


def test_rows_alternate(assets, db, monkeypatch):
    calls = []
    real = design.render_feature_row
    monkeypatch.setattr(design, "render_feature_row", lambda proj, flip=False: (calls.append((proj["media"], flip)), real(proj, flip)))
    _run()
    assert calls == [("ar-automotive", False), ("digital-twin-bot", True), ("fps-mutation", False)]


@pytest.mark.parametrize("domain", ["AR & Spatial", "Game Dev & VR", "Mobile & Full-Stack"])
def test_the_filter_keeps_big_rows_and_cards_apart(assets, db, domain):
    text = _html(_run(domain))
    wanted = [p for p in site_content.PROJECTS if p["domain"] == domain]
    big = re.findall(r'class="feat-title">([^<]+)<', text)
    small = re.findall(r'class="mini-title">([^<]+)<', text)
    assert len(big) + len(small) == len(wanted) and len(big) == sum(p["media"] in site_content.FEATURED for p in wanted)
    assert ("More projects" in text) == bool(big and small)


def test_the_pushed_loop_wins_and_big_ones_are_skipped(assets, monkeypatch):
    folder = assets / "projects" / "ar-automotive"
    (folder / "loop-test.mp4").write_bytes(b"x" * 10)
    media = portfolio_media.for_project("ar-automotive")
    assert media.loop.name == "loop-test.mp4" and media.clips == []  # the loop is not one of the clips
    (folder / "loop.mp4").write_bytes(b"x" * 10)
    assert portfolio_media.for_project("ar-automotive").loop.name == "loop.mp4"
    monkeypatch.setattr(portfolio_media, "MAX_LOOP_BYTES", 5)
    assert portfolio_media.for_project("ar-automotive").loop is None


def test_a_loop_plays_silently_in_the_box(assets, db):
    (assets / "projects" / "ar-automotive" / "loop.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    at = _run()
    videos = at.get("video")
    assert len(videos) == 1
    proto = videos[0].proto
    assert proto.autoplay and proto.muted and proto.loop
    assert _html(at).count("Preview coming soon") == 1


def test_my_part_and_a_missing_one(assets, db):
    (assets / "projects" / "fps-mutation" / "my_part.txt").write_text("Levels & <b>guns</b>.", encoding="utf-8")
    text = _html(_run())
    assert text.count('class="feat-part"') == 1 and "Levels &amp; &lt;b&gt;guns&lt;/b&gt;." in text
    assert text.count("Built with") >= 3


def test_the_chat_box_script_survives_st_html_and_is_escaped(monkeypatch):
    monkeypatch.setattr(site_content, "BOT_PREVIEW", [("<b>Q</b> & co?", 'A "quote" <i>x</i>')])
    box = design._bot_preview_html()
    script = box[box.index("<script>") + 8:box.index("</script>")]
    assert not re.search(r"<[A-Za-z/!?]", script)  # st.html drops scripts with "<" plus a letter
    assert "&lt;b&gt;Q&lt;/b&gt; &amp; co?" in box and "<i>" not in box
    assert "prefers-reduced-motion" in script and "IntersectionObserver" in script


def test_the_chat_box_says_only_approved_lines():
    # Hand-written from public facts: no email, no phone, no owner-only words.
    for q, a in site_content.BOT_PREVIEW:
        assert "@" not in q + a and not re.search(r"\d{7,}", q + a)
