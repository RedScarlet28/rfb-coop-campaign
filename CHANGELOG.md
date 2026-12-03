# Changelog

## v1.1.1 (2026-12-03)
- **Average starting army on very small maps** (e.g. `ger_2`, a single unit): the Low share already used the whole single-player army, so Average came out empty. Average now gets that share again, so Low, Average and High are all different on every map.

## v1.1.0 (2026-12-02)
- **Starting army** in place of the single-player unit picker. Each map gets an army file built from the mission's picker data (slot counts and core roster). The lobby setting *Your starting army's size* chooses Low (single-player army split between players), Average (full army each) or High (more).
- **Difficulty banner**: a message a few seconds into each mission shows each PC's difficulty. Multiplayer uses the difficulty last chosen in Single Player > Campaign (Easy if never opened) and doesn't sync it, so all players must match.
- Lobby info text explains both.
- `uninstall.bat` also removes the new `.army` and `.txt` files. `coopify.py --no-extras` builds maps without them.

## v1.0.0 (2026-12-01)
First release.
- Co-op conversions of all 25 base-game campaign missions and the 12 Rush for the Bomb add-on missions, for 2, 3 and 4 players (108 maps).
- One-click `install.bat` / `uninstall.bat`. Maps are built from the player's own game files.
- Lobby support: one color and start marker per player, and mission info shown in the map list.
- Trigger conversion: player-specific conditions apply to all humans, shared resources, reinforcements dealt between players, cutscenes skipped, synchronised voice-overs.
