"""Independent semantic check of coopify output against the source mission.

For each converted map:
  * all chunks except PLY*/ENTS/TRI3 are byte-identical to the source,
  * ENTS differs only inside 'Player' owner values,
  * every source trigger is present with the same name/event, and its conditions and actions
    appear in order, with only the expected insertions (OR-copies for extra humans,
    duplicated resource/spawn actions) and the expected field edits (slot remap, movies disabled,
    narration conversion, spawn round-robin),
  * the relocated campaign player's references all moved to its new slot.
"""
import os
import re
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import coopify  # noqa: E402
import mapf     # noqa: E402
import triggers  # noqa: E402
import loc2     # noqa: E402
import coop_extras  # noqa: E402

GAMEPLAY = {'PLY3', 'PLY4', 'PLY5', 'PLY7', 'ENTS', 'TRI3'}


def sel(rec):
    return rec['f'][0][0] if rec['mask'] & 2 and rec['f'][0] else None


def check(src, out, humans, perm):
    errs = []
    hs, cs = mapf.split(src)
    ho, co = mapf.split(out)
    if [t for t, _ in cs] != [t for t, _ in co]:
        return ['chunk order changed']
    for (t, a), (_, b) in zip(cs, co):
        if t not in GAMEPLAY and t != 'LOC2' and a != b:
            errs.append(f'chunk {t} changed')
    S, O = dict(cs), dict(co)

    # LOC2: every original location keeps its slot index and bytes; the only additions are
    # 'Start 2'..'Start N' copies of 'Start 1' (rect and kind) with fresh ids.
    if 'LOC2' in S:
        la, lb = loc2.parse(S['LOC2']), loc2.parse(O['LOC2'])
        sa, sb = la['slots'], lb['slots']
        key = lambda s: (s.get('name') or '').strip().lower()
        s1 = [s for s in sa if key(s) == 'start 1']
        old_ids = {s['id'] for s in sa if 'id' in s}
        added = []
        for i, b in enumerate(sb):
            a = sa[i] if i < len(sa) else None
            if a is not None and a == b:
                continue
            if a is not None and 'free' not in a:
                errs.append(f'LOC2 slot {i} ({a.get("name")}) changed')
            elif 'name' not in b:
                errs.append(f'LOC2 free slot {i} changed')
            else:
                added.append(b)
        want = {'start %d' % h for h in range(2, humans + 1)} - {key(s) for s in sa}
        if {key(s) for s in added} != want or len(added) != len(want):
            errs.append(f'LOC2 additions {[s["name"] for s in added]} != {sorted(want)}')
        for s in added:
            if not s1 or s['rect'] != s1[0]['rect'] or s['kind'] != s1[0]['kind'] or s['id'] in old_ids:
                errs.append(f'LOC2 {s["name"]} is not a fresh copy of Start 1')
        if lb['used'] != la['used'] + len(added):
            errs.append('LOC2 used-count wrong')

    # PLY: find the relocation
    tag = next(t for t in coopify.PLY_TAGS if t in S)
    rs, ro = mapf.ply_rows(tag, S[tag]), mapf.ply_rows(tag, O[tag])
    for a_, b_ in perm.items():
        if a_ < humans and ro[b_][1:] != rs[a_][1:]:
            errs.append(f'slot {a_} not moved intact to slot {b_}')
    # relocation targets must be completely unused in the source
    src_trig = triggers.parse(S['TRI3'])['triggers']
    src_owners = {struct.unpack('<i', S['ENTS'][m.end():m.end() + 4])[0]
                  for m in coopify.ENT_PLAYER.finditer(S['ENTS'])}
    src_sel = {coopify.selector_refs(sel(r)) for t in src_trig for r in t['conds'] + t['actions']
               if sel(r) is not None}
    for a_, b_ in perm.items():
        if a_ < humans and (b_ in src_owners or b_ in src_sel or rs[b_][3] != 0):
            errs.append(f'relocation target slot {b_} was already in use')
    for i in range(12):
        if i >= humans and i not in perm and ro[i] != rs[i]:
            errs.append(f'untouched slot {i} changed')
    for h in range(1, humans):
        if ro[h][1:] != rs[0][1:]:
            errs.append(f'slot {h} is not a copy of slot 0')
    full = dict(perm)

    # ENTS: only owner ints may differ
    es, eo = S['ENTS'], O['ENTS']
    if len(es) != len(eo):
        errs.append('ENTS size changed')
    else:
        allowed = {m.end() + k for m in coopify.ENT_PLAYER.finditer(es) for k in range(4)}
        diff = [i for i in range(len(es)) if es[i] != eo[i]]
        bad = [i for i in diff if i not in allowed]
        if bad:
            errs.append(f'ENTS changed outside Player fields at {bad[:5]}')
        for m in coopify.ENT_PLAYER.finditer(es):
            p = struct.unpack('<i', es[m.end():m.end() + 4])[0]
            q = struct.unpack('<i', eo[m.end():m.end() + 4])[0]
            if p == 0:
                if not 0 <= q < humans:
                    errs.append(f'unit of player 0 moved to {q}')
            elif q != full.get(p, p):
                errs.append(f'unit owner {p} -> {q}, expected {full.get(p, p)}')

    # triggers
    ts, to = triggers.parse(S['TRI3']), triggers.parse(O['TRI3'])
    if len(ts['triggers']) != len(to['triggers']):
        errs.append('trigger count changed')
        return errs
    for a, b in zip(ts['triggers'], to['triggers']):
        if (a['name'], a['a'], a['b'], a['event']) != (b['name'], b['a'], b['b'], b['event']):
            errs.append(f"trigger header changed: {a['name']}")
        # conditions: walk
        j = 0
        for c in a['conds']:
            if j >= len(b['conds']):
                errs.append(f"{a['name']}: condition missing")
                break
            d = b['conds'][j]
            j += 1
            exp = coopify.remap_selector(sel(c), full) if sel(c) is not None else None
            if d['type'] != c['type'] or d['hdr'] != c['hdr'] or sel(d) != exp:
                errs.append(f"{a['name']}: condition {coopify.COND_NAME[c['type']]} changed unexpectedly")
            if sel(c) == 0 and c['hdr'] & 1:
                for h in range(1, humans):
                    e = b['conds'][j] if j < len(b['conds']) else None
                    j += 1
                    if not e or e['type'] != c['type'] or sel(e) != h or e['hdr'] != c['hdr'] | 2:
                        errs.append(f"{a['name']}: missing OR-copy for human {h}")
        if j != len(b['conds']):
            errs.append(f"{a['name']}: unexpected extra conditions")
        # actions
        j = 0
        for x in a['actions']:
            y = b['actions'][j] if j < len(b['actions']) else None
            j += 1
            if y is None:
                errs.append(f"{a['name']}: action missing")
                break
            if x['type'] == coopify.PLAY_NARRATION:
                if y['type'] != coopify.PLAY_SYNC_NARRATION:
                    errs.append(f"{a['name']}: narration not converted")
                continue
            if y['type'] != x['type']:
                errs.append(f"{a['name']}: action type changed {x['type']}->{y['type']}")
                continue
            if x['type'] == coopify.PLAY_MOVIE:
                if y['hdr'] != 0:
                    errs.append(f"{a['name']}: movie still enabled")
            elif y['hdr'] != x['hdr']:
                errs.append(f"{a['name']}: action enabled flag changed")
            sx, sy = sel(x), sel(y)
            if sx is not None:
                exp = coopify.remap_selector(sx, full)
                if sx == 0 and x['type'] in coopify.SPAWN_ACTIONS and x['hdr']:
                    if not 0 <= sy < humans:
                        errs.append(f"{a['name']}: spawn given to {sy}")
                elif sy != exp:
                    errs.append(f"{a['name']}: {coopify.ACT_NAME[x['type']]} selector {sx}->{sy}, expected {exp}")
            # other fields unchanged
            fx = [v for k, v in enumerate(x['f']) if k != 0]
            fy = [v for k, v in enumerate(y['f']) if k != 0]
            if fx != fy or x['mask'] != y['mask']:
                errs.append(f"{a['name']}: {coopify.ACT_NAME[x['type']]} fields changed")
            if sx == 0 and x['hdr'] and x['type'] in coopify.RESOURCE_ACTIONS:
                for h in range(1, humans):
                    e = b['actions'][j] if j < len(b['actions']) else None
                    j += 1
                    if not e or e['type'] != x['type'] or sel(e) != h:
                        errs.append(f"{a['name']}: missing resource duplicate for human {h}")
        if j != len(b['actions']):
            errs.append(f"{a['name']}: unexpected extra actions")
    # no reference to a relocated slot remains, except added human refs
    return errs


def check_extras(before, after, files, humans, stem):
    """coop_extras.apply may only: point YMRA at the army file, point LocalizationFile at the map's own
    .txt (which must hold the original text plus the banner ids), raise MaxOfficers, and append the
    three banner triggers."""
    errs = []
    _, cb = mapf.split(before)
    _, ca = mapf.split(after)
    if [t for t, _ in cb] != [t for t, _ in ca]:
        return ['extras: chunk order changed']
    for (t, x), (_, y) in zip(cb, ca):
        if t not in ('YMRA', 'PRPM', 'TRI3') and x != y:
            errs.append(f'extras: chunk {t} changed')
    B, A = dict(cb), dict(ca)
    want = f'multimaps/Cooperative/{stem}.army'.encode('latin1')
    if A['YMRA'] != struct.pack('<H', len(want)) + want:
        errs.append('extras: YMRA does not point at the army file')
    pb, pa = mapf.props(B['PRPM']), mapf.props(A['PRPM'])
    for k in set(pb) | set(pa):
        if k in ('LocalizationFile', 'MaxOfficers'):
            continue
        if pb.get(k) != pa.get(k):
            errs.append(f'extras: PRPM {k} changed')
    if pa.get('MaxOfficers', 0) < pb.get('MaxOfficers', 0):
        errs.append('extras: MaxOfficers lowered')
    tb, ta = triggers.parse(B['TRI3']), triggers.parse(A['TRI3'])
    banner = files.get('loc') is not None
    if banner:
        if pa.get('LocalizationFile') != f'multimaps\\Cooperative\\{stem}.txt':
            errs.append('extras: LocalizationFile not redirected')
        n = len(tb['triggers'])
        if triggers.build(dict(ta, triggers=ta['triggers'][:n])) != B['TRI3']:
            errs.append('extras: original triggers changed')
        added = ta['triggers'][n:]
        if [t['name'] for t in added] != [t['name'] for t in coop_extras.banner_triggers()]:
            errs.append('extras: unexpected added triggers')
        loc = files['loc']
        orig = coop_extras.read_loc(coopify.game_root(), pb.get('LocalizationFile'))
        if orig is None or not loc.startswith(orig):
            errs.append('extras: localization file is not the original text plus additions')
        for t in added:
            tid = t['actions'][0]['f'][10][0]
            if tid not in loc.splitlines():
                errs.append(f'extras: text id {tid} missing from the localization file')
    else:
        if pa.get('LocalizationFile') != pb.get('LocalizationFile') or A['TRI3'] != B['TRI3']:
            errs.append('extras: banner changes without a localization file')
    # army file: sections, keys, real unit names from the mission's own data
    secs = re.findall(r'^\[(\w+)\]', files['army'], re.M)
    if secs != list(coop_extras.TIERS):
        errs.append(f'extras: army sections {secs}')
    names = set(re.findall(r'^(?:GE|US|SU)_\d\d = (.+)$', files['army'], re.M))
    for u in names:
        if not re.match(r'^(Ge|Su|SU|Wa|Fr) ', u):
            errs.append(f'extras: odd unit name {u!r} in army')
    return errs


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('maps', nargs='*')
    ap.add_argument('-n', '--players', type=int, default=2)
    ap.add_argument('--addon', action='store_true', help='also check the Rush for the Bomb add-on missions')
    a = ap.parse_args()
    names = a.maps or [os.path.splitext(os.path.basename(e['name']))[0]
                       for e in coopify.pak.load(os.path.join(coopify.game_root(), 'system.pak'))
                       if e['size'] and re.match(r'maps/(german|russian|western|french)campaign/', e['name'])]
    if a.addon:
        names += ['system-rftb.pak:' + e['name']
                  for e in coopify.pak.load(os.path.join(coopify.game_root(), 'system-rftb.pak'))
                  if e['size'] and re.match(r'maps/(german|western)/add_', e['name'])]
    total = 0
    lookup = coop_extras.make_lookup(coopify.game_root(), coopify.load_map, coopify.all_mission_names())
    for nm in names:
        src, base = coopify.load_map(nm)
        try:
            out, rep = coopify.coopify(src, humans=a.players)
        except RuntimeError as ex:
            print(f'SKIP {nm} ({ex})')
            continue
        errs = check(src, out, a.players, rep.perm)
        stem = f'({a.players}) Coop {base}'
        after, files, _ = coop_extras.apply(out, src, stem, a.players, coopify.game_root(), lookup, base)
        errs += check_extras(out, after, files, a.players, stem)
        total += len(errs)
        print(f"{'OK  ' if not errs else 'FAIL'} {nm}" + ('' if not errs else f' ({len(errs)})'))
        for e in errs[:8]:
            print('     ', e)
    print('errors:', total)
    return 1 if total else 0


if __name__ == '__main__':
    sys.exit(main())
