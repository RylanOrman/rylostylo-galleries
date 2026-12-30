# rylostylo-galleries

The album list behind the gallery pages on rylostylo.com.

- `albums.json`: what the website shows. Written by the sync, don't edit by hand.
- `extras.json`: hand-edited. `coming_soon` adds cat placeholder cards (removed once an album with the same title is on Pixieset). `crop` shifts a cover inside its card: `left`, `right`, a percent (50% is centered), or `"x% y% zoom"`. Without one, the focal point set in Pixieset is used. E.g. `{"chsflagfootball121026": "left"}`.
- `extras.json` also has `style`: `--title` and `--btn` are the desktop text sizes, as a percent of card width.
- `blocks/`: the code pasted into Squarespace once, one file per page.
- `sync.py`: reads the public Pixieset folder and rewrites `albums.json`.

Runs at 9:05am and 9:05pm Pacific. To run it now: Actions > Sync galleries > Run workflow.
