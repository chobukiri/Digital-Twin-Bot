# portfolio_media.py
"""The owner's own files for the project cards and the hero (PLAN.md M3.1).

    assets/projects/<name>/*.png|jpg|jpeg|webp|gif   pictures, shown in file-name order
    assets/projects/<name>/*.mp4|webm                short clips
    assets/projects/<name>/loop.mp4                  the big row's silent preview (loop-test.mp4: PC only)
    assets/projects/<name>/my_part.txt               "My part", plain text
    assets/projects/<name>/video.txt                 one https link to a longer video
    assets/cv/*.pdf                                  the CVs (site_content.CV_KINDS: game, arvr, general)

Anything missing shows nothing. Files that are too large are skipped, so a forgotten original can't
slow the page down. How to name and size them: assets/README.md.
"""
from __future__ import annotations

import base64
import functools
import io
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path

import facts_store
import site_content

logger = logging.getLogger(__name__)

ASSETS = Path(__file__).resolve().parent / "assets"
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
CLIP_TYPES = {".mp4", ".webm"}
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_CLIP_BYTES = 12 * 1024 * 1024
MAX_LOOP_BYTES = 3 * 1024 * 1024
LOOP_NAMES = ("loop", "loop-test")  # in this order: the pushed loop wins over the local test one
MAX_CV_BYTES = 5 * 1024 * 1024
MAX_IMAGES = 12  # was 8; phone screens are small (owner's 9 Expenses Tracker screens, 2026-12-06)
MAX_PART_CHARS = 600
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")


@dataclass
class Media:
    images: list[Path] = field(default_factory=list)
    clips: list[Path] = field(default_factory=list)
    my_part: str = ""
    video_url: str | None = None
    loop: Path | None = None  # the silent preview of a big row: loop.mp4, else the local loop-test.mp4


def caption(path: Path) -> str:
    """'01-boss-fight.png' -> 'Boss fight' (the number only sets the order)."""
    words = re.sub(r"^\d+[-_. ]*", "", path.stem).replace("-", " ").replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def _read(path: Path, limit: int) -> str:
    try:
        return path.read_text(encoding="utf-8-sig").strip()[:limit]  # Notepad may add a BOM
    except (OSError, UnicodeDecodeError):
        return ""


def for_project(name: str) -> Media:
    media = Media()
    folder = ASSETS / "projects" / name
    if not re.fullmatch(r"[a-z0-9-]+", name) or not folder.is_dir():
        return media
    for path in sorted(folder.iterdir(), key=lambda p: p.name.lower()):
        kind = path.suffix.lower()
        limit = MAX_IMAGE_BYTES if kind in IMAGE_TYPES else MAX_CLIP_BYTES if kind in CLIP_TYPES else 0
        if path.stem.lower() in LOOP_NAMES:  # the preview, not one of the clips
            limit = 0
        if not limit or not path.is_file():
            continue
        size = path.stat().st_size
        if not 0 < size <= limit:
            logger.warning("%s is empty or larger than %d MB; not shown.", path.name, limit // 1024 // 1024)
            continue
        (media.images if kind in IMAGE_TYPES else media.clips).append(path)
    media.images = media.images[:MAX_IMAGES]
    media.loop = next((folder / f"{stem}.mp4" for stem in LOOP_NAMES
                       if (folder / f"{stem}.mp4").is_file()
                       and 0 < (folder / f"{stem}.mp4").stat().st_size <= MAX_LOOP_BYTES), None)
    media.my_part = _read(folder / "my_part.txt", MAX_PART_CHARS)
    url = _read(folder / "video.txt", 300)
    media.video_url = url if re.fullmatch(r"https://\S+", url) else None
    return media


def video_size(path: Path) -> tuple[int, int] | None:
    """(width, height) of an .mp4 from its track header ("tkhd"), or None if it can't be read. Used to show a
    tall phone recording in a phone-shaped box. Reads only the start of the file (loops are made with the
    header first, "faststart")."""
    try:
        with open(path, "rb") as f:
            data = f.read(512 * 1024)
    except OSError:
        return None
    at = data.find(b"tkhd")
    if at < 4:
        return None
    size = int.from_bytes(data[at - 4:at], "big")
    box = data[at - 4:at - 4 + size]
    if size < 92 or len(box) != size:
        return None
    width, height = (int.from_bytes(box[-8:-4], "big") >> 16), (int.from_bytes(box[-4:], "big") >> 16)
    return (width, height) if width > 0 and height > 0 else None


def is_tall(path: Path) -> bool:
    """A phone recording held upright: taller than wide."""
    found = video_size(path)
    return bool(found) and found[1] > found[0]


def picture_is_tall(path: Path) -> bool:
    """A phone screenshot held upright: clearly taller than wide (reads only the file's header)."""
    try:
        from PIL import Image  # comes with Streamlit
        with Image.open(path) as im:
            width, height = im.size
    except Exception:  # noqa: BLE001 - an unreadable picture is simply not "tall"
        return False
    return height > width * 1.3


@functools.lru_cache(maxsize=128)
def _thumb(path_text: str, mtime: float, height: int) -> str:
    from PIL import Image
    with Image.open(path_text) as im:
        im = im.convert("RGB")
        if im.height > height:
            im = im.resize((max(1, round(im.width * height / im.height)), height), Image.LANCZOS)
        out = io.BytesIO()
        im.save(out, "JPEG", quality=86, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def thumb_uri(path: Path, height: int) -> str:
    """A picture made at most `height` px high, as a data: address to put straight in the page (the phone
    screens of a project, shown side by side in st.html). "" if it can't be read."""
    try:
        return _thumb(str(path), path.stat().st_mtime, height)
    except Exception:  # noqa: BLE001
        logger.warning("%s could not be read as a picture; not shown.", path.name)
        return ""


def cvs() -> dict[str, Path | None]:
    """Each kind of resume (site_content.CV_KINDS) -> its PDF in assets/cv, or None.

    A PDF belongs to the first kind whose key is in its file name; any other PDF is "general". With
    two for one kind, the last by name wins (so -v2 beats -v1)."""
    folder = ASSETS / "cv"
    found = [p for p in folder.glob("*.pdf") if 0 < p.stat().st_size <= MAX_CV_BYTES] if folder.is_dir() else []
    keys = [k for k, *_ in site_content.CV_KINDS]
    result: dict[str, Path | None] = dict.fromkeys(keys)
    for pdf in sorted(found, key=lambda p: p.name.lower()):
        name = pdf.stem.lower()
        kind = next((k for k in keys if k in name), "general")
        result[kind] = pdf
    return result


def public_email() -> str | None:
    """Gui's email, only while it is a public fact (topic contact). Never written in the code."""
    try:
        rows = facts_store.list_public_facts("contact")
    except Exception as exc:
        logger.warning("Public email unavailable: %s", type(exc).__name__)
        return None
    for row in rows:
        found = _EMAIL_RE.search(row.get("text") or "")
        if found:
            return found.group(0).rstrip(".")
    return None
