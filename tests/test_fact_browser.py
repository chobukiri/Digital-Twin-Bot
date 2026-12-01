"""The fact browser (type `facts`): browse by topic, open a fact, Edit / visibility / Delete / category,
Add a fact. Every change goes through the existing cards, so nothing changes until a card's button
is pressed, and old versions are kept as history.
"""
import pytest

import fact_browser
from fact_browser import Screen
from fakes.discord_fake import custom_ids
from helpers import add_fact, press, run, say


def browser(bot):
    say(bot, "facts")
    return bot.console.sent[-1]


def ids(message):
    return [c for c in custom_ids(message.view) if c]


def find(message, action):
    return next(c for c in ids(message) if f":fb:{action}:" in c)


@pytest.fixture
def world(db):
    add_fact(db, "Built FPS-Mutation with a five-person team.", topic="projects", id=1)
    add_fact(db, "Q: what is my favourite dessert | A: Ice Cream", topic="personal", id=2)
    add_fact(db, "Internship from April 2027.", topic="availability", visibility="owner_only", id=3)
    add_fact(db, "Old wording.", topic="projects", status="superseded", id=4)
    return db


# --- the state in button ids ----------------------------------------------------------------------------
def test_screens_round_trip_and_survive_garbage():
    s = Screen("skills", "o", 2, "pizza topping")
    assert Screen.decode(s.encode()) == s
    assert Screen.decode("garbage") == Screen() and Screen.decode(None) == Screen()
    assert Screen.decode("99.z.-4.") == Screen()
    assert ":" not in s.encode() and "|" not in s.encode()


@pytest.mark.parametrize("text, clean", [("Pizza!", "pizza"), ("  a   b  ", "a b"), ("x" * 99, "x" * 30),
                                         ("`@everyone` <b>", "everyone b")])
def test_search_words_are_kept_plain(text, clean):
    assert fact_browser.clean_query(text) == clean


# --- opening it ---------------------------------------------------------------------------------------------
def test_typing_facts_opens_the_browser_with_active_facts_only(bot, world):
    msg = browser(bot)
    assert msg.content.startswith("📚 **Fact browser** · all topics · all facts")
    assert "`#1`" in msg.content and "`#3`" in msg.content and "`#4`" not in msg.content  # superseded hidden
    assert "favourite dessert: Ice Cream" in msg.content  # Q&A facts read plainly


def test_the_panel_button_and_the_bang_command(bot, world):
    say(bot, "action")
    press(bot, "tw:cmd:facts:0", bot.console.sent[-1])
    assert bot.console.sent[-1].content.startswith("📚 **Fact browser**")
    say(bot, "!facts")
    assert "3 active fact(s)" in bot.console.texts[-1]  # the plain list still exists


def test_it_works_in_the_middle_of_an_interview_without_being_an_answer(bot, world, llm):
    from fakes.llm_fake import INTERVIEW_QUESTION
    llm.on(INTERVIEW_QUESTION, {"question": "Which languages are you strongest in?"})
    say(bot, "!interview skills")
    say(bot, "facts")
    assert bot.state.interview.answers == [] and bot.console.sent[-1].content.startswith("📚")


# --- browsing ------------------------------------------------------------------------------------------------
def test_topic_menu_filters_and_resets_the_page(bot, world):
    msg = browser(bot)
    press(bot, find(msg, "topic"), msg, values=["projects"])
    assert "projects · all facts" in msg.content and "`#1`" in msg.content and "`#2`" not in msg.content


def test_the_filter_button_cycles_all_public_owner(bot, world):
    msg = browser(bot)
    press(bot, find(msg, "vis"), msg)
    assert "public only" in msg.content and "`#3`" not in msg.content
    press(bot, find(msg, "vis"), msg)
    assert "owner only" in msg.content and "`#3`" in msg.content and "`#1`" not in msg.content
    press(bot, find(msg, "vis"), msg)
    assert "all facts" in msg.content


def test_paging(bot, db):
    for i in range(1, 20):
        add_fact(db, f"Fact number {i}.", topic="skills", id=i)
    msg = browser(bot)
    assert "page 1 of 3" in msg.content and msg.view.children[2].disabled  # Previous is off on page 1
    press(bot, find(msg, "next"), msg)
    assert "page 2 of 3" in msg.content and "`#9`" in msg.content and "`#1`" not in msg.content
    press(bot, find(msg, "next"), msg)
    press(bot, find(msg, "next"), msg)  # a stale click past the end stays on the last page
    assert "page 3 of 3" in msg.content
    press(bot, find(msg, "prev"), msg)
    assert "page 2 of 3" in msg.content


def test_search_and_clear(bot, world):
    msg = browser(bot)
    opened = press(bot, find(msg, "search"), msg)
    assert opened.response.modal is not None
    press(bot, f"tw:fbm:search:0|{Screen().encode()}", msg, fields={"q": "Dessert"})
    assert "matching “dessert”" in msg.content and "`#2`" in msg.content and "`#1`" not in msg.content
    press(bot, find(msg, "clear"), msg)
    assert "matching" not in msg.content and "`#1`" in msg.content


def test_an_empty_result_says_so_and_offers_add(bot, world):
    msg = browser(bot)
    press(bot, f"tw:fbm:search:0|{Screen().encode()}", msg, fields={"q": "zzzz"})
    assert "No facts match" in msg.content and not any(":fb:open:" in c for c in ids(msg))


def test_close(bot, world):
    msg = browser(bot)
    press(bot, find(msg, "close"), msg)
    assert msg.view is None and "closed" in msg.content


# --- one fact ----------------------------------------------------------------------------------------------------
def open_fact(bot, fact_id=1):
    msg = browser(bot)
    press(bot, find(msg, "open"), msg, values=[str(fact_id)])
    return msg


def test_opening_a_fact_shows_it_with_its_buttons(bot, world):
    msg = open_fact(bot, 1)
    assert "**Fact #1** · projects · public" in msg.content and "FPS-Mutation" in msg.content
    assert [c.label for c in msg.view.children] == ["Edit…", "Make owner only", "Delete…", "Change category…",
                                                    "‹ Back to the list"]
    msg3 = open_fact(bot, 3)
    assert "Make public" in [c.label for c in msg3.view.children]


def test_back_returns_to_the_same_page_and_filter(bot, world):
    msg = browser(bot)
    press(bot, find(msg, "topic"), msg, values=["projects"])
    press(bot, find(msg, "open"), msg, values=["1"])
    press(bot, find(msg, "back"), msg)
    assert "projects · all facts" in msg.content


def test_edit_opens_a_prefilled_form_then_makes_an_update_card(bot, world):
    msg = open_fact(bot, 1)
    opened = press(bot, find(msg, "dedit"), msg)
    modal = opened.response.modal
    assert modal.children[0].default == "Built FPS-Mutation with a five-person team."
    submit = press(bot, f"tw:fbm:edit:1|{Screen().encode()}", msg, fields={"text": "Built FPS-Mutation with a 5-person team."})
    card = bot.console.sent[-1]
    assert "Update fact #1?" in card.content and "5-person" in card.content
    assert "card is below" in submit.replies[-1]
    assert world.rows("facts")[0]["text"].startswith("Built FPS-Mutation with a five")  # nothing changed yet
    press(bot, [c for c in custom_ids(card.view) if ":fact:pub:" in (c or "")][0], card)
    texts = {r["id"]: (r["text"], r["status"]) for r in world.rows("facts")}
    assert texts[1][1] == "superseded" and any("5-person" in t for t, st in texts.values() if st == "active")


@pytest.mark.parametrize("typed, said", [("Built FPS-Mutation with a five-person team.", "same text"),
                                         ("Internship from April 2027.", "already says exactly that"),
                                         ("   ", "empty")])
def test_edit_refuses_nonsense(bot, world, typed, said):
    msg = open_fact(bot, 1)
    sent_before = len(bot.console.sent)
    submit = press(bot, f"tw:fbm:edit:1|{Screen().encode()}", msg, fields={"text": typed})
    assert said in submit.replies[-1] and len(bot.console.sent) == sent_before


def test_visibility_button_makes_a_confirm_card(bot, world):
    msg = open_fact(bot, 1)
    press(bot, find(msg, "dvis"), msg)
    card = bot.console.sent[-1]
    assert "Make fact #1 owner only?" in card.content
    assert world.rows("facts")[0]["visibility"] == "public"  # not yet
    press(bot, [c for c in custom_ids(card.view) if ":fact:confirm:" in (c or "")][0], card)
    assert world.rows("facts")[0]["visibility"] == "owner_only"


def test_delete_button_makes_a_confirm_card_and_keeps_history(bot, world):
    msg = open_fact(bot, 1)
    press(bot, find(msg, "ddel"), msg)
    card = bot.console.sent[-1]
    assert "Delete fact #1?" in card.content and world.rows("facts")[0]["status"] == "active"
    press(bot, [c for c in custom_ids(card.view) if ":fact:confirm:" in (c or "")][0], card)
    assert world.rows("facts")[0]["status"] == "rejected"  # kept as history, not erased


def test_a_fact_that_vanished_sends_you_back_to_the_list(bot, world):
    msg = open_fact(bot, 1)
    world.rows("facts")[0]["status"] = "rejected"  # deleted meanwhile (by a card, or on another device)
    inter = press(bot, find(msg, "ddel"), msg)
    assert "isn't active any more" in inter.replies[-1] and msg.content.startswith("📚")
    assert not [m for m in bot.console.sent if m.content.startswith("🗑️")]


def test_change_category_is_immediate_and_redraws_the_fact(bot, world):
    msg = open_fact(bot, 1)
    assert "no category yet" in msg.content
    opened = press(bot, find(msg, "dcat"), msg)
    assert opened.response.modal is not None
    press(bot, f"tw:fbm:cat:1|{Screen().encode()}", msg, fields={"path": "Work > Games > FPS"})
    assert "📂 Work › Games › FPS" in msg.content and "Category changed" in msg.content


# --- adding ----------------------------------------------------------------------------------------------------------
def test_add_a_fact_in_the_browsed_topic(bot, world):
    msg = browser(bot)
    press(bot, find(msg, "topic"), msg, values=["skills"])
    opened = press(bot, find(msg, "add"), msg)
    assert "(skills)" in opened.response.modal.title
    state_id = Screen("skills").encode()
    press(bot, f"tw:fbm:add:0|{state_id}", msg, fields={"text": "I know Python and Swift."})
    card = bot.console.sent[-1]
    assert "Save this fact?" in card.content and "Topic: **skills**" in card.content
    press(bot, [c for c in custom_ids(card.view) if ":fact:pub:" in (c or "")][0], card)
    assert any(r["text"] == "I know Python and Swift." and r["visibility"] == "public" for r in world.rows("facts"))


def test_add_without_a_topic_guesses_one_and_refuses_duplicates(bot, world):
    msg = browser(bot)
    press(bot, f"tw:fbm:add:0|{Screen().encode()}", msg, fields={"text": "I am studying digital media."})
    assert "Topic: **" in bot.console.sent[-1].content
    sent_before = len(bot.console.sent)
    dup = press(bot, f"tw:fbm:add:0|{Screen().encode()}", msg, fields={"text": "Internship from April 2027."})
    assert "already says exactly that" in dup.replies[-1] and len(bot.console.sent) == sent_before


# --- safety ----------------------------------------------------------------------------------------------------------
def test_only_the_owner_can_use_it(bot, world):
    from fakes.discord_fake import FakeInteraction
    from helpers import OTHER_ID
    msg = browser(bot)
    inter = FakeInteraction(OTHER_ID, bot.console, find(msg, "next"), message=msg)
    run(bot.on_interaction(inter))
    assert "Only the owner" in inter.replies[-1]


def test_asleep_or_off_the_buttons_are_refused(bot, world):
    msg = browser(bot)
    bot.state.mode = "sleep"
    inter = press(bot, find(msg, "next"), msg)
    assert inter.replies and msg.content.startswith("📚")


def test_every_screen_fits_discords_limits(bot, db):
    for i in range(1, 60):
        add_fact(db, "A long fact " + "x" * 400, topic=fact_browser.TOPIC_CHOICES[1 + i % 7], id=i)
    msg = browser(bot)
    assert len(msg.content) <= 2000
    press(bot, f"tw:fbm:search:0|{Screen().encode()}", msg, fields={"q": "p" * 40})
    for item in msg.view.children:
        assert len(item.custom_id) <= 100
        assert len(getattr(item, "options", []) or []) <= 25
        if getattr(item, "label", None):
            assert len(item.label) <= 80
    press(bot, find(msg, "clear"), msg)
    press(bot, find(msg, "open"), msg, values=["5"])
    assert len(msg.content) <= 2000 and all(len(c.custom_id) <= 100 for c in msg.view.children)

@pytest.mark.parametrize("query, ids", [("18", [18, 30]), ("#18", [18, 30]), ("1", [30]), ("30", [30]), ("7", []), ("18 unity", [18])])
def test_search_by_number(db, query, ids):
    add_fact(db, "Gui works with Unity.", id=18)
    add_fact(db, "Gui finished 18 levels.", id=30)
    page = fact_browser.load(Screen(query=fact_browser.clean_query(query)))
    assert [f["id"] for f in page.rows] == ids
