"""Extras for converted co-op maps: starting army (the multiplayer stand-in for the single-player
unit picker) and a difficulty banner.

Starting army
-------------
In single player, a briefing screen lets you bring units from your core army: each mission's
PRPM MapUnits says how many (green slots: infantry/officer/vehicle; red slots: extra ones that
cost mission time) and lists ReinforceCoreUnits (the core roster for someone starting at that
mission). Multiplayer has no briefing screen, but every MP map can name an army file (chunk YMRA).
At game start each player receives the units listed for their nation, and the lobby setting
"Your starting army's size" (Low / Average / High) picks how much:

    [SMALL] / [AVERAGE] / [LARGE] sections, keys GE_01.., US_01.., SU_01.. (nation of the player).
    Sections stack: Average gets SMALL+AVERAGE, High gets all three (exe 0x4d4120).

From the mission's picker data we write, per player:
    Low     = the single-player army split between the human players (about SP strength in total)
    Average = the full single-player army for every player
    High    = Average + the red-slot units + one more share

Difficulty banner
-----------------
In multiplayer the game uses the difficulty last selected in Single Player > Campaign during this
session (global 0x952a28, copied into the game state at 0x4f44eb; 0 = Easy when that menu was never
opened). It's not synced between PCs, and it drives Difficulty_Is_* conditions, Create_Unit
difficulty thresholds, unit veterancy (GameDifficultyDependency) and damage multipliers. If the
players' difficulties differ, the game desyncs. So each map gets three small triggers that show
"Difficulty on this PC: X" a few seconds after the start. They're local messages, so each player
sees their own PC's setting.
"""
import copy
import math
import os
import re
import struct

import mapf
import pak
import triggers

TIERS = ('SMALL', 'AVERAGE', 'LARGE')
NATION_KEYS = ('GE', 'US', 'SU')          # exe 0x4d4155: nation index 0/1/2
COND_DIFF = {32: 'Easy', 33: 'Medium', 34: 'Hard'}
ACT_LOCAL_HINT = 62
TEAM1 = 15
BANNER_DELAY_S = 8
BANNER_PREFIX = 'Coop: difficulty banner'
LANG_PAKS = {'en': 'en', 'de': 'de', 'fr': 'fra', 'fra': 'fra', 'it': 'ita', 'ita': 'ita'}


# ------------------------------------------------------------------ PRPM in-place edits
def _prpm_find(prpm, key, types):
    kb = key.encode('latin1')
    for t in types:
        i = prpm.find(struct.pack('<IH', t, len(kb)) + kb)
        if i >= 0:
            return i + 6 + len(kb), t
    return None, None


def prpm_get_str(prpm, key):
    i, _ = _prpm_find(prpm, key, (5,))
    if i is None:
        return None
    n = struct.unpack('<H', prpm[i:i + 2])[0]
    return prpm[i + 2:i + 2 + n].decode('latin1')


def prpm_set_str(prpm, key, val):
    i, _ = _prpm_find(prpm, key, (5,))
    if i is None:
        raise KeyError(key)
    n = struct.unpack('<H', prpm[i:i + 2])[0]
    vb = val.encode('latin1')
    return prpm[:i] + struct.pack('<H', len(vb)) + vb + prpm[i + 2 + n:]


def prpm_get_int(prpm, key):
    i, _ = _prpm_find(prpm, key, (2, 0))
    return None if i is None else struct.unpack('<i', prpm[i:i + 4])[0]


def prpm_set_int(prpm, key, val):
    i, _ = _prpm_find(prpm, key, (2, 0))
    if i is None:
        raise KeyError(key)
    return prpm[:i] + struct.pack('<i', val) + prpm[i + 4:]


# ------------------------------------------------------------------ localization
def game_locale(root):
    try:
        for line in open(os.path.join(root, 'game.ini'), encoding='latin1'):
            m = re.match(r'\s*Locale\s*=\s*(\w+)', line)
            if m:
                return m.group(1).lower()
    except OSError:
        pass
    return 'en'


def read_loc(root, locf):
    """The mission's localization text (CRLF lines), searched in the game's language, then English."""
    if not locf:
        return None
    want = locf.replace('\\', '/').lower()
    langs = [LANG_PAKS.get(game_locale(root), 'en'), 'en']
    for lang in dict.fromkeys(langs):
        for p in (f'{lang}-patch.pak', f'{lang}-rftb.pak', f'{lang}.pak'):
            fp = os.path.join(root, p)
            if not os.path.isfile(fp):
                continue
            for e in pak.load(fp):
                if e['name'] == want and e['size']:
                    return pak.read(fp, e).decode('latin1')
    return None


BANNER_TEXT = {
    'Easy': 'EASY', 'Medium': 'MEDIUM', 'Hard': 'HARD',
}


def banner_loc_entries():
    out = []
    for name, shown in BANNER_TEXT.items():
        out += [f'#coop_diff_{name.lower()}',
                f'<font=mediumshadow><color=blue>CO-OP:<color=white> Difficulty on this PC: <color=yellow>{shown}'
                f'<color=white>. Every player must see the same difficulty or the game will desync. '
                f'It is the one last picked in Single Player > Campaign (Easy if you never opened it).', '']
    return out


# ------------------------------------------------------------------ army
def unit_kind(name):
    n = name.lower()
    if 'officer' in n:
        return 'officer'
    if 'infantry' in n or 'squad' in n:
        return 'infantry'
    return 'vehicle'


def campaign_key(base):
    m = re.match(r'^(add_[a-z]+|[a-z]+)_0*(\d+)', base.lower())
    return (m.group(1), int(m.group(2))) if m else (base.lower(), 0)


def _diversify(units):
    """Round-robin over distinct names so a partial share isn't three identical squads."""
    groups = {}
    for u in units:
        groups.setdefault(u, []).append(u)
    out = []
    while any(groups.values()):
        for k in list(groups):
            if groups[k]:
                out.append(groups[k].pop())
    return out


def _take(pool, n, start=0):
    if not pool or n <= 0:
        return []
    return [pool[(start + i) % len(pool)] for i in range(n)]


def build_army(mapunits, humans, fallback_rosters=()):
    """mapunits: PRPM 'MapUnits' dict. fallback_rosters: earlier missions' rosters (nearest first),
    used for a unit kind the mission allows but its own roster doesn't contain.
    Returns ({tier: [unit names per player]}, summary dict)."""
    roster = [u['UnitName'] for u in mapunits.get('ReinforceCoreUnits', []) if u.get('UnitName')]
    kinds = ('infantry', 'officer', 'vehicle')
    green = {k: int(mapunits.get('GreenSlot' + k.capitalize(), 0) or 0) for k in kinds}
    red = {k: int(mapunits.get('RedSlot' + k.capitalize(), 0) or 0) for k in kinds}
    pools = {}
    for k in kinds:
        pool = [u for u in roster if unit_kind(u) == k]
        if not pool and (green[k] or red[k]):
            for fb in fallback_rosters:
                pool = [u for u in fb if unit_kind(u) == k]
                if pool:
                    break
        pools[k] = pool
    tiers = {t: [] for t in TIERS}
    for k in kinds:
        sp = _diversify(_take(pools[k], green[k]))
        share = math.ceil(len(sp) / humans) if sp else 0
        extra = _take(pools[k], red[k], start=green[k])
        tiers['SMALL'] += sp[:share]
        tiers['AVERAGE'] += sp[share:]
        tiers['LARGE'] += extra + sp[:share]
    if not tiers['AVERAGE'] and tiers['SMALL']:
        # The single-player army is so small that each player's Low share already uses all of it
        # (e.g. ger_2: 1 unit). Give Average the same share again so every step is bigger than the last.
        tiers['AVERAGE'] = list(tiers['SMALL'])
    summary = {'green': green, 'red': red, 'roster': len(roster),
               'per_player': {t: sum(len(tiers[x]) for x in TIERS[:i + 1]) for i, t in enumerate(TIERS)},
               'officers_max': sum(1 for u in sum(tiers.values(), []) if unit_kind(u) == 'officer')}
    return tiers, summary


def army_text(tiers):
    lines = []
    for t in TIERS:
        lines += [f'[{t}]', '']
        for key in NATION_KEYS:
            for i, u in enumerate(tiers[t], 1):
                lines.append(f'{key}_{i:02d} = {u}')
            lines.append('')
    return '\r\n'.join(lines) + '\r\n'


# ------------------------------------------------------------------ banner triggers
def banner_triggers():
    out = []
    for ctype, name in COND_DIFF.items():
        cond = {'mask': 0, 'type': ctype, 'hdr': 1, 'f': [None] * len(triggers.COND)}
        f = [None] * len(triggers.ACTION)
        f[0] = [TEAM1]
        f[10] = [f'#coop_diff_{name.lower()}']
        act = {'mask': 0x40000010000, 'type': ACT_LOCAL_HINT, 'hdr': 1, 'f': f}
        out.append({'a': 1, 'b': 1, 'name': f'{BANNER_PREFIX} ({name})',
                    'event': {'mask': 0x400, 'type': 0, 'f': [None, [BANNER_DELAY_S], None, None, None]},
                    'conds': [cond], 'actions': [act]})
    return out


# ------------------------------------------------------------------ apply
def apply(out, src, stem, humans, root, mapunit_lookup=None, base=None):
    """out: converted map bytes. src: original mission bytes. stem: output name without extension,
    e.g. '(2) Coop ger_1'. Returns (map bytes, {'army': text, 'loc': text or None}, notes)."""
    notes = []
    header, chunks = mapf.split(out)
    idx = {t: i for i, (t, _) in reversed(list(enumerate(chunks)))}
    prpm = chunks[idx['PRPM']][1]
    mu = mapf.props(prpm).get('MapUnits', {})

    fallbacks = mapunit_lookup(base) if (mapunit_lookup and base) else []
    tiers, summ = build_army(mu, humans, fallbacks)
    files = {'army': army_text(tiers), 'loc': None}
    army_path = f'multimaps/Cooperative/{stem}.army'
    if 'YMRA' in idx:
        ab = army_path.encode('latin1')
        chunks[idx['YMRA']] = ('YMRA', struct.pack('<H', len(ab)) + ab)
    else:
        notes.append('WARN no YMRA chunk; starting army not set')
    pp = summ['per_player']
    notes.append(f"starting army per player: Low {pp['SMALL']}, Average {pp['AVERAGE']}, High {pp['LARGE']} units "
                 f"(SP green slots i{summ['green']['infantry']} o{summ['green']['officer']} v{summ['green']['vehicle']})")
    mo = prpm_get_int(prpm, 'MaxOfficers')
    if mo is not None and summ['officers_max'] > mo:
        prpm = prpm_set_int(prpm, 'MaxOfficers', summ['officers_max'])
        notes.append(f"MaxOfficers {mo} -> {summ['officers_max']}")

    locf = prpm_get_str(prpm, 'LocalizationFile')
    text = read_loc(root, locf)
    if text is None:
        notes.append(f'WARN localization {locf!r} not found; no difficulty banner')
    else:
        sep = '' if text.endswith(('\n', '\r')) else '\r\n'
        files['loc'] = text + sep + '\r\n' + '\r\n'.join(banner_loc_entries()) + '\r\n'
        prpm = prpm_set_str(prpm, 'LocalizationFile', f'multimaps\\Cooperative\\{stem}.txt')
        trig = triggers.parse(chunks[idx['TRI3']][1])
        trig['triggers'] += banner_triggers()
        tri = triggers.build(trig)
        assert triggers.build(triggers.parse(tri)) == tri
        chunks[idx['TRI3']] = ('TRI3', tri)
        notes.append('difficulty banner added')
    chunks[idx['PRPM']] = ('PRPM', prpm)
    return mapf.join(header, chunks), files, notes


def make_lookup(root, load_map, all_names):
    """Returns base -> [earlier missions' rosters in the same campaign, nearest first]."""
    cache = {}
    by_key = {}
    for n in all_names:
        b = os.path.splitext(os.path.basename(n.split(':')[-1]))[0]
        by_key.setdefault(campaign_key(b)[0], []).append((campaign_key(b)[1], b, n))

    def roster(n):
        if n not in cache:
            data, _ = load_map(n)
            mu = mapf.props(mapf.chunks(data)['PRPM']).get('MapUnits', {})
            cache[n] = [u['UnitName'] for u in mu.get('ReinforceCoreUnits', []) if u.get('UnitName')]
        return cache[n]

    def lookup(base):
        g, num = campaign_key(base)
        earlier = sorted((x for x in by_key.get(g, []) if x[0] < num), reverse=True)

        class Lazy:
            def __iter__(self):
                for _, _, n in earlier:
                    yield roster(n)
        return Lazy()
    return lookup
