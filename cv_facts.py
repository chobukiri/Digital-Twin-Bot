"""Facts from the owner's three CVs (assets/cv), proposed as the usual cards with `!cv`.

The sentences are written by hand from the website versions of the CVs (no model call), one standalone
fact each, in the bot's third person. Nothing here saves a fact: `!cv` posts the next few as cards in
#twin-review and the owner presses Save (public or owner only), Edit or Cancel on each.

Rules (PLAN.md "Resumes into the bot"):
- At most PER_ROUND cards open at once; `!cv` again posts the next ones.
- A fact already decided (saved, cancelled) is never asked again; one that expired undecided may come back.
- A fact the bot already knows (all its words are in an active fact) is skipped.
- `target` = the existing fact a card updates. If that fact is gone, the 60% overlap rule decides.
- Escape From Mutation: Blueprints only, never C++ (owner, 2026-12-02); a five-member team.
- The AR car app: Gui modelled only the swappable car parts in Blender, not the car models (owner, 2026-12-03).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import facts_store
import proposals_store
import twin_write
import vocab

PER_ROUND = 5


@dataclass(frozen=True)
class CvFact:
    key: str                # stable name: a decided card is never asked again
    cvs: tuple[str, ...]    # which CVs say it (keys of twin_write.CV_NAMES)
    topic: str
    text: str
    target: int | None = None  # the fact this one updates


CV_FACTS: tuple[CvFact, ...] = (
    # education
    CvFact("degree", ("game", "arvr", "general"), "education",
           "Gui studies for a Bachelor of Engineering in Digital Media Technology (Hons) at Xiamen University "
           "Malaysia in Sepang, from 2023, and is expected to graduate in 2027.", target=5),
    CvFact("school", ("game", "arvr", "general"), "education",
           "Before university, Gui studied Business at SMK Tsun Jin secondary school in Kuala Lumpur from 2017 to 2022."),
    # work
    CvFact("finance-intern", ("game", "arvr", "general"), "experience",
           "Gui was a part-time finance intern at Gadang Works Sdn Bhd in Seri Kembangan from August to September 2026 "
           "(a one-month placement), handling document filing, stock control and data entry."),
    CvFact("finance-intern-more", ("general",), "experience",
           "At Gadang Works, Gui also kept vendor summaries and helped the finance team with daily invoice reconciliation."),
    CvFact("tutor", ("game", "arvr", "general"), "experience",
           "From September 2025 to April 2026, Gui was a part-time home tutor in Sepang, teaching a middle school "
           "student Python, 3D modelling in Tinkercad and IGCSE English."),
    # projects
    CvFact("vr-driving", ("arvr",), "projects",
           "Gui built an immersive first-person VR driving simulation in Unity (C#) for the Meta Quest 2: at first it was "
           "driven entirely with the Quest controllers, then Gui reworked the controls for a Logitech G29 steering wheel "
           "and pedals; its code is on Gui's GitHub as VR-Racing-Simulation.", target=19),
    CvFact("dmt-showcase", ("arvr",), "experience",
           "Gui exhibited the VR driving simulation at the DMT Showcase 2025, running live demos and guiding visitors "
           "through hands-on trials with the Meta Quest 2 and the steering wheel."),
    CvFact("tropical-flame-rush", ("game",), "projects",
           "Tropical Flame Rush is a fast-paced 3D multiplayer FPS that Gui developed in Unity with C# and Photon PUN, "
           "with Red/Blue team selection, scoring and win conditions, and weapon loadout menus."),
    CvFact("ar-card", ("game", "arvr"), "projects",
           "Interactive AR Card & Spatial Environment is Gui's Unity, Vuforia and C# project: a two-card AR layout with "
           "Animal Crossing-style mechanics, where Gui programmed custom character controllers and the camera tracking "
           "(X/Z movement and Y-axis elevation)."),
    CvFact("efm-part", ("game", "arvr"), "projects",
           "In Escape From Mutation, Gui took part in programming some of the core gameplay with Blueprints, including "
           "the gun mechanics, boss encounters and keycard puzzles, and helped design the levels."),
    CvFact("efm-part-more", ("arvr",), "projects",
           "For Escape From Mutation, Gui also built button-triggered moving platforms and pause/resume sequences, "
           "set up Enhanced Input for player movement, and added randomized footstep sounds with Animation Notifies."),
    CvFact("ar-app-testing", ("arvr", "general"), "projects",
           "Gui evaluated the AR automotive app in user testing with the Technology Acceptance Model (TAM); its "
           "interactive displays explain technical details of car parts."),
    CvFact("ar-app-blender", ("arvr",), "projects",
           "For the AR automotive app, Gui modelled the custom car parts that can be swapped in Blender and merged "
           "them onto existing car models; Gui did not build the car models themselves."),
    # skills
    CvFact("frameworks", ("game", "arvr"), "skills",
           "Gui's frameworks and SDKs include ARKit, RealityKit, AR Foundation, Vuforia, Photon PUN, Flutter, "
           "Streamlit, and Supabase.", target=10),
    CvFact("media-tools", ("general",), "skills",
           "Gui uses Canva, CapCut, Figma, Adobe Premiere Pro, Adobe After Effects, Adobe Animate and Adobe Audition "
           "for design and media production.", target=60),
    CvFact("other-tools", ("game", "arvr", "general"), "skills",
           "Gui also uses GitHub and Tableau, and AI tools such as Claude and Gemini; Gui's strengths include design "
           "thinking, UI/UX design and collaborative problem-solving."),
    CvFact("languages", ("game", "general"), "skills",  # "languages" already points to skills
           "Gui speaks English and Chinese at a native level and Bahasa Malaysia at an intermediate level."),
    CvFact("based", ("game", "arvr", "general"), "personal",
           "Gui is based in Kuala Lumpur, Malaysia.", target=2),
    CvFact("career-goal", ("game",), "availability",
           "Gui's career goal is an internship in the digital entertainment industry, learning from experienced "
           "professionals and helping to build engaging interactive experiences."),
    # extracurricular
    CvFact("cheer-secretary", ("game", "arvr", "general"), "experience",
           "Gui is the 2025/2026 secretary of the Xiamen University Malaysia Cheerleading Club, keeping the meeting "
           "minutes and attendance and writing formal letters to university departments."),
    CvFact("cheer-member", ("general",), "experience",
           "As a cheerleading club member for three years, Gui represented the university team in external "
           "competitions and performed at campus events."),
    CvFact("events", ("game", "general"), "experience",
           "Gui has helped run campus events such as orientation and the annual sports event as a committee member "
           "and student helper, from planning and venue setup to the day itself."),
)
BY_KEY = {f.key: f for f in CV_FACTS}


def _cv_rows() -> list[dict[str, Any]]:
    """Earlier CV cards (any status), newest first."""
    rows = (proposals_store._client().table("proposals").select("*").eq("kind", "fact")
            .order("id", desc=True).limit(1000).execute().data or [])
    return [r for r in rows if (r.get("payload") or {}).get("cv")]


def _waiting(row: dict[str, Any]) -> bool:
    return row["status"] == "pending" and not proposals_store.is_expired(row)


def _decided(row: dict[str, Any]) -> bool:
    """Saved, cancelled or still open: not asked again. Expired undecided: may come back."""
    return row["status"] not in ("expired",) and not (row["status"] == "pending" and proposals_store.is_expired(row))


def _known(text: str, active: list[dict[str, Any]]) -> bool:
    words = vocab.meaningful_words(text)
    return any(words <= vocab.meaningful_words(f["text"]) for f in active)


def payload_for(item: CvFact, active: list[dict[str, Any]]) -> dict[str, Any]:
    target = next((f for f in active if f["id"] == item.target), None) if item.target else None
    if target is not None:
        base = {"action": "update", "text": item.text, "topic": item.topic, "auto": True, **twin_write._snapshot(target)}
    else:
        base = twin_write.add_or_update(item.text, item.topic, active)
    return {**base, "cv": {"key": item.key, "from": list(item.cvs)}}


def next_cards() -> tuple[list[dict[str, Any]], int, int]:
    """(payloads to post now, CV cards still open, CV facts left after these)."""
    rows = _cv_rows()
    waiting = sum(map(_waiting, rows))
    done = {r["payload"]["cv"].get("key") for r in rows if _decided(r)}
    active = facts_store.list_facts(status="active")
    todo = [f for f in CV_FACTS if f.key not in done and not _known(f.text, active)]
    room = max(0, PER_ROUND - waiting)
    return [payload_for(f, active) for f in todo[:room]], waiting, max(0, len(todo) - room)
