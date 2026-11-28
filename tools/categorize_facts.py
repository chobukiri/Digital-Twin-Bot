"""File existing facts into the category tree (PLAN.md section H).

Usage (run from the project folder):
    python tools/categorize_facts.py             # preview only, writes nothing
    python tools/categorize_facts.py --apply     # create categories and file the facts
    python tools/categorize_facts.py --all       # include every fact, not just taught Q&A answers

Only active facts that have no category yet are considered. When applying, facts are
filed one at a time so each suggestion can reuse the categories created before it.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import categories_store  # noqa: E402
import facts_store  # noqa: E402
import twin_core  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="write to the database (default is preview only)")
    ap.add_argument("--all", action="store_true", help="include facts that are not 'Q: ... | A: ...' answers")
    args = ap.parse_args()

    try:
        facts = facts_store.list_facts()
        categories_store.load()
    except Exception as exc:
        print(f"Could not read the tables ({type(exc).__name__}). Did you run sql/06_categories.sql?")
        return 1

    todo = [f for f in facts if not f.get("category_id") and (args.all or f["text"].startswith("Q:"))]
    if not todo:
        print("Nothing to file: every matching fact already has a category.")
        return 0

    print(f"{len(todo)} fact(s) to file{'' if args.apply else ' (preview, nothing will be written)'}:\n")
    for f in todo:
        names = twin_core.suggest_category_path(f["text"])
        label = categories_store.format_path(names) if names else "(no category suggested)"
        print(f"  #{f['id']} [{f['visibility']}] {f['text'][:70]}\n      -> {label}")
        if args.apply and names:
            categories_store.set_fact_category(f["id"], categories_store.ensure_path(names))
    if not args.apply:
        print("\nRe-run with --apply to file them. You can change any of them later with !setcat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
