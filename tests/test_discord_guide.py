"""tools/post_discord_guide.py: the guide is updated in place, and only the bot's own one."""
import pytest

from tools import post_discord_guide as guide


def msg(mid, text, author="bot"):
    return {"id": mid, "author": {"id": author}, "content": text}


TEXTS = ["# Guide\nnew", "## Site\nnew", "## Limits\nnew"]
OLD = [msg("3", "## Limits\nold"), msg("2", "## Site\nold"), msg("1", "# Guide\nold")]


def test_found_in_the_guides_order():
    assert guide.existing(OLD, "bot", TEXTS) == ["1", "2", "3"]


@pytest.mark.parametrize("recent", [[], OLD[:2], [msg(m["id"], m["content"], "someone") for m in OLD],
                                    [msg("1", "# Guide 2\nold"), *OLD[:2]]])
def test_otherwise_it_is_posted_anew(recent):
    assert guide.existing(recent, "bot", TEXTS) == []


def test_the_real_messages_fit_and_have_different_headings():
    texts = guide.messages()
    assert len(texts) == 3 and len(set(guide.headings(texts))) == 3
