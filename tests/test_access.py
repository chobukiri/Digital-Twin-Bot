"""Only the owner, in the console (or review) channel, can make the bot do anything."""
from fakes.discord_fake import FakeChannel, FakeInteraction, fake_message
from fakes.llm_fake import SMALL_TALK
from helpers import CONSOLE_ID, OTHER_ID, OWNER_ID, run


def test_owner_chat_in_the_console_is_answered(bot, llm):
    llm.on(SMALL_TALK, "Hey!")
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "hi")))
    assert bot.console.texts == ["Hey!"]


def test_other_people_are_ignored_silently(bot, llm):
    run(bot.on_message(fake_message(OTHER_ID, bot.console, "hi")))
    assert bot.console.sent == [] and llm.calls == []


def test_the_owner_elsewhere_is_ignored(bot, llm):
    elsewhere = FakeChannel(444_444)
    run(bot.on_message(fake_message(OWNER_ID, elsewhere, "hi")))
    assert elsewhere.sent == [] and llm.calls == []


def test_bots_and_webhooks_are_ignored(bot, llm):
    run(bot.on_message(fake_message(OWNER_ID, bot.console, "hi", bot=True)))
    assert bot.console.sent == [] and llm.calls == []


def test_buttons_refuse_other_people(bot, db):
    inter = FakeInteraction(OTHER_ID, bot.console, "tw:ctl:sleep:0")
    run(bot.on_interaction(inter))
    assert inter.replies == ["Only the owner can use these controls."]
    assert bot.state.mode == "on"


def test_buttons_refuse_the_owner_in_another_channel(bot):
    inter = FakeInteraction(OWNER_ID, FakeChannel(444_444), "tw:ctl:sleep:0")
    run(bot.on_interaction(inter))
    assert inter.replies == ["Only the owner can use these controls."]
    assert bot.state.mode == "on"


def test_foreign_buttons_are_left_alone(bot):
    inter = FakeInteraction(OWNER_ID, bot.console, "someone-else:button")
    run(bot.on_interaction(inter))
    assert not inter.response.is_done()


def test_menu_buttons_run_the_typed_path_with_its_checks(bot, llm):
    """A menu button feeds text through on_message, so the owner/channel check still applies."""
    inter = FakeInteraction(OWNER_ID, bot.console, "tw:cmd:newchat:0")
    run(bot.on_interaction(inter))
    assert any("Fresh start" in t for t in bot.console.texts)
    assert bot.console.id == CONSOLE_ID
