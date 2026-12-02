"""coopify.py - convert Rush for Berlin campaign missions into Cooperative multiplayer maps.

What it does to a mission (all data-level, no engine changes):
  1. Player slots: humans take slots 0..N-1. Any campaign player sitting in slots 1..N-1
     (usually the main enemy in slot 1) is moved to a free slot, and *every* reference is
     remapped: slot tables (PLY3/4/5/7), unit owners (ENTS 'Player'), and trigger player
     selectors (Player n / Allies of n / Foes of n).
  2. New human slots copy slot 0's nation and team.
  3. Starting units owned by player 0 are dealt round-robin to all humans (--no-split to skip).
  4. Triggers:
       - every enabled condition testing "Player 1" gets OR'd copies for the other humans
         (condition header bit 2 = OR with previous; verified from campaign data),
       - resource actions for Player 1 are duplicated for each human,
       - Create_Unit / Call_External_Help for Player 1 are dealt round-robin (or kept/duplicated),
       - Play_Movie actions are disabled (action enabled-byte = 0), unless --keep-movies,
       - Play_Narration is converted to Play_Syncronised_Narration (team 1).
  5. Adds 'Start 2'..'Start N' locations (copies of 'Start 1'): the MP lobby offers one
     player color per 'Start n' location (LOC2), so a campaign map with only 'Start 1'
     allows a single color ("Use a color that can be found on the map").
  6. Writes '(N) <name>.map' plus '(N) <name>.ini' (lobby map info) for multimaps\\Cooperative and prints a report with risks
     (Unit selected events/conditions etc.).
  7. Extras (coop_extras.py): a starting army file '(N) <name>.army' built from the mission's single-player
     unit-picker data (lobby "Your starting army's size" = Low/Average/High), and a difficulty banner
     (a local message per PC, with its own '(N) <name>.txt' localization file).

Formats: see pak.py, mapf.py, triggers.py (trigger layout reverse-engineered from Editor_gold.exe).
"""
import argparse
import copy
import json
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import mapf      # noqa: E402
import pak       # noqa: E402
import triggers  # noqa: E402
import loc2      # noqa: E402
import coop_extras  # noqa: E402

TYPES = json.load(open(os.path.join(HERE, 'trigger_types.json')))
ACT_NAME = {int(k): v['name'] for k, v in TYPES['actions'].items()}
COND_NAME = {int(k): v['name'] for k, v in TYPES['conds'].items()}

EVENT_NAMES = ['Periodical', 'Unit died', 'Unit enters location', 'Unit leaves location', 'Unit attacked',
               'Unit enters building/vehicle', 'Unit leaves building/vehicle', 'Unit starts towing',
               'Unit stops towing', 'HeavyBomber sent', 'Parachute sent', 'Supportbox sent', 'Unit selected',
               'At Timer', 'Owner change of building', 'Production finished', 'Unit Used',
               'Unit Reached Path Node', 'Unit Stance Changed', 'Group Created', 'Skill Used',
               'Unit surrender', 'Start capture', 'Unit enters special terrain', 'Parachute arrived',
               'Airstrike arrived', 'Unit enters location in vehicle']

# Player selector enum (trigger fields guarded by mask bit 0x2):
#   0..11 Player 1..12 | 12..23 Allies of P1..12 | 24..35 Foes of P1..12 | 36 owner of trig unit
#   37 neutral | 38 all players | 39 owner trig unit #2 | 40 owner of unit | 41..44 Team 1..4
# Team selector (actions with hi-bit 0x400, e.g. objectives/messages/win/lose): 15..18 = Team 1..4
PLAYER_BIT = 0x2
RESOURCE_ACTIONS = {59, 68, 70, 72}          # Add_Bonus / Set_Max / Sub / Set_Equal resource
SPAWN_ACTIONS = {1, 11}                       # Create_Unit, Call_External_Help
PLAY_MOVIE, PLAY_NARRATION, PLAY_SYNC_NARRATION = 44, 66, 74
RISKY_CONDS = {29: 'Unit_Is_Selected reads local UI selection (possible desync)',
               30: 'Unit_Is_Not_Selected reads local UI selection (possible desync)'}
RISKY_EVENTS = {12: "event 'Unit selected' depends on local UI selection (possible desync)"}
CAMERA_ACTIONS = {57, 58, 71}

PLY_TAGS = ('PLY3', 'PLY4', 'PLY5', 'PLY7')
ENT_PLAYER = re.compile(rb'\x02\x00\x00\x00\x06\x00Player(?=....)', re.S)


def remap_selector(v, perm):
    if 0 <= v <= 11:
        return perm.get(v, v)
    if 12 <= v <= 23:
        return 12 + perm.get(v - 12, v - 12)
    if 24 <= v <= 35:
        return 24 + perm.get(v - 24, v - 24)
    return v


def selector_refs(v):
    """Which concrete slot a selector mentions (or None)."""
    if 0 <= v <= 35:
        return v % 12
    return None


class Report:
    def __init__(self):
        self.lines = []
        self.warn = []
        self.perm = {}

    def __call__(self, msg):
        self.lines.append(msg)

    def w(self, msg):
        self.warn.append(msg)


def ent_players(ents):
    return [(m.end(), struct.unpack('<i', ents[m.end():m.end() + 4])[0]) for m in ENT_PLAYER.finditer(ents)]


def coopify(data, humans=2, split_units=True, spawn_policy='alternate', keep_movies=False,
            sync_narration=True, rep=None):
    rep = rep or Report()
    header, chunks = mapf.split(data)
    tags = [t for t, _ in chunks]
    idx = {t: i for i, (t, _) in reversed(list(enumerate(chunks)))}
    ply_tags = [t for t in PLY_TAGS if t in idx]
    assert ply_tags, 'no player table chunk'
    rows = {t: mapf.ply_rows(t, chunks[idx[t]][1]) for t in ply_tags}
    main = rows[ply_tags[0]]

    ents = bytearray(chunks[idx['ENTS']][1])
    owners = ent_players(bytes(ents))
    trig = triggers.parse(chunks[idx['TRI3']][1])

    # --- references per slot
    refs = [0] * 12
    for _, p in owners:
        if 0 <= p < 12:
            refs[p] += 1
    for t in trig['triggers']:
        for c in t['conds']:
            if c['mask'] & PLAYER_BIT and c['f'][0]:
                s = selector_refs(c['f'][0][0])
                if s is not None:
                    refs[s] += 1
        for a in t['actions']:
            if a['mask'] & PLAYER_BIT and a['f'][0]:
                s = selector_refs(a['f'][0][0])
                if s is not None:
                    refs[s] += 1

    def in_use(i):
        r = main[i]
        return refs[i] > 0 or r[3] != 0 or r[2] != 2

    human0 = main[0]
    rep('slot table (%s): ' % ply_tags[0] + ' '.join(
        f'{r[0]}:[nat{r[1]} col{r[2]} team{r[3]} refs{refs[r[0]]}]' for r in main))

    # --- choose relocation targets for slots 1..humans-1
    perm = {}
    free = [i for i in range(10, humans - 1, -1) if not in_use(i)]
    for h in range(1, humans):
        if in_use(h):
            if not free:
                raise RuntimeError('no free player slot to relocate slot %d' % h)
            s = free.pop(0)
            perm[h] = s
            perm[s] = h
            rep(f'relocate campaign player {h + 1} (slot {h}, team {main[h][3]}, nation {main[h][1]}, '
                f'{refs[h]} refs) -> slot {s}')

    # --- slot tables
    for t in ply_tags:
        R = rows[t]
        new = [list(r) for r in R]
        for a, b in perm.items():
            new[b] = list(R[a])
            new[b][0] = b
        for h in range(1, humans):
            new[h] = list(R[0])
            new[h][0] = h
        rows[t] = new
        chunks[idx[t]] = (t, mapf.ply_pack(new))

    # --- unit owners
    n_moved = n_split = 0
    rr = 0
    for off, p in owners:
        q = perm.get(p, p)
        if q != p:
            n_moved += 1
        if split_units and p == 0:
            q = rr % humans
            rr += 1
            if q:
                n_split += 1
        if q != p:
            ents[off:off + 4] = struct.pack('<i', q)
    chunks[idx['ENTS']] = ('ENTS', bytes(ents))
    rep(f'units: {len(owners)} owner fields, {n_moved} remapped by relocation, '
        f'{n_split} of player 1\'s units given to other humans')

    # --- triggers
    stats = dict(cond_or=0, sel_remap=0, res_dup=0, spawn=0, movies=0, narr=0)
    spawn_rr = 0
    for t in trig['triggers']:
        ev = t['event']
        if ev['type'] in RISKY_EVENTS:
            rep.w(f"trigger '{t['name']}': {RISKY_EVENTS[ev['type']]}")
        # conditions
        newc = []
        for c in t['conds']:
            if c['mask'] & PLAYER_BIT and c['f'][0]:
                v0 = c['f'][0][0]
                v1 = remap_selector(v0, perm)
                if v1 != v0:
                    c['f'][0][0] = v1
                    stats['sel_remap'] += 1
            newc.append(c)
            if c['type'] in RISKY_CONDS:
                rep.w(f"trigger '{t['name']}': {RISKY_CONDS[c['type']]}")
            if c['mask'] & PLAYER_BIT and c['f'][0] and c['f'][0][0] == 0 and c['hdr'] & 1:
                for h in range(1, humans):
                    d = copy.deepcopy(c)
                    d['f'][0][0] = h
                    d['hdr'] = c['hdr'] | 2
                    newc.append(d)
                    stats['cond_or'] += 1
        t['conds'] = newc
        # actions
        newa = []
        for a in t['actions']:
            is_player = bool(a['mask'] & PLAYER_BIT) and a['f'][0] is not None
            if is_player:
                v0 = a['f'][0][0]
                v1 = remap_selector(v0, perm)
                if v1 != v0:
                    a['f'][0][0] = v1
                    stats['sel_remap'] += 1
            if a['type'] == PLAY_MOVIE and not keep_movies and a['hdr']:
                a['hdr'] = 0
                stats['movies'] += 1
            if a['type'] == PLAY_NARRATION and sync_narration:
                a = narration_to_sync(a)
                stats['narr'] += 1
            if a['type'] in CAMERA_ACTIONS and a['hdr']:
                rep.w(f"trigger '{t['name']}': {ACT_NAME[a['type']]} moves every player's camera")
            newa.append(a)
            if is_player and a['hdr'] and a['f'][0][0] == 0:
                if a['type'] in RESOURCE_ACTIONS:
                    for h in range(1, humans):
                        d = copy.deepcopy(a)
                        d['f'][0][0] = h
                        newa.append(d)
                        stats['res_dup'] += 1
                elif a['type'] in SPAWN_ACTIONS:
                    if spawn_policy == 'alternate':
                        a['f'][0][0] = spawn_rr % humans
                        spawn_rr += 1
                        stats['spawn'] += 1
                    elif spawn_policy == 'duplicate':
                        for h in range(1, humans):
                            d = copy.deepcopy(a)
                            d['f'][0][0] = h
                            newa.append(d)
                            stats['spawn'] += 1
        t['actions'] = newa
    new_tri = triggers.build(trig)
    assert triggers.build(triggers.parse(new_tri)) == new_tri
    chunks[idx['TRI3']] = ('TRI3', new_tri)
    rep(f"triggers: {len(trig['triggers'])}; selectors remapped {stats['sel_remap']}, "
        f"OR-conditions added {stats['cond_or']}, resource actions duplicated {stats['res_dup']}, "
        f"spawns {spawn_policy} {stats['spawn']}, movies disabled {stats['movies']}, "
        f"narrations synced {stats['narr']}")

    # ---- start locations: one per human (lobby colors / minimap markers)
    if 'LOC2' in idx:
        L = loc2.parse(chunks[idx['LOC2']][1])
        used = [s for s in L['slots'] if 'name' in s]
        starts = {s['name'].strip().title(): s for s in used  # the game compares case-insensitively
                  if re.fullmatch(r'start \d+', s['name'].strip(), re.I)}
        if 'Start 1' not in starts:
            raise ValueError("map has no 'Start 1' location")
        added = []
        for h in range(2, humans + 1):
            nm = 'Start %d' % h
            if nm in starts:
                continue
            new = copy.deepcopy(starts['Start 1'])
            new['name'] = nm
            new['id'] = max(s['id'] for s in L['slots'] if 'id' in s) + 1
            fh = L['free_head']
            if fh != 0xffffffff:          # reuse a free slot; keeps every existing slot index
                L['free_head'] = L['slots'][fh]['free']
                L['slots'][fh] = new
            else:
                L['slots'].append(new)
            L['used'] += 1
            added.append(nm)
        new_loc = loc2.build(L)
        assert loc2.build(loc2.parse(new_loc)) == new_loc
        chunks[idx['LOC2']] = ('LOC2', new_loc)
        rep(f"start locations added: {', '.join(added) or 'none needed'}")

    out = mapf.join(header, chunks)
    verify(out, humans, perm)
    rep.perm = dict(perm)
    return out, rep


def narration_to_sync(a):
    """Play_Narration(sound) -> Play_Syncronised_Narration(team 1, sound, text='')."""
    snd = a['f'][[i for i, (b, _) in enumerate(triggers.ACTION) if b == 0x8000][0]]
    lay = triggers.ACTION
    f = [None] * len(lay)
    for i, (bits, kinds) in enumerate(lay):
        if bits == 0x40000000002:
            f[i] = [15]
        elif bits == 0x8000:
            f[i] = list(snd)
        elif bits == 0x20000010000:
            f[i] = ['']
    return {'mask': 0x40000018000, 'type': PLAY_SYNC_NARRATION, 'hdr': a['hdr'], 'f': f}


def verify(out, humans, perm):
    h, ch = mapf.split(out)
    assert mapf.join(h, ch) == out
    c = dict(ch)
    t = triggers.parse(c['TRI3'])
    assert not t['rest']
    for tag in PLY_TAGS:
        if tag in c:
            rows = mapf.ply_rows(tag, c[tag])
            for i in range(1, humans):
                assert rows[i][1:] == rows[0][1:], 'human slot %d not a copy of slot 0' % i
    names = [(s.get('name') or '').strip().title() for s in loc2.parse(c['LOC2'])['slots']]
    for h in range(1, humans + 1):
        assert names.count('Start %d' % h) == 1, 'Start %d location' % h


# ------------------------------------------------------------------ CLI
GAME_DIR = None  # set by --game


def game_root():
    """The game folder: --game if given, else the first parent of this script holding system.pak."""
    if GAME_DIR:
        return os.path.abspath(GAME_DIR)
    d = HERE
    while True:
        if os.path.isfile(os.path.join(d, 'system.pak')):
            return d
        up = os.path.dirname(d)
        if up == d:
            raise SystemExit('Game folder not found. Put this mod folder inside the Rush for Berlin folder '
                             '(next to system.pak), or pass --game "<path to game>".')
        d = up


def load_map(src):
    """src: path to a .map file, or 'pakname:inner/path.map', or a bare campaign map name like ger_2."""
    if os.path.isfile(src):
        return open(src, 'rb').read(), os.path.splitext(os.path.basename(src))[0]
    root = game_root()
    if ':' in src and not os.path.isabs(src):
        pk, inner = src.split(':', 1)
    else:
        pk, inner = None, src
    for p in ([pk] if pk else ['system.pak', 'system-rftb.pak']):
        for e in pak.load(os.path.join(root, p)):
            if e['size'] and (e['name'] == inner.lower() or
                              os.path.splitext(os.path.basename(e['name']))[0] == inner.lower()):
                return pak.read(os.path.join(root, p), e), os.path.splitext(os.path.basename(e['name']))[0]
    raise FileNotFoundError(src)


def lobby_info(data, base, humans):
    """Text for '<map>.ini' ([Default] Multi map info = ...), shown in the MP lobby.
    Built from the mission's English objectives (LocalizationFile in PRPM)."""
    root = game_root()
    try:
        locf = mapf.props(mapf.chunks(data)['PRPM']).get('LocalizationFile', '')
    except Exception:
        locf = ''
    objs = []
    want = locf.replace('\\', '/').lower()
    for p in ('en-patch.pak', 'en-rftb.pak', 'en.pak'):
        fp = os.path.join(root, p)
        if objs or not want or not os.path.isfile(fp):
            continue
        for e in pak.load(fp):
            if e['name'] == want and e['size']:
                lines = pak.read(fp, e).decode('latin1').splitlines()
                for i, l in enumerate(lines[:-1]):
                    if re.fullmatch(r'#obj_pri_\d+', l.strip()):
                        objs.append(lines[i + 1].strip())
                break
    txt = f'Campaign mission {base} for {humans} players (co-op conversion).'
    if objs:
        txt += ' Objectives: ' + '; '.join(objs) + '.'
    txt = re.sub(r'<[^>]*>|%[^%]*%', '', txt)
    txt += (" Starting army (lobby: Your starting army's size): Low = the single-player army split between you,"
            " Average = the full single-player army each, High = more."
            " Difficulty = the one last picked in Single Player > Campaign on each PC (Easy if never opened);"
            " all players must use the same one.")
    return '[Default]\r\n\r\nMulti map info = ' + txt + '\r\n'


def all_mission_names():
    root = game_root()
    names = [os.path.splitext(os.path.basename(e['name']))[0] for e in pak.load(os.path.join(root, 'system.pak'))
             if e['size'] and re.match(r'maps/(german|russian|western|french)campaign/', e['name'])]
    names += ['system-rftb.pak:' + e['name'] for e in pak.load(os.path.join(root, 'system-rftb.pak'))
              if e['size'] and re.match(r'maps/(german|western)/add_', e['name'])]
    return names


def list_missions():
    root = game_root()
    for p in ['system.pak', 'system-rftb.pak']:
        for e in pak.load(os.path.join(root, p)):
            if e['size'] and e['name'].startswith('maps/'):
                print(f'{p:16} {e["name"]}')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('maps', nargs='*', help="mission names (ger_2), 'system-rftb.pak:maps/german/add_ge_01.map', or .map files")
    ap.add_argument('--list', action='store_true', help='list campaign maps in the paks')
    ap.add_argument('--all', action='store_true', help='convert every base-game campaign mission')
    ap.add_argument('--addon', action='store_true', help='convert the 12 Rush for the Bomb add-on missions')
    ap.add_argument('-n', '--players', type=int, default=2, choices=[2, 3, 4])
    ap.add_argument('--no-split', action='store_true', help="don't share player 1's starting units")
    ap.add_argument('--spawns', choices=['alternate', 'duplicate', 'keep'], default='alternate',
                    help='what to do with Create_Unit/Call_External_Help for player 1 (default alternate)')
    ap.add_argument('--keep-movies', action='store_true', help='keep in-mission AVI cutscenes enabled')
    ap.add_argument('--no-sync-narration', action='store_true')
    ap.add_argument('-o', '--out', help=r'output folder (default: ..\out\multimaps\Cooperative; with --install only the game folder)')
    ap.add_argument('--install', action='store_true', help='also copy results to <game>\\multimaps\\Cooperative')
    ap.add_argument('--prefix', default='Coop ', help="name prefix after '(N) '")
    ap.add_argument('--game', help='game folder (default: found automatically)')
    ap.add_argument('--uninstall', action='store_true', help="delete installed '(N) <prefix>*' maps and their .ini/.army/.txt files")
    ap.add_argument('--no-extras', action='store_true', help='skip the starting army and the difficulty banner')
    a = ap.parse_args()
    global GAME_DIR
    GAME_DIR = a.game
    if a.list:
        return list_missions()
    if a.uninstall:
        inst = os.path.join(game_root(), 'multimaps', 'Cooperative')
        gone = []
        for fn in sorted(os.listdir(inst)) if os.path.isdir(inst) else []:
            if re.fullmatch(r'\([234]\) ' + re.escape(a.prefix) + r'.+\.(map|ini|army|txt)', fn, re.I):
                os.remove(os.path.join(inst, fn))
                gone.append(fn)
        print(f'removed {len(gone)} files from {inst}')
        return
    names = list(a.maps)
    if a.all:
        root = game_root()
        names += [os.path.splitext(os.path.basename(e['name']))[0] for e in pak.load(os.path.join(root, 'system.pak'))
                  if e['size'] and re.match(r'maps/(german|russian|western|french)campaign/', e['name'])]
    if a.addon:
        root = game_root()
        names += ['system-rftb.pak:' + e['name'] for e in pak.load(os.path.join(root, 'system-rftb.pak'))
                  if e['size'] and re.match(r'maps/(german|western)/add_', e['name'])]
    if not names:
        ap.error('give map names, --all or --list')
    if a.out is None and not a.install:
        a.out = os.path.join(HERE, '..', 'out', 'multimaps', 'Cooperative')
    inst = os.path.join(game_root(), 'multimaps', 'Cooperative')
    lookup = coop_extras.make_lookup(game_root(), load_map, all_mission_names())
    for src in names:
        data, base = load_map(src)
        rep = Report()
        try:
            out, rep = coopify(data, humans=a.players, split_units=not a.no_split, spawn_policy=a.spawns,
                               keep_movies=a.keep_movies, sync_narration=not a.no_sync_narration, rep=rep)
        except Exception as ex:
            print(f'!! {src}: FAILED: {ex}')
            continue
        fn = f'({a.players}) {a.prefix}{base}.map'
        extra_files = {}
        if not a.no_extras:
            out, xf, notes = coop_extras.apply(out, data, fn[:-4], a.players, game_root(), lookup, base)
            for n in notes:
                if n.startswith('WARN '):
                    rep.w(n[5:])
                else:
                    rep(n)
            extra_files['.army'] = xf['army'].encode('latin1', 'replace')
            if xf['loc'] is not None:
                extra_files['.txt'] = xf['loc'].encode('latin1', 'replace')
        ini = lobby_info(data, base, a.players).encode('latin1', 'replace')
        ifn = fn[:-4] + '.ini'
        for d in ([a.out] if a.out else []) + ([inst] if a.install else []):
            os.makedirs(d, exist_ok=True)
            open(os.path.join(d, fn), 'wb').write(out)
            open(os.path.join(d, ifn), 'wb').write(ini)
            for ext, blob in extra_files.items():
                open(os.path.join(d, fn[:-4] + ext), 'wb').write(blob)
        print(f'== {src} -> {fn} ({len(out):,} bytes)')
        for l in rep.lines:
            print('   ', l)
        seen = set()
        for w in rep.warn:
            if w not in seen:
                print('    WARN', w)
                seen.add(w)


if __name__ == '__main__':
    main()
