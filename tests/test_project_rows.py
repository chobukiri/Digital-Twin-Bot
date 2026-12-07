"""Milestone 4 part A: the featured projects as big rows, the bot's chat box, the compact cards and the loops."""
import re
from pathlib import Path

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


def _run():
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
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


def test_no_filter_bar(assets, db):
    at = _run()
    assert "project_filter" not in [w.key for w in at.get("button_group")]


def test_a_card_opens_its_panel_with_the_full_details(assets, db, monkeypatch):
    # The Forest Promise has two sentences; put it first among the cards so it has its own card here.
    fp = next(p for p in site_content.PROJECTS if p["media"] == "forest-promise")
    monkeypatch.setattr(site_content, "PROJECTS", [fp] + [p for p in site_content.PROJECTS if p is not fp])
    (assets / "projects" / "forest-promise" / "my_part.txt").write_text("I drew the pages.", encoding="utf-8")
    (assets / "projects" / "forest-promise" / "01-cover.png").write_bytes(PNG)
    at = _run()
    assert "Scan a card to play the story" not in _html(at)  # a card shows only the first sentence
    assert "I drew the pages." not in _html(at)
    at.button(key="open_forest-promise").click().run()
    assert not at.exception
    text = _html(at)
    assert "Scan a card to play the story" in text and "I drew the pages." in text
    assert len(at.image) == 2  # the card's cover and the panel's showcase


@pytest.mark.parametrize("media", [p["media"] for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED][:3])
def test_every_card_has_a_button_with_a_name(assets, db, media):
    at = _run()
    button = at.button(key=f"open_{media}")
    assert button.label.startswith("See details: ")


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


def test_supported_controls_only_where_listed(assets):
    by_media = {p["media"]: p for p in site_content.PROJECTS}
    vr = design._project_text_html(by_media["vr-racing"], portfolio_media.for_project("vr-racing"))
    assert "Supported controls" in vr and "<span>Meta Quest Controllers</span>" in vr
    assert vr.index("Built with") < vr.index("Supported controls")
    other = design._project_text_html(by_media["fps-mutation"], portfolio_media.for_project("fps-mutation"))
    assert "Supported controls" not in other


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


def test_the_loop_script_survives_st_html_and_is_on_the_page(assets, db):
    js = design._LOOP_JS
    script = js[js.index("<script>") + 8:js.index("</script>")]
    assert not re.search(r"<[A-Za-z/!?]", script)  # st.html drops scripts with "<" plus a letter
    assert "IntersectionObserver" in script and "prefers-reduced-motion" in script and ".pause()" in script
    assert "window.__loopWatch" in _html(_run())


def test_test_loops_and_raw_videos_are_never_pushed():
    import subprocess
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    for path in ("assets/projects/ar-automotive/loop-test.mp4", "_raw/ar-automotive/raw.mp4"):
        assert subprocess.run(["git", "check-ignore", "-q", path], cwd=root).returncode == 0, path


def _mp4(width, height):
    """The start of an .mp4 with only a track header ("tkhd", version 0: 92 bytes), enough for video_size."""
    body = bytes(4) + bytes(76) + (width << 16).to_bytes(4, "big") + (height << 16).to_bytes(4, "big")
    return b"\x00\x00\x00\x18ftypmp42" + bytes(12) + (8 + len(body)).to_bytes(4, "big") + b"tkhd" + body


@pytest.mark.parametrize("data, size", [(_mp4(332, 720), (332, 720)), (_mp4(1280, 720), (1280, 720)),
                                        (b"not a video", None), (b"tkhd", None), (_mp4(0, 0), None)])
def test_the_video_size_is_read_from_the_file(tmp_path, data, size):
    path = tmp_path / "v.mp4"
    path.write_bytes(data)
    assert portfolio_media.video_size(path) == size
    assert portfolio_media.is_tall(path) == bool(size and size[1] > size[0])


@pytest.mark.parametrize("width, height, kind", [(332, 720, "phoneloop"), (1280, 720, "wideloop")])
def test_a_tall_loop_gets_the_phone_shaped_box(assets, db, monkeypatch, width, height, kind):
    (assets / "projects" / "ar-automotive" / "loop.mp4").write_bytes(_mp4(width, height))
    seen = []
    real = design.st.container
    monkeypatch.setattr(design.st, "container", lambda *a, **k: (seen.append(k.get("key")), real(*a, **k))[1])
    _run()
    assert f"{kind}_ar-automotive" in seen


def test_a_click_on_a_loop_does_nothing():
    """Owner, 2026-12-06: the bigger panel opened by accident, so a click no longer opens anything."""
    script = design._LOOP_JS
    assert "requestFullscreen" not in script and "loop-shade" not in script and "addEventListener(\"click\"" not in script
    # no "click to enlarge" cursor on a video; only pictures in a box enlarge (owner, 2026-12-08)
    source = Path(design.__file__).read_text(encoding="utf-8")
    assert source.count("zoom-in") == 1 and ".car-zoom { cursor: zoom-in; }" in source
    assert "const VERSION" in script and "window.__loopStop()" in script  # a newer copy replaces an old one in an open tab


def _extra(assets, monkeypatch, count):
    """count made-up projects past the three cards (the page has exactly three today)."""
    extra = [{"name": f"Extra Project {i}", "media": f"extra-{i}", "domain": "Game Dev & VR", "stack": "Unity, C#",
              "summary": f"Made-up project number {i}. Second sentence.", "repo": None} for i in range(1, count + 1)]
    for p in extra:
        (assets / "projects" / p["media"]).mkdir(parents=True)
    monkeypatch.setattr(site_content, "PROJECTS", site_content.PROJECTS + extra)
    return extra


def test_the_real_page_has_three_cards_and_the_more_card_only_past_three(assets, db):
    rest = [p["media"] for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED]
    at = _run()
    keys = [b.key for b in at.button if b.key]
    assert [k for k in keys if k.startswith("open_") and k != "open_more"] == [f"open_{m}" for m in rest[:3]]
    assert ("open_more" in keys) == (len(rest) > 3)


def test_mine_universe_has_a_card_and_forest_promise_is_behind_more(assets, db):
    # Owner, 2026-12-07: the animation has a loop, The Forest Promise has no media, so the animation gets the card.
    rest = [p["media"] for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED]
    # 2026-12-08: the Tableau dashboard comes after the animation, behind "More projects" as well.
    assert "mine-universe" in rest[:3] and rest[3:] == ["tableau-ai-jobs", "forest-promise"]


def test_past_three_cards_a_more_card_browses_the_others(assets, db, monkeypatch):
    behind = len([p for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED]) - 3  # on the real page
    extra = _extra(assets, monkeypatch, 5)
    total = behind + 5
    at = _run()
    keys = [b.key for b in at.button]
    assert "open_more" in keys and not any(f"open_{p['media']}" in keys for p in extra)  # no own card
    card = _html(at).split('class="mini-card more-card"', 1)[1].split("</h3>", 1)[0] + "</h3>"
    assert "More projects" in card and "Browse them" in _html(at) and f"+{total}" not in card and "Extra Project" not in card  # only the words (owner, 2026-12-06)
    at.button(key="open_more").click().run()
    assert not at.exception and f"1 of {total}" in _html(at)
    if not behind:
        assert "Extra Project 1" in _html(at)
    assert at.button(key="more_prev").disabled and not at.button(key="more_next").disabled


def _panel_app(names):
    import design
    import streamlit as st
    st.session_state.setdefault("more_at", 0)
    design._more_panel(names)


def test_the_more_panel_steps_with_its_buttons(assets, db, monkeypatch):
    # In a browser a click inside the panel reruns only the panel; AppTest reruns the whole page, which
    # closes it, so the panel's own steps are checked here on their own.
    from streamlit.testing.v1 import AppTest
    extra = _extra(assets, monkeypatch, 5)
    at = AppTest.from_function(_panel_app, args=(tuple(p["media"] for p in extra),), default_timeout=30).run()
    assert not at.exception and "1 of 5" in _html(at) and "Extra Project 1" in _html(at)
    for i in range(2, 6):
        at.button(key="more_next").click().run()
        assert not at.exception and f"Extra Project {i}" in _html(at) and f"{i} of 5" in _html(at)
    assert at.button(key="more_next").disabled and not at.button(key="more_prev").disabled
    at.button(key="more_prev").click().run()
    assert "4 of 5" in _html(at) and "Extra Project 4" in _html(at)
