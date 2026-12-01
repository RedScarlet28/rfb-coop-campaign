"""Rush for Berlin .map container (MAPF v201 / v301).

Layout: 'Sr\\x1a\\x1b\\r\\n\\x87\\n' 'MAPF' u32(len(file)-16) version[4]
        (v301 adds: u32 ?, u16 len, author string)
        then chunks: tag[4] u32 size data[size] ...
"""
import struct

MAGIC = b'Sr\x1a\x1b\r\n\x87\nMAPF'


def header_len(d):
    ver = d[16:20]
    if ver == b'v301':
        n = struct.unpack('<H', d[24:26])[0]
        return 26 + n
    return 20


def split(d):
    """Return (header_bytes, [(tag, data), ...]) preserving order."""
    assert d[:12] == MAGIC, 'not a MAPF file'
    hl = header_len(d)
    i = hl
    out = []
    while i + 8 <= len(d):
        tag = d[i:i + 4].decode('latin1')
        sz = struct.unpack('<I', d[i + 4:i + 8])[0]
        out.append((tag, d[i + 8:i + 8 + sz]))
        i += 8 + sz
    assert i == len(d), 'trailing bytes after last chunk (%d of %d)' % (i, len(d))
    return d[:hl], out


def join(header, chunks):
    body = b''.join(t.encode('latin1') + struct.pack('<I', len(c)) + c for t, c in chunks)
    total = len(header) + len(body)
    header = header[:12] + struct.pack('<I', total - 16) + header[16:]
    return header + body


def chunks(d):
    """Dict view {tag: data} (first occurrence wins)."""
    r = {}
    for t, c in split(d)[1]:
        r.setdefault(t, c)
    return r


# ---- PRPM typed-property tree (read-only helper) ----
def _val(d, i, t):
    if t in (0, 2):
        return struct.unpack('<i', d[i:i + 4])[0], i + 4
    if t == 1:
        return d[i], i + 1
    if t == 3:
        return round(struct.unpack('<f', d[i:i + 4])[0], 3), i + 4
    if t == 5:
        n = struct.unpack('<H', d[i:i + 2])[0]
        return d[i + 2:i + 2 + n].decode('latin1'), i + 2 + n
    if t == 6:
        assert d[i:i + 4] == b'_mcl', (i, d[i:i + 8])
        sz = struct.unpack('<I', d[i + 4:i + 8])[0]
        return props(d[i + 8:i + 8 + sz]), i + 8 + sz
    if t == 10:
        et, cnt = struct.unpack('<II', d[i:i + 8])
        i += 8
        L = []
        for _ in range(cnt):
            v, i = _val(d, i, et)
            L.append(v)
        return L, i
    raise ValueError('type %d at %d' % (t, i))


def props(d):
    i = 0
    out = {}
    while i + 6 <= len(d):
        t, n = struct.unpack('<IH', d[i:i + 6])
        name = d[i + 6:i + 6 + n].decode('latin1')
        i += 6 + n
        v, i = _val(d, i, t)
        out[name] = v
    return out


# ---- player slot tables ----
PLY_WIDTH = {'PLY3': 9, 'PLY4': 10, 'PLY5': 14, 'PLY7': 16}


def ply_rows(tag, data):
    w = PLY_WIDTH[tag]
    v = list(struct.unpack('<%di' % (len(data) // 4), data))
    return [v[r:r + w] for r in range(0, len(v), w)]


def ply_pack(rows):
    return b''.join(struct.pack('<%di' % len(r), *r) for r in rows)
