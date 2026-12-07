"""M3.1: pictures, "My part", the CV and the Email me button (portfolio_media.py, design.py)."""
import pytest

import portfolio_media
from helpers import add_fact

PNG = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
       b"\x00\x00\x00\rIDATx\x9cc\xf8\xcf\xc0\xf0\x1f\x00\x05\x00\x01\xff\x89\x99=\x1d\x00\x00\x00\x00IEND\xaeB`\x82")


@pytest.fixture
def assets(tmp_path, monkeypatch):
    monkeypatch.setattr(portfolio_media, "ASSETS", tmp_path)
    (tmp_path / "projects" / "fps-mutation").mkdir(parents=True)
    (tmp_path / "cv").mkdir()
    return tmp_path


def _page():
    from streamlit.testing.v1 import AppTest
    import streamlit as st
    st.cache_data.clear()
    at = AppTest.from_file("../app.py", default_timeout=30).run()
    assert not at.exception
    return at


def _html(at):
    return "\n".join(h.value if hasattr(h, "value") else str(h.proto) for h in at.get("html"))


def test_empty_folders_show_nothing(assets, db):
    assert portfolio_media.for_project("fps-mutation") == portfolio_media.Media()
    assert portfolio_media.for_project("missing") == portfolio_media.Media() and set(portfolio_media.cvs().values()) == {None}
    page = _html(_page())
    assert 'class="feat-part"' not in page and "mailto:" not in page


def test_files_are_found_in_order_and_big_or_odd_ones_skipped(assets, monkeypatch):
    folder = assets / "projects" / "fps-mutation"
    for name in ("02-lab.PNG", "01-boss_fight.png", "notes.exe", "empty.png", "10-clip.mp4"):
        (folder / name).write_bytes(b"" if name == "empty.png" else PNG)
    (folder / "huge.png").write_bytes(b"x" * 3000)
    monkeypatch.setattr(portfolio_media, "MAX_IMAGE_BYTES", 2000)
    media = portfolio_media.for_project("fps-mutation")
    assert [p.name for p in media.images] == ["01-boss_fight.png", "02-lab.PNG"] and [p.name for p in media.clips] == ["10-clip.mp4"]
    assert [portfolio_media.caption(p) for p in media.images] == ["Boss fight", "Lab"]


@pytest.mark.parametrize("name", ["../cv", "fps-mutation/..", "", "A B", ".."])
def test_only_plain_folder_names(assets, name):
    (assets / "cv" / "x.png").write_bytes(PNG)
    assert portfolio_media.for_project(name) == portfolio_media.Media()


@pytest.mark.parametrize("raw, url", [("https://youtu.be/abc\n", "https://youtu.be/abc"), ("http://x.y", None),
                                      ("javascript:alert(1)", None), ("https://a b", None)])
def test_only_https_video_links(assets, raw, url):
    (assets / "projects" / "fps-mutation" / "video.txt").write_text(raw, encoding="utf-8")
    assert portfolio_media.for_project("fps-mutation").video_url == url


def test_my_part_from_notepad_is_shown_as_text(assets, db):
    (assets / "projects" / "fps-mutation" / "my_part.txt").write_text("Built the <b>boss</b> AI.", encoding="utf-8-sig")
    page = _html(_page())
    assert '<p class="feat-part">Built the &lt;b&gt;boss&lt;/b&gt; AI.</p>' in page and "﻿" not in page


def test_pictures_and_video_show_on_the_page(assets, db):
    folder = assets / "projects" / "fps-mutation"
    for name in ("01-boss.png", "02-lab.png"):
        (folder / name).write_bytes(PNG)
    (folder / "video.txt").write_text("https://youtu.be/abc", encoding="utf-8")
    at = _page()  # until its loop exists, the big row shows its pictures one at a time (< >); no link off the site
    page = _html(at)
    assert not at.image and not at.expander and "https://youtu.be/abc" not in page
    assert 'class="feat-box wide-car"' in page and page.count('class="car-shot"') == 2 and "Boss · 1 / 2" in page


def test_one_wide_picture_is_a_still(assets, db):
    (assets / "projects" / "fps-mutation" / "01-boss.png").write_bytes(PNG)
    at = _page()
    assert len(at.image) == 1 and 'class="feat-box wide-car"' not in _html(at)


def test_the_email_button_follows_the_public_fact(assets, db):
    fact = add_fact(db, "Q: What is Gui's email? | A: gui.made.up@example.com.", "contact")
    assert portfolio_media.public_email() == "gui.made.up@example.com"
    page = _html(_page())
    assert "data-email-open" in page and 'value="gui.made.up@example.com"' in page and "data-email-copy" in page
    assert "to=gui.made.up@example.com" in page and "mailto:" not in page  # Gmail only (owner)
    next(r for r in db.rows("facts") if r["id"] == fact["id"])["visibility"] = "owner_only"
    hidden = _html(_page())
    assert portfolio_media.public_email() is None and "mail.google.com" not in hidden and "data-email" not in hidden


def test_no_email_when_the_database_is_down(assets, db):
    db.fail = lambda role, table, op: table == "facts"
    assert portfolio_media.public_email() is None


def test_the_cv_button_needs_a_pdf(assets, db, monkeypatch):
    (assets / "cv" / "cv.docx").write_bytes(b"x")
    assert set(portfolio_media.cvs().values()) == {None} and not _page().get("download_button")
    assert _html(_page()).count("Coming soon") >= 3  # three cards, each waiting for its PDF
    (assets / "cv" / "cv.pdf").write_bytes(b"%PDF-1.4")
    assert portfolio_media.cvs()["general"].name == "cv.pdf" and len(_page().get("download_button")) == 1
    monkeypatch.setattr(portfolio_media, "MAX_CV_BYTES", 3)
    assert portfolio_media.cvs()["general"] is None


def test_three_resumes_each_on_its_own_card(assets, db):
    for name in ("Gui-Game-Dev-Canva.pdf", "gui-shi-jun-ARVR.pdf", "gui-companies.pdf", "gui-game-v2.pdf"):
        (assets / "cv" / name).write_bytes(b"%PDF-1.4 " + name.encode())
    found = portfolio_media.cvs()
    assert {k: p.name for k, p in found.items()} == {
        "game": "gui-game-v2.pdf", "arvr": "gui-shi-jun-ARVR.pdf", "general": "gui-companies.pdf"}
    at = _page()
    buttons = at.get("download_button")
    assert len(buttons) == 3
    page = _html(at)
    assert page.index("Game development") < page.index("AR / VR development") < page.index(">General<")


def test_every_project_has_a_folder():
    import re
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    names = re.findall(r'"media": "([^"]+)"', (root / "site_content.py").read_text(encoding="utf-8"))
    assert len(names) == 8 and all((root / "assets" / "projects" / n).is_dir() for n in names)
