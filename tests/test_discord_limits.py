"""Discord's hard limits: 5 rows of 5, 25 options, 45-character form labels,
100-character custom_ids, 2,000-character messages."""
import pytest

import command_menu
import facts_store
import twin_write


def _rows(view):
    """The action rows exactly as discord.py sends them."""
    return view.to_components()


def _check_view(view):
    assert len(view.children) <= 25
    rows = _rows(view)
    assert len(rows) <= 5
    for row in rows:
        items = row["components"]
        assert len(items) <= 5
        if any(i["type"] != 2 for i in items):  # a select menu needs a row of its own
            assert len(items) == 1
    for item in view.children:
        assert len(item.custom_id) <= 100
        if getattr(item, "label", None):
            assert len(item.label) <= 80
        if getattr(item, "options", None) is not None:
            assert len(item.options) <= 25


def test_action_panel_fits(bot):
    view = bot.console_menu.menu_view()
    _check_view(view)
    assert len(_rows(view)) <= 5
    more = bot.console_menu.more_view()
    _check_view(more)
    assert len(_rows(more)) <= 5


def test_every_command_form_fits(bot):
    for command in command_menu.COMMANDS:
        if not command.fields:
            continue
        modal = bot.console_menu.CommandModal(command)
        assert len(modal.title) <= 45
        assert len(modal.children) <= 5
        for item in modal.children:
            assert len(item.label) <= 45  # TextInput.label (deprecated name, same limit)


@pytest.mark.parametrize("payload", [
    {"action": "add", "text": "x", "topic": "personal"},
    {"action": "update", "text": "x", "topic": "personal", "auto": True,
     "target_id": 1, "target_text": "y", "target_visibility": "public", "target_topic": "personal"},
    {"action": "delete", "target_id": 1, "target_text": "y", "target_visibility": "public", "target_topic": "personal"},
    {"action": "visibility", "visibility": "public", "target_id": 1, "target_text": "y"},
    {"action": "unclear", "message": "x"},
])
def test_fact_cards_fit(bot, payload):
    _check_view(bot.console_cards.fact_view(99999999, payload))
    longest = dict(payload)
    for key in ("text", "target_text", "message"):
        if key in longest:
            longest[key] = "w" * facts_store.MAX_FACT_LENGTH
    assert len(twin_write.describe(longest)) <= 2000


def test_interview_review_items_fit(bot):
    payload = {"action": "update", "text": "w" * 1000, "target_id": 1, "target_text": "w" * 1000,
               "question": "q" * 200, "index": 15, "total": 15, "choice": "public", "review": True}
    assert len(twin_write.review_text(payload)) <= 2000
    assert len(twin_write.review_text(payload, final="✅ Saved as fact #123456 (public).")) <= 2000
    _check_view(bot.console_interview.review_view(99999999, payload))


def test_review_card_and_topic_picker_fit(bot):
    import review_board
    _check_view(review_board.unknown_view({"id": 99999999, "suggestion": "internship"}))
    _check_view(bot.console_review.topic_picker_view(99999999, "w" * 60))


@pytest.mark.parametrize("command", [c for c in command_menu.COMMANDS if c.fields], ids=lambda c: c.key)
def test_command_forms_build_the_typed_command(command):
    values = {f.id: ("12" if f.id == "id" else "value") for f in command.fields}
    text, err = command_menu.build(command, values)
    assert err == "" and text.startswith(command.cmd + " ")


def test_command_form_rejects_a_non_number():
    text, err = command_menu.build(command_menu.BY_KEY["delete"], {"id": "twelve"})
    assert text is None and "number" in err
