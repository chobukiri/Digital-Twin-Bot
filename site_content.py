# site_content.py
"""What the site says that is written by hand: the project cards, the hero lines and the quick prompts.
Kept apart from the page code, so the monthly check (freshness.py) can compare it with the facts.
"""
from __future__ import annotations

# The site's own address: what the Share button copies (never the address bar, which may be localhost).
SITE_URL = "https://jun-portfolio.streamlit.app/"
STATUS_LINE = "Open to internships · from April 2027 · 12 weeks or longer"
AVAILABLE_FROM = "Apr 2027"
LENGTH = "12+ weeks"
CORE_LANGUAGES = ["C#", "C++", "Python", "Swift", "SQL"]
# "I specialize": a space that never breaks, so a line never ends on a lone "I" (laptops, 2026-12-03).
ABOUT = (
    "A final-year Digital Media Technology student at Xiamen University Malaysia, focusing on game "
    "development and interactive media. I specialize in building immersive digital experiences with "
    "Unity and Unreal Engine, and have developed interactive 3D environments and AR mobile applications. "
    "Curious how something was built? My Digital Twin (bottom right) is happy to walk you through "
    "any of my projects."
)

PROJECTS = [
    {
        "name": "AR Automotive Customizer (iOS & Unity)",
        "media": "ar-automotive",  # its folder in assets/projects
        "domain": "AR & Spatial",
        "stack": "Swift, SwiftUI, ARKit, RealityKit, Blender USDZ / Unity",
        "summary": (
            "Interactive car customization app with real-time part swaps, live budget calculation "
            "and technical glossaries. A cross-platform Unity port was explored as well."
        ),
        "repo": "https://github.com/chobukiri/AR-iOS-Automotive-Application",
    },
    {
        "name": "Escape From Mutation",  # the owner's name for it; the repository is still called FPS-Mutation
        "media": "fps-mutation",
        "domain": "Game Dev & VR",
        "stack": "Unreal Engine 5, Blueprints, Combat & Boss Mechanics",
        "summary": (
            "Three-level single-player third-person shooter lab-escape game with gun and knife combat, built with a five-person team."
        ),
        "repo": "https://github.com/chobukiri/FPS-Mutation",
    },
    {
        "name": "Expenses Tracker Mobile App",
        "media": "expenses-tracker",
        "domain": "Mobile & Full-Stack",
        "stack": "Flutter, Dart, SQLite (sqflite), flutter_map / OpenStreetMap",
        "summary": (
            "Cross-platform expense tracker with local SQLite persistence, monthly/category "
            "filtering, OpenStreetMap location picking, and audio feedback."
        ),
        "repo": "https://github.com/chobukiri/Expenses-Tracker-",
    },
    {
        "name": "Digital Twin Bot",
        "media": "digital-twin-bot",
        "domain": "Mobile & Full-Stack",
        "stack": "Python, Streamlit, Discord.py, Supabase",
        "summary": (
            "Portfolio assistant that answers visitors from approved notes, with a Discord console for "
            "managing facts, chats and job scopes, backed by Supabase."
        ),
        "repo": "https://github.com/chobukiri/Digital-Twin-Bot",
    },
    {
        "name": "Unity VR Racing Simulation",
        "media": "vr-racing",
        "domain": "Game Dev & VR",
        "stack": "Unity, C#, Logitech G29 Steering Wheel",
        "summary": (
            "Driving simulation integrating physical steering wheel and pedal input with "
            "vehicle handling and responsive camera feedback."
        ),
        "repo": None,
    },
    {
        "name": "The Forest Promise (AR Storybook)",
        "media": "forest-promise",
        "domain": "AR & Spatial",
        "stack": "Unity, AR",
        "summary": (
            "AR storybook made by a team of three. Scan a card and the story plays; an interaction "
            "menu lets you play a mini-game or go to the next page."
        ),
        "repo": None,
    },
]

# Milestone 4 part A (owner, 2026-12-03): these projects get a big row each, in this order, the preview box
# swapping sides; every other project is a compact card under "More projects". Names are PROJECTS' "media".
FEATURED = ("ar-automotive", "digital-twin-bot", "fps-mutation")

# The Digital Twin Bot's preview box: a small chat that types itself, (visitor's question, the bot's answer).
# Written by hand from public facts, so the box never shows anything that isn't approved.
BOT_GREETING = "Hi! I'm Gui's Digital Twin. Ask me about Gui's projects."
BOT_PREVIEW = [
    ("What is the AR car app?",
     "An iOS app where you place a car in your room and swap its parts live, while a budget updates as you go."),
    ("When can Gui start an internship?", "From April 2027, for 12 weeks or longer."),
    ("Which engines does Gui use?", "Unity and Unreal Engine 5. Escape From Mutation was built in Unreal with Blueprints."),
]

# Public profile pages: the hero's buttons, and the buttons in the chat when a visitor asks. The bot answers
# from the matching facts (topic contact), so a changed link must be changed in both places.
PROFILE_LINKS = [
    ("LinkedIn ↗", "https://www.linkedin.com/in/shijun0909"),
    ("JobStreet ↗", "https://my.jobstreet.com/profiles/gui-shijun-gsckr8mz2v"),
]

# The Resume section: one card per kind, side by side. A PDF in assets/cv belongs to the first kind whose
# key is in its file name, any case (gui-shi-jun-ARVR.pdf -> arvr); any other PDF counts as "general".
# (key, small label above, card title, one line under it)
CV_KINDS = [
    ("game", "For game studios", "Game development", "Unity, Unreal Engine 5, multiplayer and the games I have built."),
    ("arvr", "For AR / VR teams", "AR / VR development", "ARKit, RealityKit, Vuforia and Meta Quest, and the immersive projects I have built."),
    ("general", "For any company", "General", "Education, projects and skills in a classic layout."),
]
# Shown under the resume cards and under the chat's resume buttons.
CV_SAFE_NOTE = "Safe to download: each resume is just a PDF file, nothing else."

# Chip label -> the question it asks. Phrased as full questions so they reach the right facts.
QUICK_PROMPTS = {
    "GitHub projects": "What projects has Gui built?",
    "AR iOS car app": "What is the AR iOS automotive app?",
    "Escape From Mutation": "What is Escape From Mutation?",
    "Apr 2027 internship": "When is Gui available for an internship?",
    "LinkedIn": "What is Gui's LinkedIn profile?",
    "JobStreet": "What is Gui's JobStreet profile?",
    "My profiles": "Where can I find Gui's LinkedIn and JobStreet profiles?",
    "Resume": "Can I download Gui's resume?",
}
