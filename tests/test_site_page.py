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


def test_big_rows_first_in_the_owners_order_then_the_compact_cards(page):
    # A phone shows the columns under each other, so the order in the page is the order there.
    text = html(page)
    big = [t.replace("&amp;", "&") for t in re.findall(r'class="feat-title(?: long)?">([^<]+)<', text)]
    small = [t.replace("&amp;", "&") for t in re.findall(r'class="mini-title">([^<]+)<', text)]
    by_media = {p["media"]: p["name"] for p in site_content.PROJECTS}
    assert big == [by_media[m] for m in site_content.FEATURED]
    assert big[0].startswith("AR Automotive") and big[2] == "Escape From Mutation"  # the owner's name, not the repository's
    assert small[:3] == [p["name"] for p in site_content.PROJECTS if p["media"] not in site_content.FEATURED][:3]
    assert small[3:] in ([], ["More projects"])  # past three cards, a fourth card opens the others
    assert text.index('class="feat-title') < text.index("More projects") < text.index('class="mini-title"')


def test_the_links_are_in_the_cards_and_the_hero(page):
    text = html(page)
    # GitHub links, plus "Watch full video" in the big rows when the Showreel has that video (small cards: GitHub only)
    videos = sum(bool(design._reel_video(portfolio_media.for_project(m).video_url)) for m in site_content.FEATURED)
    assert "data-reel" not in "".join(re.findall(r'<a class="mini-link"[^>]*>', text))
    assert "youtu" not in " ".join(re.findall(r'<a [^>]*href="[^"]*"', text))  # no link off the site to YouTube
    assert text.count('class="feat-link"') + text.count('class="mini-link"') == sum(bool(p["repo"]) for p in site_content.PROJECTS) + videos
    assert "No public repository" not in text + " ".join(c.value for c in page.caption)
    for label, url in site_content.PROFILE_LINKS:
        assert f'href="{url}"' in text and label in text


def test_the_video_link_is_in_the_card_and_escaped(tmp_path, monkeypatch, db):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    (tmp_path / "projects" / "fps-mutation").mkdir(parents=True)
    (tmp_path / "projects" / "fps-mutation" / "video.txt").write_text("https://x.example/?a=1&b=2", encoding="utf-8")
    text = html(AppTest.from_file("../app.py", default_timeout=30).run())
    assert "x.example" not in text  # not a YouTube video in the Showreel: no link off the site


def test_watch_the_video_plays_in_the_showreel_never_on_youtube(tmp_path, monkeypatch, db):
    # Owner, 2026-12-07: visitors stay on the site; the link opens the video in the Showreel's monitor.
    import showreel
    from streamlit.testing.v1 import AppTest
    vid = "5onoFsCAG7A"
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    (tmp_path / "projects" / "fps-mutation").mkdir(parents=True)
    (tmp_path / "projects" / "fps-mutation" / "video.txt").write_text(f"https://youtu.be/{vid}", encoding="utf-8")
    monkeypatch.setattr(showreel, "items", lambda: [{"title": "T", "folder": "AR, VR", "label": "AR", "kind": "video",
                                                     "video": vid, "length": "", "cover": ""}])
    text = html(AppTest.from_file("../app.py", default_timeout=30).run())
    link = re.search(r'<a class="feat-link"[^>]*data-reel="[^"]+"[^>]*>', text).group(0)
    assert f'data-reel="{vid}"' in link and 'href="#showreel"' in link and "target=" not in link
    assert "youtu" not in link
    monkeypatch.setattr(showreel, "items", lambda: [])  # the video is not in the Showreel: no link
    assert "data-reel" not in html(AppTest.from_file("../app.py", default_timeout=30).run())


def test_the_showreel_never_links_to_youtube():
    import showreel
    assert "Watch it on YouTube" not in showreel.HTML and "youtube.com/watch" not in showreel.JS
    assert 'closest("a[data-reel]")' in showreel.JS and 'removeEventListener("click", onWatch)' in showreel.JS


@pytest.mark.parametrize("names, count", [(["A", "README.md", "b.MD", "C"], 2), ([], 0), (None, None)])
def test_readme_is_not_a_project(monkeypatch, names, count):
    monkeypatch.setattr(ai_service, "fetch_public_repos", lambda: None if names is None else [{"name": n} for n in names])
    assert ai_service.fetch_public_repo_count() == count


def test_the_mini_game_is_hidden_until_there_is_a_game(page):
    # Owner, 2026-12-08: no section, no menu link, no footer link while it is only "In progress".
    text = html(page)
    assert 'id="play"' not in text and 'href="#play"' not in text and "Mini-game" not in text
    assert "In progress" not in text and not page.radio and not page.metric


def test_the_mini_game_comes_back_with_its_links_when_switched_on(db, monkeypatch):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    import site_content
    monkeypatch.setattr(site_content, "MINI_GAME_SHOWN", True)
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    text = html(at)
    assert 'id="play"' in text and "In progress" in text and text.count('href="#play"') == 2  # menu and footer


def test_the_resume_section(tmp_path, monkeypatch, db):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert 'id="resume"' in html(at) and "Coming soon" in html(at) and not at.get("download_button")
    (tmp_path / "cv").mkdir()
    (tmp_path / "cv" / "resume.pdf").write_bytes(b"%PDF-1.4 " + b"x" * 3000)
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    buttons = at.get("download_button")
    # one PDF without a kind in its name fills the General card; the other two still wait
    assert len(buttons) == 1 and buttons[0].proto.label == "Download" and html(at).count("Coming soon") == 2
    text = html(at)
    assert text.index('id="skills"') < text.index('id="resume"') and 'href="#resume"' in text


def test_the_footer_has_no_email_address_but_can_open_the_email_box(db):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    from helpers import add_fact
    add_fact(db, "Q: How can I contact Gui | A: My email is gui.test@example.com", "contact")
    st.cache_data.clear()
    foot = html(AppTest.from_file("../app.py", default_timeout=30).run()).split('class="site-foot"', 1)[1]
    assert "data-foot-email" in foot and "mailto:" not in foot and "@" not in foot.split("<script>")[0]
    assert all(url in foot for _, url in site_content.PROFILE_LINKS)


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
