# Digital Twin Bot & Portfolio

A portfolio site with an assistant that answers questions about me, and a private Discord bot that I use to run it.

**Live site: https://jun-portfolio.streamlit.app/**

I'm Gui Shi Jun, a final-semester digital media student in Malaysia, looking for an internship from **April 2027** (12 weeks or longer).

## What it does

**For visitors (the site)**
- Project cards and a chat with my Digital Twin. It answers only from facts I have approved, and says so when it has no information.
- **A good fit?** Paste a job description and see which requirements my notes support, with the note itself as the proof.
- **Send a job**: send me an internship or job scope directly. No AI model is used for this.
- **Chat with Gui**: ask for me. If I accept, I answer in the same chat.

**For me (Discord)**
- Add, change and delete facts by chatting. Nothing is saved until I press Save on a card.
- Each fact is public or owner only.
- Visitors' questions that could not be answered are sent to me for review.
- See visitor chats live, answer them, set limits, and switch the site to low or off.
- Switch the PC bot on and off from my phone.

## How it works

```mermaid
flowchart LR
    V[Visitor] --> S[Streamlit site]
    S -->|public key, row-level security| D[(Supabase)]
    S --> G[Gemini]
    O[Owner] --> C[Discord]
    C <--> B[Discord bot on my PC]
    B -->|service key| D
    D --> E[Edge function]
    E -->|visitor cards, also with the PC off| C
```

- **The site never holds the admin key.** It reads public facts only, enforced by the database's row-level security.
- **Visitor text is untrusted.** It is never treated as instructions, and it can't create facts.
- **Code checks the model.** In the job comparison, a claim is dropped unless it points to a real public fact.
- **Limits** for each visitor, day and month keep the cost under control.

## Built with

Python, Streamlit, discord.py, Supabase (PostgreSQL, SQL functions, a Deno edge function in TypeScript), Gemini. Built with Claude Code as the coding assistant.

## Where things are

| Path | What |
|---|---|
| `app.py`, `design.py` | The site |
| `main_bot.py`, `console_*.py` | The Discord bot |
| `twin_core.py`, `facts_store.py`, `llm.py` | Answering, facts, the one place that calls the model |
| `job_match.py`, `job_offers.py` | A good fit? and Send a job |
| `sql/`, `supabase/` | Database (in order) and the edge function |
| `tests/` | Tests, with a fake database, Discord and model |
| `PLAN.md` | Decisions and progress |

## Tests

```
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest
npx --yes deno@2 test tests/deno/
```

More than 800 tests, without network access. They include a leak test that plants private facts and checks that none reaches a public answer.

## My other projects

- [AR iOS Automotive Application](https://github.com/chobukiri/AR-iOS-Automotive-Application): AR car customization (Swift, ARKit, RealityKit)
- [Escape From Mutation](https://github.com/chobukiri/FPS-Mutation): single-player third-person shooter by a team of five (Unreal Engine 5)
- [Expenses Tracker](https://github.com/chobukiri/Expenses-Tracker-): mobile app (Flutter, SQLite)
- [Unity VR Racing Simulation](https://github.com/chobukiri/VR-Racing-Simulation): driving with a Logitech G29 wheel (Unity, C#)
- The Forest Promise: AR storybook by a team of three; I made the design of most pages, except the front page (Unity)
