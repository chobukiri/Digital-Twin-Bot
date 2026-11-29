"""The action panel (`action`): every button runs the same path as typing the command."""
from fakes.llm_fake import INTERVIEW_QUESTION
from helpers import add_fact, button_id, press, say, with_button


def _panel(bot):
    say(bot, "action")
    return bot.console.sent[-1]


def test_action_opens_the_panel(bot):
    panel = _panel(bot)
    assert panel.content.startswith("🧰 **Action panel**")
    assert button_id(panel, "tw:cmd:interview:")  # the topic menu
    assert button_id(panel, "tw:cmd:close:")


def test_a_plain_button_runs_the_command(bot, db):
    add_fact(db, "I live in Kuala Lumpur.", visibility="owner_only")
    panel = _panel(bot)
    press(bot, "tw:cmd:facts:0", panel)  # Browse facts: since the fact browser, this opens it
    assert bot.console.sent[-1].content.startswith("📚 **Fact browser**") and "Kuala Lumpur" in bot.console.texts[-1]
    say(bot, "!facts")  # the plain list is still there
    assert "1 active fact(s)" in bot.console.texts[-1]


def test_a_button_with_input_opens_a_form_and_checks_it(bot, db):
    fact = add_fact(db, "I live in Kuala Lumpur.", visibility="owner_only")
    panel = _panel(bot)
    opened = press(bot, "tw:cmd:delete:0", panel)
    assert opened.response.modal is not None

    bad = press(bot, "tw:cmdm:delete:0", panel, fields={"id": "twelve"})
    assert "must be a number" in bad.replies[0]

    press(bot, "tw:cmdm:delete:0", panel, fields={"id": f"#{fact['id']}"})
    card = bot.console.sent[-1]
    assert f"Delete fact #{fact['id']}?" in card.content
    assert db.rows("facts")[0]["status"] == "active"  # the menu itself never changes anything


def test_the_topic_menu_starts_an_interview(bot, llm):
    llm.on(INTERVIEW_QUESTION, {"question": "Which programming languages are you strongest in?"})
    panel = _panel(bot)
    press(bot, "tw:cmd:interview:0", panel, values=["skills"])
    assert bot.state.interview is not None and bot.state.interview.topic == "skills"


def test_action_during_an_interview_is_not_an_answer(bot, llm):
    llm.on(INTERVIEW_QUESTION, {"question": "Which programming languages are you strongest in?"})
    say(bot, "!interview skills")
    say(bot, "action")
    assert bot.state.interview.answers == [] and bot.state.interview.answered == 0
    assert bot.console.sent[-1].content.startswith("🧰 **Action panel**")


def test_close_removes_the_buttons(bot):
    panel = _panel(bot)
    press(bot, "tw:cmd:close:0", panel)
    assert panel.view is None and "closed" in panel.content


def test_commands_lists_but_has_no_buttons(bot):
    say(bot, "!commands")
    assert not with_button(bot, "tw:cmd:")
    assert "!interview <topic>" in "\n".join(bot.console.texts)


def test_an_old_menu_button_is_answered_politely(bot):
    inter = press(bot, "tw:cmd:no-such-command:0")
    assert "older version" in inter.replies[0]


def test_more_and_back_switch_pages(bot):
    panel = _panel(bot)
    press(bot, "tw:cmd:more:0", panel)
    assert panel.content.startswith("🧰 **Action panel · more**")
    assert button_id(panel, "tw:cmd:journal:") and button_id(panel, "tw:cmd:back:")
    press(bot, "tw:cmd:back:0", panel)
    assert panel.content == bot.console_menu.command_menu.MENU_TEXT and button_id(panel, "tw:cmd:interview:")


def test_chat_limits_buttons(bot, db):
    db.seed("chat_limit_settings", {"id": 1})
    panel = _panel(bot)
    press(bot, "tw:cmd:limits:0", panel)
    assert "Chat limits" in bot.console.texts[-1]
    press(bot, "tw:cmdm:setlimit:0", panel, fields={"name": "daily", "number": "100"})
    assert db.rows("chat_limit_settings")[0]["global_daily"] == 100


def test_every_command_is_on_a_page_and_in_the_list(bot):
    from command_menu import BY_KEY, MORE_ROWS, ROWS, commands_text
    on_pages = {k for rows in (ROWS, MORE_ROWS) for row in rows for k in row}
    assert set(BY_KEY) <= on_pages
    text = commands_text()
    assert all((c.usage or c.cmd) in text for c in BY_KEY.values())
    assert "/bot site" in text and "#twin-live" in text
