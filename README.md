# Rush for Berlin: Co-op Campaign

![Rush for the Bomb co-op gameplay](media/coop-showcase.gif)

Play the **Rush for Berlin Gold** single-player campaigns together with friends: 2, 3 or 4 players, through the game's own **Cooperative** multiplayer mode.

Includes all 25 base-game missions (German, Soviet, Western Allies, French) plus the 12 **Rush for the Bomb** add-on missions: 108 co-op maps in total.

No game files are included. The installer builds the co-op maps from your own copy of the game.

## Requirements
- Rush for Berlin Gold Edition (Steam).
- [Python 3.8 or newer](https://www.python.org/downloads/). During setup, tick **"Add python.exe to PATH"**. No extra packages are needed.
- **Every player** installs the mod.

## Install
1. Download the latest release zip from the [Releases](../../releases) page.
2. Unzip it **into your game folder**, e.g. `...\steamapps\common\Rush for Berlin Gold Edition\rfb-coop\`.
   - To find it: Steam > right-click the game > Manage > Browse local files.
3. Double-click **`install.bat`**. It takes about a minute.

The maps go into `multimaps\Cooperative\` as `(2) Coop <mission>.map`, `(3) Coop …` and `(4) Coop …`.

If you unzipped it somewhere else, run it with the game path instead:
```powershell
.\install.bat "D:\SteamLibrary\steamapps\common\Rush for Berlin Gold Edition"
```

## Play
1. The host opens **Multiplayer**, creates a game (LAN, Direct IP or online), sets game type **Cooperative**, and picks a `(N) Coop …` map. N is the number of players.
2. The other players join. Each player picks a **different color**.
3. Start. All players are on the same team and share the mission's objectives.

### Starting army (instead of the single-player unit picker)
In single player you pick units from your core army before each mission. Multiplayer has no such screen. Instead, the host sets **Your starting army's size** in the lobby, and every player gets that army at the start, on top of the mission's own units:

| Lobby setting | Each player gets |
|---|---|
| **Low** | the single-player army split between the players (about single-player strength in total) |
| **Average** | the full single-player army |
| **High** | the full army plus extra units |

The units come from that mission's own single-player picker: same unit types, same slot counts.

### Difficulty
Multiplayer uses the difficulty **last picked in Single Player > Campaign** during that session. If nobody opened that menu, it's **Easy**. Multiplayer doesn't sync it, so **every player must pick the same one**, or the game will go out of sync.

1. Each player: start the game, open **Single Player > Campaign**, choose **Easy / Medium / Hard**, go back.
2. Then go to Multiplayer.

A few seconds into each mission, a message shows **"Difficulty on this PC: …"**. Compare it with your friends. Difficulty changes everything the campaign changes: enemy veterancy, damage, extra enemy spawns and trigger branches.

**Giving units to a teammate:** select your units, press **Transfer unit**, then left-click one of your teammate's units. The selected units go to that player. The mode switches off after one transfer.

## What changes compared with the campaign
- Your starting forces and the mission's reinforcements are shared out between the players.
- Triggers that react to "the player" (reaching a location, owning a unit, and so on) react to any of the human players.
- Mid-mission video cutscenes are skipped: video playback is local and could stall or desync a multiplayer game. Voice-overs play for everyone.
- Enemy strength is **not** scaled up for extra players.

## Known limitations
- `western_03` is 2-player only, and `add_ge_06` supports at most 3 players. These missions already use every player slot.
- The 2-player versions have been played (lobby, missions, unit transfer). The 3- and 4-player versions are built the same way and pass the same automated checks, but haven't been played through yet. Bug reports are welcome.
- No saving in multiplayer, and no campaign army carried over between missions. The starting army stands in for it.

## Uninstall
Double-click **`uninstall.bat`**. It removes only the `(N) Coop …` files (`.map`, `.ini`, `.army`, `.txt`). The game's own co-op maps aren't touched.

## How it works
The converter reads the campaign maps straight from the game's `.pak` archives and rewrites them for Cooperative play:
- moves the campaign enemy to a free player slot
- adds human player slots and start locations
- duplicates player-specific trigger conditions and actions
- writes the lobby info file
- writes a starting army file from the mission's single-player picker data, and a difficulty banner

The game exe isn't modified.

Developer notes and command-line options: [tools/README.md](tools/README.md). File formats and netcode analysis: [docs/TECHNICAL.md](docs/TECHNICAL.md).

## Disclaimer
This is a fan project, not affiliated with or endorsed by Stormregion, Deep Silver or any rights holder. Rush for Berlin and its assets belong to their respective owners. This repository contains only original code and documentation.

## License
MIT. See [LICENSE](LICENSE).
