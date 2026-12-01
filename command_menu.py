# command_menu.py
"""Every console command as a button, so nothing has to be memorised. No Discord code here.

    action          (typed alone)  -> the action panel: a button for every command, and Close
    !commands/!help                -> the list of commands with what they do (text only)

A button runs exactly the same command as typing it (main_bot feeds the command text through the
normal message path), so the rules, checks and confirm steps are identical. Commands that need
input open a small form; the form's fields are joined into the command's usual text.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import facts_store

MENU_WORDS = frozenset({"action", "actions"})
FACTS_WORDS = frozenset({"facts", "fact", "browse facts", "fact browser", "facts browser", "my facts"})
HELP_COMMANDS = frozenset({"!commands", "!help"})


@dataclass(frozen=True)
class Field:
    id: str
    label: str                 # max 45 characters (Discord)
    placeholder: str = ""
    paragraph: bool = False
    max_length: int = 300


@dataclass(frozen=True)
class Command:
    key: str                   # used in the button id
    cmd: str                   # what it runs, e.g. "!facts"
    label: str                 # button text
    about: str                 # one line for !commands
    fields: tuple[Field, ...] = field(default_factory=tuple)
    join: str = ""             # how the fields become the argument, e.g. "{id} = {path}"
    usage: str = ""            # typed form, for !commands


_ID = Field("id", "Fact number", "e.g. 12  (the list is under Facts)", max_length=10)

COMMANDS: tuple[Command, ...] = (
    # facts
    Command("facts", "!facts", "Browse facts", "list every active fact with its number (or type `facts` to browse them)"),
    Command("pending", "!pending", "Pending", "cards still waiting for a decision, with links"),
    Command("delete", "!delete", "Delete a fact…", "remove a fact (asks first; kept as history)",
            (_ID,), "{id}", "!delete <number>"),
    Command("hide", "!hide", "Hide a fact…", "make a fact owner only (asks first)", (_ID,), "{id}", "!hide <number>"),
    Command("share", "!share", "Share a fact…", "make a fact public (asks first)", (_ID,), "{id}", "!share <number>"),
    # categories and words
    Command("categories", "!categories", "Categories", "the category tree with fact numbers"),
    Command("setcat", "!setcat", "File a fact…", "put a fact in a category",
            (_ID, Field("path", "Category path", "e.g. Food & Drink > Food > Dessert", max_length=130)),
            "{id} = {path}", "!setcat <number> = <path>"),
    Command("movecat", "!movecat", "Move category…", "move a category (and what's under it)",
            (Field("category", "Category to move", "e.g. Dessert", max_length=130),
             Field("parent", "New parent (or: top)", "e.g. Food & Drink > Food", max_length=130)),
            "{category} = {parent}", "!movecat <category> = <new parent | top>"),
    Command("renamecat", "!renamecat", "Rename category…", "rename a category",
            (Field("category", "Category to rename", "e.g. Pizza topping", max_length=130),
             Field("name", "New name", "e.g. Pizza toppings", max_length=40)),
            "{category} = {name}", "!renamecat <category> = <new name>"),
    Command("alias", "!alias", "Teach a word…", "teach the bot that a word means a known term",
            (Field("word", "The word", "e.g. industrial training", max_length=60),
             Field("term", "What it means", "e.g. internship", max_length=60)),
            "{word} = {term}", "!alias <word> = <term>"),
    # chat
    Command("ask", "!ask", "Ask…", "ask a question (owner view)",
            (Field("question", "Your question", "e.g. What are my skills?", True, 1000),), "{question}", "!ask <question>"),
    Command("askpublic", "!askpublic", "Ask as visitor…", "preview what a visitor would get",
            (Field("question", "The visitor's question", "e.g. What projects has Gui built?", True, 1000),),
            "{question}", "!askpublic <question>"),
    Command("newchat", "!newchat", "New chat", "forget the last few messages"),
    Command("unknown", "!unknown", "Unknown words", "words waiting for review"),
    # site and system
    Command("jobs", "!jobs", "Job scopes", "job scopes visitors sent you: open one to read it (also in #twin-review)", usage="!jobs [number]"),
    Command("status", "!status", "Status", "is the bot and the database connected"),
    Command("limits", "!limits", "Chat limits", "the website chat's limits, this month's use and its mode"),
    Command("setlimit", "!limits", "Change a limit…", "change one website chat limit",
            (Field("name", "Which (visitor, daily, … background)", "e.g. daily", max_length=12),
             Field("number", "New number", "e.g. 100", max_length=7)),
            "{name} {number}", "!limits <visitor|daily|month|requests|idle|background> <number>"),
    Command("log", "!log", "Log…", "add a note to the analytics log",
            (Field("note", "Event or note", paragraph=True, max_length=500),), "{note}", "!log <note>"),
    Command("journal", "!journal", "Journal…", "add an engineering-journal entry (shown on the site)",
            (Field("phase", "Phase", "e.g. Milestone 1", max_length=100),
             Field("concept", "Concept", "e.g. Interview mode", max_length=200),
             Field("learnings", "Key learnings", paragraph=True, max_length=1000)),
            "{phase} | {concept} | {learnings}", "!journal <phase> | <concept> | <learnings>"),
    Command("vault", "!vault", "Vault…", "save a code snippet to the vault (shown on the site)",
            (Field("language", "Language", "e.g. Python", max_length=50),
             Field("code", "Code", paragraph=True, max_length=1500),
             Field("summary", "Summary", paragraph=True, max_length=500)),
            "{language} | {code} | {summary}", "!vault <language> | <code> | <summary>"),
    Command("report", "!report", "Last 7 days", "what visitors asked and what the site couldn't answer (the report itself comes on Mondays)"),
    Command("check", "!check", "Check my facts", "are the facts still right, does the site say the same, did answers help (also by itself)"),
    Command("learn", "!github", "Learn from GitHub", "read your public repositories now and propose facts (also once a day)"),
    Command("github", "!github", "GitHub sync…", "log a repo's latest commit to the vault",
            (Field("repo", "Repository name", "e.g. FPS-Mutation", max_length=100),), "{repo}", "!github <repo>"),
)
BY_KEY = {c.key: c for c in COMMANDS}

# Button rows (Discord: at most 5 rows of 5). Page 1: row 0 is the interview topic menu.
# "more" / "back" switch pages, "close" removes the buttons (the panel's own buttons, not commands).
CLOSE, MORE, BACK = "close", "more", "back"
ROWS: tuple[tuple[str, ...], ...] = (
    ("facts", "pending", "delete", "hide", "share"),
    ("categories", "setcat", "movecat", "renamecat", "alias"),
    ("ask", "askpublic", "newchat", "unknown", "status"),
    ("limits", "setlimit", "jobs", MORE, CLOSE),
)
# Page 2: the site's other tabs and the log.
MORE_ROWS: tuple[tuple[str, ...], ...] = (
    ("report", "check", "learn"),
    ("log", "journal", "vault", "github"),
    (BACK, CLOSE),
)
PANEL_BUTTONS = {CLOSE: "Close", MORE: "More ›", BACK: "‹ Back"}
INTERVIEW_TOPICS = facts_store.TOPICS


def _words(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]+", "", (text or "").lower()).split())


def is_menu_request(text: str) -> bool:
    return _words(text) in MENU_WORDS


def is_facts_request(text: str) -> bool:
    """`facts` typed alone opens the fact browser (`!facts` still prints the plain list)."""
    return not (text or "").lstrip().startswith("!") and _words(text) in FACTS_WORDS


def build(command: Command, values: dict[str, str]) -> tuple[str | None, str]:
    """The command text from a submitted form. Returns (text, error)."""
    clean: dict[str, str] = {}
    for f in command.fields:
        raw = values.get(f.id) or ""
        value = raw.strip() if f.id == "code" else " ".join(raw.split())  # code keeps its line breaks
        if not value:
            return None, f"Fill in **{f.label}**."
        if f.id == "id" and not value.lstrip("#").isdigit():
            return None, "The fact number must be a number, e.g. 12. Press **Facts** to see them."
        clean[f.id] = value.lstrip("#") if f.id == "id" else value
    if "|" in command.join and any("|" in v for k, v in clean.items() if k != command.fields[-1].id):
        return None, "Please don't use the | character in those fields."
    return f"{command.cmd} {command.join.format(**clean)}".strip(), ""


MENU_TEXT = "🧰 **Action panel** · tap one to run it. (`!commands` lists them all with what they do.)"
MORE_TEXT = "🧰 **Action panel · more** · the last 7 days, check my facts, learn from GitHub, and the site's log, journal, code vault and GitHub sync."
MENU_CLOSED = "🔒 **Action panel** · closed. Type `action` to open it again."


def commands_text() -> str:
    """The !commands list: every command, what it does, and how to type it."""
    groups = (
        ("Facts", ("facts", "pending", "delete", "hide", "share")),
        ("Categories and words", ("categories", "setcat", "movecat", "renamecat", "alias")),
        ("Chat", ("ask", "askpublic", "newchat", "unknown")),
        ("Website chat", ("limits", "setlimit", "jobs")),
        ("Site and system", ("status", "report", "check", "learn", "log", "journal", "vault", "github")),
    )
    lines = ["📖 **Commands** · type one, or type `action` for the action panel (a button for each)."]
    lines.append("\n**Interview**\n`!interview <topic>` · ask me questions and review the answers "
                 f"(topics: {', '.join(INTERVIEW_TOPICS)}) · `!stop` ends one")
    for title, keys in groups:
        lines.append(f"\n**{title}**")
        for key in keys:
            c = BY_KEY[key]
            lines.append(f"`{c.usage or c.cmd}` · {c.about}")
    lines.append("`/bot site` · usage and the mode, from any device (PC off too) · "
                 "`/bot site mode:normal|low|off` · switch the website chat's mode")
    lines.append("\n**Visitors** (Supabase, works with the PC off)\n"
                 "#twin-review · a card per visitor: +10 / +25 / +50 / Unlimited today / Custom… / No, and warnings; a card per job scope: Interested / Not now / Delete…\n"
                 "#twin-live · a thread per visitor's chat: Take over / Reply… / Hand back / Delete chat… "
                 "(or type in the thread while the PC bot runs)")
    lines.append("\n**Typed words**\n`facts` · the fact browser: pick a topic, open a fact, then Edit / Make public or owner only / "
                 "Delete / Change category, or Add a fact · `action` · the action panel (buttons) · "
                 "`bot panel` · sleep, restart, turn off · "
                 "`start bot` · turn a sleeping or turned-off bot on · `/bot start` · the same, from any device")
    lines.append("Anything else you type is chat: questions are answered, and facts you state become cards to save.")
    return "\n".join(lines)
