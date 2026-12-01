"""LOC2 chunk (named map locations / rectangles).

Layout (from the game's reader at 0x47eee0):
  u32 n, u32 free_head, u32 used
  n slots: u32 tag; tag == 0x7fffffff -> used slot followed by
           i32 x1, y1, x2, y2, u16-len name, u32 kind, u32 id
           otherwise the slot is free and tag links to the next free slot.
"""
import struct

USED = 0x7fffffff


def parse(c):
    n, fh, used = struct.unpack_from('<III', c, 0)
    p = 12
    slots = []
    for _ in range(n):
        tag, = struct.unpack_from('<I', c, p); p += 4
        if tag != USED:
            slots.append({'free': tag})
            continue
        x1, y1, x2, y2, ln = struct.unpack_from('<iiiiH', c, p); p += 18
        name = c[p:p + ln].decode('latin1'); p += ln
        kind, lid = struct.unpack_from('<II', c, p); p += 8
        slots.append(dict(rect=[x1, y1, x2, y2], name=name, kind=kind, id=lid))
    assert p == len(c), (p, len(c))
    return dict(free_head=fh, used=used, slots=slots)


def build(t):
    out = [struct.pack('<III', len(t['slots']), t['free_head'], t['used'])]
    for s in t['slots']:
        if 'free' in s:
            out.append(struct.pack('<I', s['free']))
        else:
            nm = s['name'].encode('latin1')
            out.append(struct.pack('<IiiiiH', USED, *s['rect'], len(nm)) + nm + struct.pack('<II', s['kind'], s['id']))
    return b''.join(out)
