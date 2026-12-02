"""The page an interviewer sees: card order, links, the mini-game, the numbers (site review, 2026-12-01)."""
import re
from pathlib import Path

import pytest

import ai_service
import design
import portfolio_media
import site_content

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def page(db):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    return at


def html(at):
    return "\n".join(h.value if hasattr(h, "value") else str(h.proto) for h in at.get("html"))


def test_cards_come_in_the_written_order_row_by_row(page):
    # A phone shows the columns under each other, so the order in the page is the order there.
    titles = [t.replace("&amp;", "&") for t in re.findall(r'class="proj-title">([^<]+)<', html(page))]
    assert titles == [p["name"] for p in site_content.PROJECTS] and "FPS-Mutation" in titles[1]


def test_the_links_are_in_the_cards_and_the_hero(page):
    text = html(page)
    assert text.count('class="proj-link"') == sum(bool(p["repo"]) for p in site_content.PROJECTS)
    assert "No public repository" not in text + " ".join(c.value for c in page.caption)
    for label, url in site_content.PROFILE_LINKS:
        assert f'href="{url}"' in text and label in text


def test_the_video_link_is_in_the_card_and_escaped(tmp_path, monkeypatch, db):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    (tmp_path / "projects" / "fps-mutation").mkdir(parents=True)
    (tmp_path / "projects" / "fps-mutation" / "video.txt").write_text("https://x.example/?a=1&b=2", encoding="utf-8")
    text = html(AppTest.from_file("../app.py", default_timeout=30).run())
    assert "Watch the video" in text and "https://x.example/?a=1&amp;b=2" in text


@pytest.mark.parametrize("names, count", [(["A", "README.md", "b.MD", "C"], 2), ([], 0), (None, None)])
def test_readme_is_not_a_project(monkeypatch, names, count):
    monkeypatch.setattr(ai_service, "fetch_public_repos", lambda: None if names is None else [{"name": n} for n in names])
    assert ai_service.fetch_public_repo_count() == count


def _answer_key():
    source = (ROOT / "app.py").read_text(encoding="utf-8")
    block = source[source.index("challenges = ["):source.index("if \"game_idx\"")]
    return dict(re.findall(r'\("([^"]+)", "([^"]+)"\)', block))


def test_the_mini_game_gives_nothing_away(page):
    key = _answer_key()
    submit = next(b for b in page.button if b.label == "Submit answer")
    assert page.radio[0].value is None and submit.disabled
    seen = set()
    for _ in range(4):
        asked = next(i.value for i in page.info).split("** ")[1]
        seen.add(asked)
        assert sorted(page.radio[0].options) == sorted(key.values())
        page.radio[0].set_value(key[asked]).run()
        next(b for b in page.button if b.label == "Submit answer").click().run()
        assert not page.exception and page.radio[0].value is None
    assert seen == set(key) and page.session_state["score"] == 40


def test_the_mini_game_order_changes_and_a_wrong_answer_resets_the_streak(page):
    orders = set()
    for _ in range(12):
        orders.add(tuple(page.radio[0].options))
        next(b for b in page.button if b.label == "Start again").click().run()
    assert len(orders) > 1
    asked = next(i.value for i in page.info).split("** ")[1]
    wrong = next(o for o in page.radio[0].options if o != _answer_key()[asked])
    page.radio[0].set_value(wrong).run()
    assert list(page.radio[0].options) and page.radio[0].value == wrong  # the order stays while a round lasts
    next(b for b in page.button if b.label == "Submit answer").click().run()
    assert page.session_state["streak"] == 0 and "Not quite" in page.session_state["feedback"]


def _luminance(colour):
    parts = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _contrast(a, b):
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("fg, bg", [(c["accent"], c["bg"]) for c in design.DOMAIN_COLORS.values()]
                         + [(fg, bg) for _, fg, bg, _ in design.TECH_BUBBLES])
def test_labels_and_bubbles_are_readable(fg, bg):
    assert _contrast(fg, bg) >= 4.5


def test_the_theme_is_the_sites_purple_and_holds_no_secret():
    text = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
    assert 'base = "light"' in text and 'primaryColor = "#6D4AFF"' in text
    assert _contrast("#FFFFFF", "#6D4AFF") >= 4.5
    assert not re.search(r"(?i)key|token|password", text)


def test_the_chat_button_has_a_name(page):
    assert 'st.popover("Open the Digital Twin chat"' in (ROOT / "app.py").read_text(encoding="utf-8")


def test_the_skills_tab_shows_applications_and_no_hardware(page):
    cards = " ".join(re.findall(r'class="stack-list".*?</div></div></div>', html(page), re.S))
    assert "Blender" in cards and "Unity 6" in cards and "Supabase" in cards and "Xcode" in cards and "Visual Studio" in cards and "Code::Blocks" in cards and "Adobe After Effects" in cards and "Figma" in cards
    assert not any(x in cards for x in ("Windows", "macOS", "VS Code", "iPhone", "iPad", "Galaxy", "Quest", "Logitech"))
