# Files for the portfolio page

Put files in these folders, then commit and push. The site shows them by itself. Empty folders show nothing.

| Folder | Project |
|---|---|
| `projects/ar-automotive/` | AR Automotive Customizer |
| `projects/fps-mutation/` | Escape From Mutation |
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
`...game...pdf` -> Game development, `...ARVR...pdf` -> AR / VR development, any other PDF -> General
(for example `gui-shi-jun-game.pdf`, `gui-shi-jun-ARVR.pdf`, `gui-shi-jun-general.pdf`; upper or lower case). Up to 5 MB each.
A card without its PDF says "Coming soon". The card titles and lines are `CV_KINDS` in `site_content.py`.

**Before adding the CV:** this repository is public. Take out your phone number, home address, IC number and anything
about referees.

## Showreel (the monitor after Projects)

The list is `static/showreel/items.json` (not in this folder: the website serves pictures from `static/`).
While the list is empty (`[]`), the section and its "Showreel" menu link are hidden. One entry per tile:

```json
[
  {"title": "AR Automotive Customizer: walkthrough", "folder": "AR, VR", "label": "AR",
   "youtube": "https://youtu.be/XXXXXXXXXXX", "length": "2:35"},
  {"title": "Sports car model (Maya)", "folder": "3D Models", "pictures": "sports-car"}
]
```

- **folder** (the folder bar): `AR, VR`, `3D Games & Environment`, `Animation`, `3D Models`, `Website Design` or `App Design`.
- **label** (under the title, optional): for example `AR`, `VR`, `3D Games` (gameplay), `Environment` (a map only). No label: the folder's name.
- **A video:** `youtube` = the video's YouTube link (unlisted is fine; no Drive links), `length` optional (`2:35`). The tile uses YouTube's own thumbnail.
- **Pictures:** `pictures` = a folder name in `static/showreel/` (small letters, digits, `-`), for example `static/showreel/sports-car/`
  with `01-front.jpg`, `02-side.jpg`... (`.png`, `.jpg`, `.webp`, `.gif`, up to 3 MB, 12 at most). The name sets the order and
  the angle's name ("Front"); the first one is the tile's picture.
- Check the list with `python showreel.py`: it says how many tiles show and why an entry is left out.
