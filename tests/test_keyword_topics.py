"""A new word taught through "Write my own" can belong to several topics (sql/10).

The topic menu is multi-select, the bot suggests topics (pre-ticked, one-click "Use suggestion"),
and "Every topic" covers general words such as "questions".
"""
import pytest

import facts_store
import twin_core
import vocab
from fakes import supabase_fake
from fakes.discord_fake import custom_ids
from helpers import press

SUGGEST_TOPICS = "You help a portfolio chatbot file a new word under topics"


@pytest.fixture
def card(bot, db):
    """An unknown phrase from a visitor's question, waiting for review."""
    db.seed("unknown_terms", {"term": "visitor questions", "example_question": "what are the visitor questions?"})
    return db.rows("unknown_terms")[0]["id"]


def write_own(bot, term_id, typed="questions"):
    return press(bot, f"tw:unkm:{term_id}", fields={"term": typed})


def picker(inter):
    view = inter.followup.messages[-1]["view"]
    return view, custom_ids(view)


def test_the_menu_takes_several_topics_with_the_suggestion_pre_ticked(bot, card, llm):
    llm.on(SUGGEST_TOPICS, {"topics": ["projects", "skills", "made-up"]})
    inter = write_own(bot, card)
    assert "💡 Suggested: **projects, skills**" in inter.replies[-1]
    view, ids = picker(inter)
    menu = view.children[0]
    assert menu.min_values == 1 and menu.max_values == len(facts_store.TOPICS)
    assert [o.value for o in menu.options if o.default] == ["projects", "skills"]  # invalid topic dropped
    assert any(i.startswith(f"tw:unk:nt:{card}|") for i in ids)
    assert "Use suggestion: projects, skills" in [c.label for c in view.children[1:]]


def test_the_suggestion_prompt_wraps_the_visitors_question(bot, card, llm):
    import untrusted
    llm.on(SUGGEST_TOPICS, {"topics": []})
    write_own(bot, card)
    call = llm.calls_for(SUGGEST_TOPICS)[0]
    assert untrusted.PROMPT_RULE in call["system"] and "<visitor_message>" in call["messages"][-1]["content"]


def test_ticking_several_topics_saves_them_all(bot, db, card, llm):
    inter = press(bot, f"tw:unk:newterm:{card}|questions", values=["projects", "experience", "skills"])
    assert vocab.load_custom_keywords()["questions"] == {"projects", "experience", "skills"}
    assert vocab.topics_for_term("visitor questions") == set()  # an alias, resolved through "questions"
    assert vocab.analyze("any questions about Gui?", "owner").topics >= {"projects", "experience", "skills"}
    assert "topics: projects, experience, skills" in inter.replies[-1]
    assert db.rows("unknown_terms")[0]["status"] == "mapped"


def test_use_suggestion_saves_in_one_click(bot, card, llm):
    llm.on(SUGGEST_TOPICS, {"topics": ["education", "skills"]})
    inter = write_own(bot, card)
    button = next(c for c in picker(inter)[0].children[1:] if c.label.startswith("Use suggestion"))
    press(bot, button.custom_id)
    assert vocab.load_custom_keywords()["questions"] == {"education", "skills"}


def test_every_topic_button(bot, card, llm):
    inter = write_own(bot, card)  # model gives nothing: no suggestion button, "Every topic" still there
    view, _ = picker(inter)
    assert [c.label for c in view.children[1:]] == ["Every topic"]
    done = press(bot, view.children[1].custom_id)
    assert vocab.load_custom_keywords()["questions"] == set(facts_store.TOPICS)
    assert "every topic" in done.replies[-1]


def test_one_topic_still_works(bot, card, llm):
    press(bot, f"tw:unk:newterm:{card}|questions", values=["experience"])
    assert vocab.load_custom_keywords()["questions"] == {"experience"}


def test_before_sql_10_only_the_first_topic_is_saved_and_the_owner_is_told(bot, card, llm, monkeypatch):
    monkeypatch.setattr(supabase_fake, "SQL10_RUN", False)
    inter = press(bot, f"tw:unk:newterm:{card}|questions", values=["projects", "skills"])
    assert vocab.load_custom_keywords()["questions"] == {"projects"}
    assert "sql/10_keyword_topics.sql" in inter.replies[-1]


def test_buttons_fit_discords_limits(bot):
    term = "w" * 60
    view = __import__("console_review").topic_picker_view(99999999, term, list(facts_store.TOPICS))
    assert all(len(c.custom_id) <= 100 for c in view.children)
    assert all(len(getattr(c, "label", "") or "") <= 80 for c in view.children)


def test_a_known_word_still_maps_directly_without_the_picker(bot, card, llm):
    inter = write_own(bot, card, typed="internship")
    assert not inter.followup.messages or inter.followup.messages[-1].get("view") is None
    assert llm.calls_for(SUGGEST_TOPICS) == []
