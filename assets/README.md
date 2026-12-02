# Files for the portfolio page

Put files in these folders, then commit and push. The site shows them by itself. Empty folders show nothing.

| Folder | Project |
|---|---|
| `projects/ar-automotive/` | AR Automotive Customizer |
| `projects/fps-mutation/` | Escape From Mutation (FPS-Mutation) |
| `projects/expenses-tracker/` | Expenses Tracker |
| `projects/digital-twin-bot/` | Digital Twin Bot |
| `projects/vr-racing/` | Unity VR Racing Simulation |
| `projects/forest-promise/` | The Forest Promise (AR storybook) |
| `cv/` | Your CVs: up to three PDFs (see below) |

In a project folder:

- **Pictures:** `.png`, `.jpg`, `.webp` or `.gif`, up to 3 MB each, 8 at most. Wide pictures (16:9) look best.
  The name sets the order and the caption: `01-boss-fight.png` shows first, as "Boss fight". The first one is the cover.
- **Short clips:** `.mp4` or `.webm`, up to 12 MB each.
- **`my_part.txt`:** what YOU did, in your own words, up to 600 characters. It shows as "My part" on the card.
  Also tell it to the bot in #twin-console and save it as public, so the bot says the same.
- **`video.txt`:** one link (https://...) to a longer video, for example on YouTube.

**CVs:** the Resume section has three cards side by side. The file name picks the card:
`...game...pdf` -> Game development, `...software...pdf` -> Software development, any other PDF -> General
(for example `gui-shi-jun-game.pdf`, `gui-shi-jun-software.pdf`, `gui-shi-jun-general.pdf`). Up to 5 MB each.
A card without its PDF says "Coming soon". The card titles and lines are `CV_KINDS` in `site_content.py`.

**Before adding the CV:** this repository is public. Take out your phone number, home address, IC number and anything
about referees.
