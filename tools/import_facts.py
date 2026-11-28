"""Import facts from a draft text file into the `facts` table.

Usage (run from the project folder):
    python tools/import_facts.py                    # preview only, writes nothing
    python tools/import_facts.py --apply            # actually insert
    python tools/import_facts.py --file other.txt   # use a different draft file

Line format:   [public|owner_only] topic | fact text
Lines starting with # and blank lines are ignored. Facts whose text already exists
as an active fact are skipped, so re-running is safe.
"""
import argparse
import re
import sys
from pathlib import Path

# Allow running as `python tools/import_facts.py` from the project root.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import facts_store  # noqa: E402
from database import get_setting  # noqa: E402

LINE_RE = re.compile(r"^\[(?P<visibility>[a-z_]+)\]\s*(?P<topic>[a-z]+)\s*\|\s*(?P<text>.+)$")
DEFAULT_FILE = Path(__file__).resolve().parent.parent / "seed" / "facts_draft.txt"


def parse_draft(path: Path) -> tuple[list[dict], list[str]]:
    """Return (facts, problems). Problems are human-readable and include line numbers."""
    parsed: list[dict] = []
    problems: list[str] = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = LINE_RE.match(line)
        if not match:
            problems.append(f"line {number}: does not match '[visibility] topic | text'")
            continue
        visibility, topic = match["visibility"], match["topic"]
        text = facts_store.clean_text(match["text"])
        if visibility not in facts_store.VISIBILITIES:
            problems.append(f"line {number}: visibility must be public or owner_only, got '{visibility}'")
        elif topic not in facts_store.TOPICS:
            problems.append(f"line {number}: unknown topic '{topic}'")
        elif len(text) > facts_store.MAX_FACT_LENGTH:
            problems.append(f"line {number}: fact is {len(text)} characters (max {facts_store.MAX_FACT_LENGTH})")
        else:
            parsed.append({"line": number, "visibility": visibility, "topic": topic, "text": text})
    return parsed, problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE)
    ap.add_argument("--apply", action="store_true", help="write to the database (default is preview only)")
    args = ap.parse_args()

    if not args.file.exists():
        print(f"Draft file not found: {args.file}")
        return 1

    parsed, problems = parse_draft(args.file)
    if problems:
        print("Fix these lines first, nothing was imported:")
        for p in problems:
            print("  -", p)
        return 1

    by_vis = {v: sum(1 for f in parsed if f["visibility"] == v) for v in facts_store.VISIBILITIES}
    print(f"Parsed {len(parsed)} facts: {by_vis['public']} public, {by_vis['owner_only']} owner_only.")

    if not args.apply:
        print("\nPreview (nothing written). Re-run with --apply to import.\n")
        for f in parsed:
            print(f"  [{f['visibility']:<10}] {f['topic']:<12} {f['text'][:90]}")
        return 0

    if not get_setting("SUPABASE_SERVICE_KEY"):
        print("SUPABASE_SERVICE_KEY is not set in .env; refusing to write.")
        return 1

    try:
        existing = {facts_store.clean_text(r["text"]).lower() for r in facts_store.list_facts()}
    except Exception as exc:
        print(f"Could not read the facts table ({type(exc).__name__}). Did you run sql/02_facts_table.sql?")
        return 1

    added = skipped = 0
    for f in parsed:
        if f["text"].lower() in existing:
            skipped += 1
            continue
        facts_store.add_fact(f["text"], f["topic"], visibility=f["visibility"], source="owner")
        existing.add(f["text"].lower())
        added += 1
    print(f"Imported {added} new facts, skipped {skipped} that already existed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
