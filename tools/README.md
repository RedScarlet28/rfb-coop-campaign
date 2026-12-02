# RfB co-op campaign tools

Developer notes. Players only need `install.bat` in the folder above.

Python 3.8+, no extra packages. Run from this folder. The game folder is found automatically (the first parent folder that holds `system.pak`); pass `--game "<path>"` to override.

| File | Purpose |
|---|---|
| `coopify.py` | Converts campaign missions into Cooperative MP maps |
| `verify_coop.py` | Independent check that a conversion changed only what it should |
| `pak.py` | Reads `.pak` archives |
| `mapf.py` | Splits and joins `.map` files; parses `PRPM` properties and player slot tables |
| `loc2.py` | Parses and rebuilds the `LOC2` named-locations chunk |
| `coop_extras.py` | Starting army file (the multiplayer stand-in for the single-player unit picker) and the difficulty banner |
| `triggers.py` | Parses and rebuilds the `TRI3` trigger chunk (layout taken from `Editor_gold.exe`) |
| `trigger_types.json` | Action and condition type IDs mapped to names (from the editor's registries) |

## Quick start

```powershell
python coopify.py --list
```

```powershell
python coopify.py ger_1 russian_07
```

```powershell
python coopify.py --all --addon -n 2 --install
```

```powershell
python verify_coop.py
```

- `--list` shows the campaign maps inside the paks.
- With mission names, `coopify.py` writes to `..\out\multimaps\Cooperative\`.
- `--all` adds the 25 base missions, `--addon` the 12 Rush for the Bomb missions. `--install` writes straight into `<game>\multimaps\Cooperative\` (and skips `..\out` unless `-o` is given).
- `verify_coop.py [--addon] [-n N]` re-checks every conversion, including the army file and banner; it should end with `errors: 0`.

Add-on maps: `python coopify.py "system-rftb.pak:maps/german/add_ge_01.map"`

### Options
- `-n 2|3|4`: number of human players. Default 2. `western_03` has no free slot for 3 or more players, `add_ge_06` none for 4.
- `--spawns alternate|duplicate|keep`: what happens to trigger-spawned reinforcements and external help meant for player 1.
  - `alternate` (default): deal them round-robin to the humans.
  - `duplicate`: give a copy to every human. Harder balance, more units.
  - `keep`: leave them all with player 1.
- `--no-split`: don't share player 1's starting units.
- `--no-extras`: no starting army and no difficulty banner (maps as in v1.0).
- `--keep-movies`: leave mid-mission AVI cutscenes enabled. They're disabled by default because video playback is local and may stall or desync.
- `--no-sync-narration`: don't convert `Play_Narration` to `Play_Syncronised_Narration`.

## What a conversion changes

1. **Slots.** Humans get slots 0…N‑1. The campaign enemy in slot 1 (and anyone else in slots 1…N‑1) moves to a free slot (usually 9 or 10). Every reference moves with it:
   - slot tables `PLY3`, `PLY4`, `PLY5`, `PLY7`
   - unit owners (the `Player` property in `ENTS`)
   - trigger selectors: *Player n*, *Allies of n*, *Foes of n*
2. **New human slots** copy slot 0's nation and team, the same way the shipped co-op maps are set up.
3. **Starting units** owned by player 1 are dealt round-robin to all humans.
4. **Triggers:**
   - Every enabled condition that tests *Player 1* gets OR'd copies for the other humans. Condition header bit 2 means "OR with previous"; the campaign data uses it this way, e.g. "Medium OR Hard".
   - Resource actions for player 1 are duplicated for each human.
   - Objectives, win/lose flags and messages already target **Team 1**, so both humans get them without changes.
5. **Start locations.** Adds `Start 2`…`Start N` as copies of `Start 1`. The MP lobby offers one player color per `Start n` location (matched case-insensitively), so without them only one color is allowed ("Use a color that can be found on the map").
6. **Lobby info.** Writes `(N) Coop <mission>.ini` next to the map (`[Default]` / `Multi map info = …`, built from the mission's objectives). Without it the lobby shows "Info not found!".
7. **Starting army.** Writes `(N) Coop <mission>.army` and points the map's army reference (chunk `YMRA`, empty in campaign maps) at it. Multiplayer maps hand every player the units their army file lists, and the lobby's *Your starting army's size* setting picks how many. The file is built from the mission's single-player picker data in `PRPM` `MapUnits`: `GreenSlot*` / `RedSlot*` counts and the `ReinforceCoreUnits` roster. If the roster has no unit of a kind the mission allows, the nearest earlier mission of the same campaign fills in. Per player:
   - **Low** (`[SMALL]`): the single-player army split between the human players, about single-player strength in total.
   - **Average** (adds `[AVERAGE]`): the full single-player army for every player.
   - **High** (adds `[LARGE]`): Average plus the red-slot units and one more share.

   Sections stack (exe 0x4d4120); keys are `GE_nn` / `US_nn` / `SU_nn`, by the player's nation, and all three get the same list. `MaxOfficers` is raised if the army brings more officers than the map allowed.
8. **Difficulty banner.** Multiplayer uses the difficulty last chosen in Single Player > Campaign during the session (global 0x952a28 is copied into the game state; it's 0 = Easy if that menu was never opened). It's never synced between PCs, and it drives `Difficulty_Is_*`, `Create_Unit` difficulty thresholds, unit veterancy (`GameDifficultyDependency`) and damage multipliers. Different settings mean a desync. Three triggers are appended that show "Difficulty on this PC: X" 8 s after the start, as a local message. For that, the map gets its own `(N) Coop <mission>.txt`: the mission's localization text plus three lines, and `LocalizationFile` points at it.
9. Everything else is byte-identical to the original mission.

## Test procedure (needs two PCs, or one PC plus a VM)
1. Both machines need the same `(2) Coop <mission>.map` in `multimaps\Cooperative\`. The host can also send it to the client.
2. In `game.ini`, set `[Debug] Debug Level = 1`. Also look for a `LogTriggers` option; the exe writes `Triggers.log` when it's on.
3. Host via LAN or Direct IP (UDP 5555 and 6500), choose game type **Cooperative**, and pick the map.
4. Watch for `Inconsistency in frame` (desync), stuck objectives, or the enemy acting like an ally.

## Hand-editing in the official editor
Stormregion's official mod kit editor (`Editor_gold.exe`, not included here) is unprotected and reads the game's `.pak` files directly. To use it:
- Copy it into the game root; `zlib1.dll`, `fmodex.dll` and `a.out` are already there.
- Run it from the game root.
- Open the converted map from `multimaps\Cooperative`.

"Test in game" won't work: it launches the StarForce-protected 2006 exe. Test through the Steam exe in MP instead.

## Status
- Tested in play: the Cooperative lobby lists the maps, colors and map info work, missions load and play through with two players, and unit transfer works.
- Not yet checked: the starting army and difficulty banner in a real game, the 3- and 4-player versions in a full game, and how the trigger OR precedence behaves in every mission (assumed A AND (B OR C), which is how the campaign data uses it).
- Balance: the enemy isn't scaled up for extra players.
