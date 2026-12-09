# site_content.py
"""What the site says that is written by hand: the project cards, the hero lines and the quick prompts.
Kept apart from the page code, so the monthly check (freshness.py) can compare it with the facts.
"""
from __future__ import annotations

# The site's own address (never the address bar, which may be localhost); tools/keep_awake.py opens it.
SITE_URL = "https://jun-portfolio.streamlit.app/"
# What the Share button copies (owner, 2026-12-09): the link preview page, which shows the owner's own preview
# in LinkedIn, WhatsApp and e-mail and forwards to SITE_URL (link_page/, tools/build_link_page.py).
SHARE_URL = "https://chobukiri.github.io/"
# The mini-game section with its menu and footer links (owner, 2026-12-08: hidden until there is a game).
MINI_GAME_SHOWN = False
STATUS_LINE = "Open to internships · from April 2027 · 12 weeks or longer"
AVAILABLE_FROM = "Apr 2027"
LENGTH = "12+ weeks"
CORE_LANGUAGES = ["C#", "C++", "Python", "Swift", "SQL"]
# "I specialize": a space that never breaks, so a line never ends on a lone "I" (laptops, 2026-12-03).
ABOUT = (
    "Final-year Digital Media Technology student at Xiamen University Malaysia, focused on game "
    "development and interactive media. I build immersive experiences in Unity and Unreal Engine, "
    "from interactive 3D environments to AR mobile apps. Curious how something was built? "
    "Ask my Digital Twin (bottom right) about any project."
)

PROJECTS = [
    {
        "name": "AR Automotive Customizer (iOS)",  # a space that never breaks: "(iOS)" stays beside "Customizer"
        "media": "ar-automotive",  # its folder in assets/projects
        "domain": "AR & Spatial",
        "stack": "Swift, SwiftUI, ARKit, RealityKit, Blender USDZ",
        "summary": (
            "Interactive car customization app with real-time part swaps, live budget calculation "
            "and technical glossaries."
        ),
        "repo": "https://github.com/chobukiri/AR-iOS-Automotive-Application",
    },
    {
        "name": "Escape From Mutation",  # the owner's name for it; the repository is still called FPS-Mutation
        "media": "fps-mutation",
        "domain": "Game Dev",  # not a VR game (2026-12-09)
        "stack": "Unreal Engine 5, Blueprints",
        "summary": (
            "Single-player third-person shooter lab escape game."
        ),
        "repo": "https://github.com/chobukiri/FPS-Mutation",
    },
    {
        "name": "Expenses Tracker Mobile App",
        "media": "expenses-tracker",
        "domain": "Mobile & Full-Stack",
        "stack": "Flutter, Dart, SQLite (sqflite), flutter_map / OpenStreetMap",
        "summary": (
            "Cross-platform expense tracker with local SQLite storage, month and category filters, "
            "OpenStreetMap location picking and sound cues."
        ),
        "repo": "https://github.com/chobukiri/Expenses-Tracker-",
    },
    {
        "name": "Digital Twin Bot",
        "media": "digital-twin-bot",
        "domain": "Web & AI",  # like its Showreel folder (2026-12-09)
        "stack": "Python, Streamlit, Discord.py, Supabase",
        "summary": (
            "Portfolio assistant that answers visitors from approved notes, run from a Discord console "
            "and backed by Supabase."
        ),
        "repo": "https://github.com/chobukiri/Digital-Twin-Bot",
    },
    {
        "name": "Unity VR Racing Simulation",
        "media": "vr-racing",
        "domain": "Game Dev & VR",
        "stack": "Unity, C#",
        # optional row "Supported controls" (owner, 2026-12-07); only projects that list them show it
        "controls": "Keyboard, Meta Quest Controllers, Logitech G29 Steering Wheel",
        "summary": (
            "Driving simulation with a real steering wheel and pedals, vehicle handling "
            "and responsive camera feedback."
        ),
        "repo": "https://github.com/chobukiri/VR-Racing-Simulation",
    },
    {
        "name": "Mine Universe (2D Animation)",
        "media": "mine-universe",
        "domain": "Animation & Video",
        "stack": "Adobe Animate, Adobe After Effects, Procreate",
        "summary": (
            "2D animation with a music video theme."
        ),
        "repo": None,
    },
    {
        "name": "AI Job Market Dashboard (Tableau)",
        "media": "tableau-ai-jobs",
        "domain": "Data & Analytics",
        "stack": "Tableau, CSV dataset",
        "summary": (
            "Interactive dashboard of 15,000 AI job postings: hiring hotspots, top roles, salaries, "
            "remote work, education and industry demand."
        ),
        "repo": None,
    },
    {
        "name": "The Forest Promise (AR Storybook)",
        "media": "forest-promise",
        "domain": "AR & Spatial",
        "stack": "Unity, AR",
        "summary": (
            "AR storybook by a team of three. Scan a card to play the story, then pick a mini-game "
            "or the next page."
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
    ("game", "For game studios", "Game development", "Unity, Unreal Engine 5, multiplayer and my games."),
    ("arvr", "For AR / VR teams", "AR / VR development", "ARKit, RealityKit, Vuforia, Meta Quest and my immersive projects."),
    ("general", "For any company", "General", "Education, projects and skills, classic layout."),
]
# Shown under the resume cards and under the chat's resume buttons.
CV_SAFE_NOTE = "Safe to download: just a PDF file."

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
