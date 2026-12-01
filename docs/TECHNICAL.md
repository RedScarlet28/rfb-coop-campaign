# Rush for Berlin Gold: co-op campaign feasibility analysis

Based on static analysis of the installed Steam Gold Edition (v1.23 plus the Rush for the Bomb add-on).
Nothing here was tested in-game. Items marked **(verify)** need a live test.

## TL;DR

- **Netcode:** deterministic lockstep with a host relay. Only player commands go over the wire. AI, triggers and the RNG run identically on every machine. That's the ideal architecture for co-op.
- **Co-op already exists:** the base game ships a *Cooperative* MP mode (players vs. scripted AI) with 4 maps. These use the **same map format, property schema and trigger system** as the campaign missions.
- **So converting campaign missions is mostly data work, not engine work.** The jobs are remapping player slots, adding a second human start, and reworking triggers that assume "player 0 is the human". Cutscenes and narration need attention too.
- **Avoid engine/code mods.** The exe is SteamStub-encrypted and wraps a second ~9 MB encrypted payload (`RfB.dll`, `VMCALL`). Staying data-only sidesteps all of that.
- **Online:** GameSpy is dead, so play over LAN or Direct IP (UDP 5555 and 6500), or through a virtual LAN tool (ZeroTier, Tailscale, Radmin).
- **Difficulty:** moderate. Budget about 1–2 weeks for the first mission (learning the editor and pipeline), then roughly 2–5 days per mission depending on trigger complexity. There are 27 base campaign missions plus 12 in the add-on.

---

## 1. Netcode

Evidence: strings in `RushForBerlin.exe` `.rdata` (code is encrypted, data is not).

| Aspect | Finding | Evidence |
|---|---|---|
| Model | **Lockstep, frame-based.** Clients send per-frame command data; the simulation runs locally on all machines | `SMulti::SendFrameData`, `#SENT Frame: %d`, `ServerFrame`, `WillMoveInThisServerFrame` |
| Topology | Host acts as "server" or relay; clients connect to it (star, not mesh) | `Network::CreateServer()`, `Server ACCEPTED the connection … got id %d` |
| Desync detection | Per-frame CRC of game state plus a shared random seed | `Frame %d started with server CRC: 0x%08X, RandomSeed: 0x%08X`, `Inconsistency in frame %d with player %d.` |
| Transport | Raw UDP (WS2_32 `sendto` / `recvfrom`) with its own "guaranteed message" layer (sequence numbers, resend) | `SNetwork: Got guaranteed message %d`, `Resend %d (hianyzik)` (Hungarian for "missing") |
| Loss recovery | Clients request missing frames | `SendMeThisPacketAgain: Player %d, send me this frame: %d again` |
| Host drop | **Host migration** is implemented | `SMulti::StartHostMigration…`, `MSG_SERVERLOGOUT Start host migration!` |
| Map transfer | Host can send the map to clients (zlib) | `SMulti::SendMap`, `MSG_SENDMAPFORME`, `SMulti::CompressFile` |
| Mods in MP | Clients must match the host's mod settings | `Please use the host's mod settings`, `\mods\*.*`, `SSelectModDialog` |
| Armies | Players upload their army file to the host | `UPLOADTYPE_ARMY`, `Profiles/<name>/Armies` |
| Replays | Command recording and playback (a by-product of lockstep) | `-packetrec`, `-packetplay`, `StartPacketRecording` |
| Lobby | GameSpy (offline since 2014), LAN, Direct IP | `SGameSpy::*`, `DirectIP.cpp`, `Lan.cpp` |
| Ports | UDP 5555 and 6500 (host must forward) | `RfB_patchnotes.txt` |
| CLI | `+host`, `+connect`, `-client`, `-server`, `-maxplayers`, `-name`, `-password`, `-mission`, `-windowed`, `-skipframes` | exe strings |

**What this means for co-op:** you never write sync code. If a map's logic is deterministic, it stays in sync. The risks are *local-only* inputs leaking into the simulation: UI state, video playback timing, per-client settings. The engine already knows about this: the trigger set has `Play_Syncronised_Narration` next to `Play_Narration`, `Show_Local_*` messages, and units carry both `SyncedSelection` and `ClientSelection`.

Engine lineage: GameSpy stats URL is `gamestats.gamespy.com/cnpanzers2`, so this is the Codename: Panzers Phase Two engine (Stormregion).

## 2. File formats (decoded)

### `.pak` archives
- Header: `53 72 1A 1C 0D 0A 87 0A` + `PACK` (base game) or `RFTB` + 4 extra bytes (add-on), then `u32 dirSize`.
- **Obfuscation:** every byte of the directory and the file data is stored `+0x42` (mod 256). Subtract 0x42 to decode.
- Directory entry: `u8 prefixLen, u8 nameLen, name, u32 offset, u32 size, u8 flag, u32 link`.
  - Names are prefix-compressed as a trie: an entry shares `prefixLen` chars with its parent, and `link` points to the next sibling, which shares the parent's prefix.
  - Folders have size 0.
- Files are stored uncompressed (no zlib on pak entries).
- Load order (exe): `system, cutscenes, main2, main, main-patch, *-rftb, <lang>, <lang>-patch, hotfix.pak`, then loose files via `game.ini [Paths] Search=` and `\mods\<name>\`.
- Tool: `tools/pak.py` (`load()` lists entries, `read()` returns decoded bytes).

### `.map` files (`system.pak` / `system-rftb.pak`)
Header `Sr\x1A\x1B\r\n\x87\n` + `MAPF` + u32 + `v201`, then chunks `[4CC][u32 size][data]`:

| Chunk | Meaning |
|---|---|
| `PRPM` | Map properties: objectives, core units, localization file, music, MP settings, `MaxOfficers` (typed key/value tree, fully parsed by `tools/mapf.py`) |
| `PLY3` / `PLY4` / `PLY5` | Player slot table, 12 slots (versioned copies) |
| `TERR` | Terrain (bulk of the file) |
| `ENTS` | Entities: units, buildings, doodads, decals. Units carry typed properties including **`Player` (owner slot)**, `ScriptID`, `AIGroup`, `CoreUnit`, `GameDifficultyDependency` |
| `TRI3` | **Triggers** (v2 header, u32 count, then records). Packed binary, not fully decoded |
| `TVR2` | Trigger variables (named ints/flags) |
| `LOC2`, `PATH`, `RVR3`, `ROD7`, `RDJ3` | Locations, paths, rivers, roads |
| `CAM ` | Camera data (trailing) |

**Campaign, co-op, skirmish and RISK maps all have exactly the same chunk layout and property schema.**

### Player slot table (`PLY3`, 12 rows × 9 ints)
- `col1` = **nation**. Confirmed: every German campaign map has slot 0 = 0, Western = 1, Soviet = 2, French = 3.
- `col2` looks like **team** (0, 1, or 2 = none).
- `col3` is unknown.
- **Co-op convention:** humans occupy **slots 0…N‑1 on team 0**; AI enemies sit in high slots (8–10).
  - Heartbreak Pass (6p): slots 0–5 all team 0.
  - Rheingold (2p): slots 0–1 human, enemy in slot 10.
- **Campaign convention:** human = slot 0, **enemy = slot 1**, allies or extras in slots 2–9, slot 11 = neutral/buildings.

Example owner histogram from `ENTS`:
- `ger_2`: slot0 = 5 units, slot1 = 27, slot2 = 59, slot11 = 337
- `(2) Rheingold`: slot0 = 6, slot1 = 1, slot10 = 143, slot11 = 53

## 3. Trigger system

Vocabulary extracted from the exe:

**Actions:** `Create_Unit`, `Move_Units*`, `Attack_Move_Units*`, `Remove_Units`, `Teleport_Units*`, `Set_Variable(_Rnd)`, `Focus_Camera_On_*`, `Follow_Unit_With_Camera`, `Add_Bonus_Resource`, `Set_Weather`, `Level_Up`, `Set_Core_Units`, `Call_External_Help`, `Modify_Unit`, `Show_Hide_Units`, `Set_AIBase`, `Show_Objective`, `Set_Objective_Status`, `Show_Local_Hint_Message`, `Show_Local_Fading_Message`, `Skill_*`, `Counter_Text`, `Produce_InFactory`, `Set_Mission_End/Win/Lose_Flag`, `Board/Unload/Store_Units`, `Play_Movie`, `Play_Narration`, **`Play_Syncronised_Narration`**, `Map_Music`, `Show_Team_Scores_*`, …

**Conditions:** `Compare_Variable_*`, `Count_Units`, `Find_Units_*`, `Owner_Of_TriggeringUnit`, `Nation_Of_TriggeringUnit`, `Location_Of_TriggeringUnit`, `Difficulty_Is_Easy/Medium/Hard`, `Narration_Has_Ended`, **`Unit_Is_Selected`**, `Enemy_Spotted`, …

The co-op maps use the same actions as the campaign, including random rolls (`Set_Variable_Rnd`, "Spawn Sherman (RND = 1-100)"). So trigger RNG is already lockstep-safe.

### Co-op risk per trigger feature

| Feature | Risk | Fix |
|---|---|---|
| Conditions on a fixed player ("Player 1 Opens Simple Door 2", `Owner_Of_TriggeringUnit = 0`) | **High.** Logic ignores the second human | Duplicate the trigger per human slot, or switch to team/nation conditions |
| Enemy in slot 1 | **High.** Collides with the second human slot | Move slot 1 to a free high slot in `PLY*`, `ENTS` (`Player` property) and all trigger params |
| `Play_Movie` (AVI cutscenes mid-mission; 2–5 per mission) | Medium. Local video playback in a lockstep game may stall or desync **(verify)** | Remove, or replace with in-engine camera and text |
| `Play_Narration` | Medium | Swap to `Play_Syncronised_Narration` |
| `Unit_Is_Selected` / `Unit_Is_Not_Selected` | Medium. Depends on whether it reads the synced or local selection **(verify)** | Replace with location- or variable-based conditions |
| `Focus_Camera_*`, `Highlight_UI_Button`, hints | Low (presentation only) | Usually fine. Each client's camera jumps |
| `Difficulty_Is_*` | Low to medium | Check what MP passes as difficulty **(verify)** |
| Core units / campaign carry-over (`ReinforceCoreUnits`, `Set_Core_Units`) | Medium | MP uses uploaded armies instead. Make each mission self-contained and place units directly |
| Mid-mission save | High for long missions | Probably no MP save **(verify)**. Host migration covers dropouts, not quitting |

## 4. Mission inventory (base game, `system.pak`)

The "PlayerN" column counts trigger names that mention "Player N", a rough flag for hard-coded slot logic. Trigger conditions without such names still reference slot numbers internally.

| Mission | Nation | Triggers | AVI cutscenes | "PlayerN" |
|---|---|---|---|---|
| ger_1 … ger_7 | German | 65, 168, 93, 151, 116, 120, 113 | 2–3 each | ger_2: 12, ger_4: 4 |
| russian_01 … 07 | Soviet | 66, 112, 114, 139, 68, 67, 48 | 2–3 | russian_05: 2 |
| western_01 … 07 | W. Allies | 78, 124, 175, 61, 90, 83, 66 | 2–4 | western_01: 3 |
| fr_1 … fr_4 | French | 103, 99, 74, 208 | 2–5 | 0 |
| tutorial_01, 01a–c | – | 0–108 | 0 | 0 |
| Co-op maps (reference) | – | 36–86 | 0 | – |

Add-on (`system-rftb.pak`): 6 German, 5 Western, plus 1 more in the French folder, and new MP maps. It contains **no** co-op maps.

**Good first candidates:** short missions with a low trigger count and an open battlefield, such as `russian_07` (48 triggers) or `western_04` (61). **Avoid early:** `fr_4` (208), `western_03` (175), and `ger_2` (167; a commando-style mission with doors, puzzles and slot-specific logic).

## 5. Tools and routes

- **Official map editor:** Stormregion released a map editor alongside an early patch (around 1.04); look on ModDB under Rush for Berlin downloads. It's the practical way to edit `TRI3`, since that format isn't decoded. The exe only contains world-side editor code (`SEditorWorld`), not the editor UI.
- **Debug options** (exe settings keys): `LogTriggers` (writes `Triggers.log`, essential), `UnlockCampaign`, `SkipIntro`, `LoadMap`, `DebugInfo`, `GameDifficulty`, and `[Debug] Debug Level` in `game.ini`.
- **Mod packaging:** `\mods\<ModName>\` mirroring the pak tree, e.g. `mods\CoopCampaign\multimaps\Cooperative\(2) ger_1 coop.map` plus its `.txt` localization file **(layout: verify)**. MP enforces matching mod settings, and the host can push maps.
- **Scriptable fixes** (via `tools/mapf.py`, no editor needed):
  - remap `Player` owner in `ENTS`
  - rewrite `PLY3/4/5` rows
  - edit `PRPM` (`MaxOfficers`, core units, localization path)
  - repack chunks with corrected sizes
- **Code-level modding** (new trigger actions, engine fixes) needs:
  - getting past the game's copy protection (out of scope for this project)
  - then dealing with the encrypted payload in `RfB.dll` (`VMCALL` export, 9.4 MB overlay with a `DEADBEEF` header)

  Possible with a runtime memory dump, but it's a separate, much bigger project. Not needed for co-op.

## 6. Suggested plan

1. **Smoke test (1 evening):**
   - Copy an unmodified campaign map into `mods\Test\multimaps\Cooperative\`.
   - Set `LogTriggers=1`, host over Direct IP or LAN with two PCs, and see whether it lists and loads.
   - Expected: it loads, but player 2 has no start or units, and the enemy may be treated as an ally.
2. **Tooling (2–4 days):**
   - Extend `mapf.py` into a writer: slot remap (enemy 1 → 10, ally n → 9/8…), add a team-0 human slot 1, write the map back, and verify by reloading in the editor.
3. **First mission (1–2 weeks):**
   - Pick a low-trigger mission.
   - In the editor: give player 2 a start location and units (split the core army), duplicate player-specific triggers for slot 1, strip `Play_Movie`, swap narration to synchronized.
   - Test until `Inconsistency in frame` never appears.
4. **Scale out:** about 2–5 days per mission. Checklist per mission:
   - slot remap
   - player-1 duplicate triggers
   - cutscenes and narration
   - selection conditions
   - balance: more enemy waves, or split forces
5. **Optional:** a shared-campaign wrapper, carrying armies between missions via MP army files.

## 7. Open questions (need a live test)

- Does the Cooperative lobby list maps from `\mods\` and accept campaign-derived maps without extra flags?
- What does `Play_Movie` do in MP (block everyone, local only, or desync)?
- Does `Unit_Is_Selected` read the synced or local selection?
- Is there any save or load in MP?
- How does MP set difficulty for `Difficulty_Is_*`?
- Can two instances run on one PC for testing (port binding)?

---

## Addendum (2026-12-01): trigger format decoded, converter built

- `TRI3` is now fully decoded from the unprotected `Editor_gold.exe` in the official dev kit. All 98 maps (base game plus add-on) parse and rebuild byte-for-byte. See `tools/triggers.py` and `tools/trigger_types.json` (75 action types, 37 condition types).
- Player selector enum:
  - 0–11: Player 1–12
  - 12–23: Allies of P1–12
  - 24–35: Foes of P1–12
  - 36–40: owner and neutral variants (38 = all players)
  - 41–44: Team 1–4
- Objectives, win/lose flags and messages use a separate team field (15–18 = Team 1–4). The campaign already targets Team 1, so a second human on Team 1 gets them.
- Condition header: bit 1 = enabled, bit 2 = OR with previous. Action header byte = enabled flag.
- Slot table columns: id, nation, color, team.
- The official docs say custom maps go loose into `multimaps\<Mode>\`, and the host transfers them to clients.
- `tools/coopify.py` converts all 25 base missions. `tools/verify_coop.py` checks them (0 errors for 2, 3 and 4 players). The converted maps are installed in `multimaps\Cooperative\`.
