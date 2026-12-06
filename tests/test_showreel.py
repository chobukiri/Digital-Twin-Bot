"""Milestone 4 part B: the Showreel's items (static/showreel/items.json) and its place on the page."""
import json
from pathlib import Path

import pytest

import showreel

ROOT = Path(__file__).resolve().parent.parent
PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")
VID = "M7lc1UVf-VE"


@pytest.fixture
def reel(tmp_path, monkeypatch):
    monkeypatch.setattr(showreel, "SHOWREEL", tmp_path)

    def write(entries, pictures=None):
        for slug, names in (pictures or {}).items():
            (tmp_path / slug).mkdir()
            for name in names:
                (tmp_path / slug / name).write_bytes(PNG)
        (tmp_path / "items.json").write_text(json.dumps(entries), encoding="utf-8")
        return showreel.load()
    return write


@pytest.mark.parametrize("link", [VID, f"https://www.youtube.com/watch?v={VID}&t=4s", f"https://youtu.be/{VID}?si=x",
                                  f"https://youtube.com/shorts/{VID}", f"https://m.youtube.com/watch?v={VID}",
                                  f"https://www.youtube-nocookie.com/embed/{VID}"])
def test_youtube_links_give_the_id(link):
    assert showreel.youtube_id(link) == VID


@pytest.mark.parametrize("link", ["", "https://drive.google.com/file/d/abc/view", f"https://evil.com/watch?v={VID}",
                                  f"https://youtube.com.evil.com/watch?v={VID}", f"javascript:alert(1)//{VID}",
                                  "https://www.youtube.com/watch?v=short", f"ftp://youtu.be/{VID}",
                                  f"https://www.youtube.com/channel/{VID}"])
def test_other_links_are_refused(link):
    assert showreel.youtube_id(link) is None


def test_a_video_and_a_picture_set(reel):
    items, problems = reel([
        {"title": "AR walkthrough", "folder": "AR, VR", "label": "AR", "youtube": f"https://youtu.be/{VID}", "length": "2:35"},
        {"title": "Sports car", "folder": "3D Models", "pictures": "sports-car"},
    ], {"sports-car": ["02-side.png", "01-front.png", "notes.txt", "03-top view.jpg"]})
    assert problems == []
    video, pics = items
    assert video == {"title": "AR walkthrough", "folder": "AR, VR", "label": "AR", "kind": "video", "video": VID,
                     "length": "2:35", "cover": f"https://i.ytimg.com/vi/{VID}/hqdefault.jpg"}
    assert pics["label"] == "3D Models"  # no label: the folder's name
    assert [p["name"] for p in pics["pictures"]] == ["Front", "Side", "Top view"]  # file order, names from the file
    assert pics["cover"] == pics["pictures"][0]["url"] == "app/static/showreel/sports-car/01-front.png"
    assert pics["pictures"][2]["url"].endswith("03-top%20view.jpg")


@pytest.mark.parametrize("entry, why", [
    ({"folder": "AR, VR", "youtube": VID}, "no title"),
    ({"title": "x", "folder": "Games", "youtube": VID}, "folder must be"),
    ({"title": "x", "folder": "AR, VR"}, "either"),
    ({"title": "x", "folder": "AR, VR", "youtube": VID, "pictures": "a"}, "either"),
    ({"title": "x", "folder": "AR, VR", "youtube": "https://drive.google.com/x"}, "not a YouTube link"),
    ({"title": "x", "folder": "AR, VR", "youtube": VID, "length": "two minutes"}, "length"),
    ({"title": "x", "folder": "3D Models", "pictures": "../secret"}, "folder name"),
    ({"title": "x", "folder": "3D Models", "pictures": "empty"}, "no pictures"),
    ({"title": "x" * 81, "folder": "AR, VR", "youtube": VID}, "longer than"),
    ("just text", "not an entry"),
])
def test_a_broken_entry_is_left_out_with_its_reason(reel, entry, why):
    items, problems = reel([entry, {"title": "Good", "folder": "Animation", "youtube": VID}])
    assert [i["title"] for i in items] == ["Good"]
    assert len(problems) == 1 and why in problems[0] and problems[0].startswith("Entry 1")


def test_no_file_or_a_broken_file(reel, tmp_path):
    assert showreel.load(tmp_path / "missing.json") == ([], [])
    (tmp_path / "items.json").write_text("[{", encoding="utf-8")
    items, problems = showreel.load()
    assert items == [] and "cannot be read" in problems[0]
    (tmp_path / "items.json").write_text('{"title": "x"}', encoding="utf-8")
    assert "must be a list" in showreel.load()[1][0]


def test_big_pictures_are_skipped(reel, tmp_path, monkeypatch):
    monkeypatch.setattr(showreel.portfolio_media, "MAX_IMAGE_BYTES", 10)
    items, problems = reel([{"title": "x", "folder": "3D Models", "pictures": "big"}], {"big": ["a.png"]})
    assert items == [] and "no pictures" in problems[0]


def test_the_shipped_list_is_valid_and_static_serving_is_on():
    assert showreel.load()[1] == []
    assert "enableStaticServing = true" in (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")


def _page(db):
    import streamlit as st
    from streamlit.testing.v1 import AppTest
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    return at, "\n".join(h.value if hasattr(h, "value") else str(h.proto) for h in at.get("html"))


def test_no_items_no_section_and_no_menu_link(reel, db):
    reel([])
    _at, text = _page(db)
    assert 'id="showreel"' not in text and 'href="#showreel"' not in text


def test_with_items_the_section_follows_projects_and_the_menu_links_to_it(reel, db):
    reel([{"title": "Boss fight", "folder": "3D Games & Environment", "label": "3D Games", "youtube": VID}])
    _at, text = _page(db)
    assert text.count('href="#showreel"') == 2  # the top bar and the footer
    assert text.index('id="projects"') < text.index('id="showreel"') < text.index('id="skills"')
    assert text.index('href="#projects"') < text.index('href="#showreel"') < text.index('href="#skills"')


def test_the_player_hides_youtubes_buttons_and_uses_the_privacy_host():
    assert "controls: 0" in showreel.JS and "youtube-nocookie.com" in showreel.JS
    assert "innerHTML = '<div class=\"cover\">" in showreel.JS  # fixed markup only; titles go in with textContent
    assert "i.title; b.querySelector" in showreel.JS
